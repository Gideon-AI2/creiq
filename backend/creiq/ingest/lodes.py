"""LEHD LODES Workplace Area Characteristics: jobs by workplace, aggregated to block groups."""

import csv
import gzip
from collections import defaultdict

import psycopg

from creiq.ingest import http
from creiq.ingest.acs import UPSERT_OBSERVATION, Variable, register_variables
from creiq.ingest.fips import STATE_USPS, split_county
from creiq.ingest.provenance import ingestion_run

LODES_URL = "https://lehd.ces.census.gov/data/lodes/LODES8/{usps}/wac/{usps}_wac_S000_JT00_{year}.csv.gz"

_U = "All jobs (JT00) by workplace location"
VARIABLES = [
    Variable("jobs_total", "Jobs located in area", "count", "sum", "LODES8_WAC", "C000", _U),
    Variable("jobs_retail_trade", "Jobs: retail trade (NAICS 44-45)", "count", "sum", "LODES8_WAC", "CNS07", _U),
    Variable("jobs_finance_insurance", "Jobs: finance and insurance (NAICS 52)", "count", "sum",
             "LODES8_WAC", "CNS10", _U),
    Variable("jobs_professional_services", "Jobs: professional, scientific, technical (NAICS 54)", "count",
             "sum", "LODES8_WAC", "CNS12", _U),
    Variable("jobs_health_care", "Jobs: health care and social assistance (NAICS 62)", "count", "sum",
             "LODES8_WAC", "CNS16", _U),
    Variable("jobs_accommodation_food", "Jobs: accommodation and food services (NAICS 72)", "count", "sum",
             "LODES8_WAC", "CNS18", _U),
]


def aggregate_blocks(rows, county_geoid: str, columns: list[str]) -> dict[str, dict[str, int]]:
    """Sum block-level WAC rows to block groups (first 12 digits of the 15-digit block GEOID)."""
    totals: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(columns, 0))
    for row in rows:
        block = row["w_geocode"]
        if not block.startswith(county_geoid):
            continue
        bucket = totals[block[:12]]
        for col in columns:
            bucket[col] += int(row[col])
    return dict(totals)


def ingest_lodes(conn: psycopg.Connection, county_geoid: str, year: int, *, refresh: bool = False) -> dict:
    state, _ = split_county(county_geoid)
    url = LODES_URL.format(usps=STATE_USPS[state], year=year)
    path = http.download(url, refresh=refresh)
    columns = [str(var.column) for var in VARIABLES]
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        totals = aggregate_blocks(csv.DictReader(fh), county_geoid, columns)
    if not totals:
        raise RuntimeError(f"LODES WAC has no blocks for county {county_geoid}")

    block_groups = {
        r["geoid"]: r["geography_id"]
        for r in conn.execute(
            "SELECT geoid, geography_id FROM geo.geography "
            "WHERE geography_type = 'block_group' AND county_geoid = %s",
            (county_geoid,),
        )
    }
    with ingestion_run(
        conn,
        dataset_key="lodes_wac",
        coverage_key=f"county:{county_geoid}",
        geographic_coverage=f"County {county_geoid}: block groups",
        vintage=str(year),
        source_url=url,
    ) as run:
        variable_ids = register_variables(conn, "lodes_wac", VARIABLES)
        unmatched = sorted(set(totals) - set(block_groups))
        batch = []
        # Block groups with no WAC rows have zero jobs, not unknown jobs.
        for geoid, geography_id in block_groups.items():
            values = totals.get(geoid, dict.fromkeys(columns, 0))
            for var in VARIABLES:
                batch.append((geography_id, variable_ids[var.key], str(year), values[str(var.column)], None,
                              run.ingestion_run_id))
        with conn.cursor() as cur:
            cur.executemany(UPSERT_OBSERVATION, batch)
        run.row_count = len(batch)
        run.notes = {"block_groups_without_boundary": unmatched,
                     "county_jobs_total": sum(v["C000"] for v in totals.values())}
    return {"observations": run.row_count, **run.notes}
