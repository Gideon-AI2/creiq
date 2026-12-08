from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from creiq.config import get_settings

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=settings.db_pool_max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def get_conn() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: one pooled connection per request, committed on success."""
    with get_pool().connection() as conn:
        yield conn


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    """Standalone connection for ingestion jobs and scripts."""
    with psycopg.connect(get_settings().database_url, row_factory=dict_row) as conn:
        yield conn
