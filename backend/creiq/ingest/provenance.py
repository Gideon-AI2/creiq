"""Ingestion-run bookkeeping. Every row loaded by a job points at the run that loaded it."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

import psycopg
from psycopg.types.json import Jsonb


@dataclass
class Run:
    ingestion_run_id: int
    dataset_id: int
    dataset_key: str
    coverage_key: str
    row_count: int = 0
    notes: dict = field(default_factory=dict)


@contextmanager
def ingestion_run(
    conn: psycopg.Connection,
    *,
    dataset_key: str,
    coverage_key: str,
    geographic_coverage: str,
    vintage: str,
    source_url: str,
    effective_date: date | None = None,
    parameters: dict | None = None,
) -> Iterator[Run]:
    """Record a run, commit its data only if the body succeeds, and mark it current.

    The 'running' row is committed first so a crashed job leaves a visible failed run.
    """
    row = conn.execute(
        "SELECT dataset_id FROM meta.dataset WHERE dataset_key = %s", (dataset_key,)
    ).fetchone()
    if row is None:
        raise LookupError(f"dataset {dataset_key!r} is not registered; run `creiq-ingest sync-registry`")
    dataset_id = row["dataset_id"]
    run_id = conn.execute(
        """
        INSERT INTO meta.ingestion_run
            (dataset_id, coverage_key, geographic_coverage, vintage, effective_date, source_url, parameters)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING ingestion_run_id
        """,
        (dataset_id, coverage_key, geographic_coverage, vintage, effective_date, source_url,
         Jsonb(parameters or {})),
    ).fetchone()["ingestion_run_id"]
    conn.commit()

    run = Run(run_id, dataset_id, dataset_key, coverage_key)
    try:
        yield run
    except BaseException as exc:
        conn.rollback()
        conn.execute(
            "UPDATE meta.ingestion_run SET status = 'failed', error = %s, finished_at = clock_timestamp() "
            "WHERE ingestion_run_id = %s",
            (f"{type(exc).__name__}: {exc}"[:2000], run_id),
        )
        conn.commit()
        raise
    conn.execute(
        "UPDATE meta.ingestion_run SET is_current = false "
        "WHERE dataset_id = %s AND coverage_key = %s AND is_current",
        (dataset_id, coverage_key),
    )
    conn.execute(
        """
        UPDATE meta.ingestion_run
        SET status = 'succeeded', is_current = true, row_count = %s, finished_at = clock_timestamp(),
            parameters = parameters || %s
        WHERE ingestion_run_id = %s
        """,
        (run.row_count, Jsonb(run.notes), run_id),
    )
    conn.commit()
