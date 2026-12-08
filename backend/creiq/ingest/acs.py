"""American Community Survey 5-year estimates from the national table-based summary file."""

from dataclasses import dataclass

import psycopg

from creiq.analytics.estimates import INCOME_BIN_EDGES
from creiq.ingest import http
from creiq.ingest.provenance import ingestion_run

ACS_URL = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/{year}/table-based-SF/data/5YRData/"
    "acsdt5y{year}-{table}.dat"
)

# ACS GEO_ID prefixes (summary level + component) for the geography types CREIQ loads.
GEO_ID_PREFIX = {
    "county": "0500000US",
    "tract": "1400000US",
    "block_group": "1500000US",
    "zcta": "860Z200US",
}

# Census marks suppressed or not-applicable cells with large negative sentinels.
_SENTINEL_MAX = -100_000_000

@dataclass(frozen=True)
class Variable:
    key: str
    label: str
    unit: str
    aggregation: str
    table: str
    column: int | str
    universe: str


def _v(key, label, table, column, universe, unit="count", aggregation="sum") -> Variable:
    return Variable(key, label, unit, aggregation, table, column, universe)


VARIABLES: list[Variable] = [
    _v("population_total", "Total population", "B01003", 1, "Total population"),
    _v("median_age", "Median age", "B01002", 1, "Total population", "years", "median"),
    _v("households_total", "Households", "B11001", 1, "Households"),
    _v("housing_units_total", "Housing units", "B25001", 1, "Housing units"),
    _v("housing_occupied_owner", "Owner-occupied housing units", "B25003", 2, "Occupied housing units"),
    _v("housing_occupied_renter", "Renter-occupied housing units", "B25003", 3, "Occupied housing units"),
    *[
        _v(key, f"Households with income {key.removeprefix('hh_income_').replace('_', ' ')}",
           "B19001", i + 2, "Households")
        for i, (key, _lo, _hi) in enumerate(INCOME_BIN_EDGES)
    ],
    _v("aggregate_household_income", "Aggregate household income", "B19025", 1, "Households", "usd"),
    _v("median_household_income", "Median household income", "B19013", 1, "Households", "usd", "median"),
    _v("edu_population_25_plus", "Population 25 years and over", "B15003", 1, "Population 25+"),
    _v("edu_bachelors", "Bachelor's degree", "B15003", 22, "Population 25+"),
    _v("edu_masters", "Master's degree", "B15003", 23, "Population 25+"),
    _v("edu_professional", "Professional school degree", "B15003", 24, "Population 25+"),
    _v("edu_doctorate", "Doctorate degree", "B15003", 25, "Population 25+"),
    _v("labor_force_civilian", "Civilian labor force", "B23025", 3, "Population 16+"),
    _v("labor_force_employed", "Employed (civilian)", "B23025", 4, "Population 16+"),
    _v("labor_force_unemployed", "Unemployed (civilian)", "B23025", 5, "Population 16+"),
    _v("median_home_value", "Median home value (owner-occupied)", "B25077", 1, "Owner-occupied units",
       "usd", "median"),
    _v("median_gross_rent", "Median gross rent", "B25064", 1, "Renter-occupied units paying rent",
       "usd", "median"),
]


def _number(raw: str) -> float | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return None if value <= _SENTINEL_MAX else value


def parse_table(lines, table: str, columns: list[int], wanted: set[str]):
    """Yield (geo_id, column, estimate, moe) for wanted GEO_IDs from a summary-file table.

    `lines` is an iterable of text lines: a pipe-delimited header (GEO_ID|B01003_E001|B01003_M001...)
    followed by one line per geography.
    """
    it = iter(lines)
    header = next(it).rstrip("\r\n").split("|")
    index = {name: i for i, name in enumerate(header)}
    positions = []
    for col in columns:
        try:
            positions.append((col, index[f"{table}_E{col:03d}"], index[f"{table}_M{col:03d}"]))
        except KeyError as exc:
            raise ValueError(f"column {exc.args[0]} missing from {table} summary file") from exc
    for line in it:
        geo_id, _, _rest = line.partition("|")
        if geo_id not in wanted:
            continue
        parts = line.rstrip("\r\n").split("|")
        for col, e_pos, m_pos in positions:
            moe = _number(parts[m_pos])
            yield geo_id, col, _number(parts[e_pos]), (moe if moe is None or moe >= 0 else None)


def register_variables(conn: psycopg.Connection, dataset_key: str, variables: list[Variable]) -> dict[str, int]:
    dataset_id = conn.execute(
        "SELECT dataset_id FROM meta.dataset WHERE dataset_key = %s", (dataset_key,)
    ).fetchone()["dataset_id"]
    ids = {}
    for var in variables:
        ids[var.key] = conn.execute(
            """
            INSERT INTO demo.variable
                (variable_key, label, unit, aggregation, dataset_id, source_table, source_column, universe)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (variable_key) DO UPDATE SET
                label = EXCLUDED.label, unit = EXCLUDED.unit, aggregation = EXCLUDED.aggregation,
                dataset_id = EXCLUDED.dataset_id, source_table = EXCLUDED.source_table,
                source_column = EXCLUDED.source_column, universe = EXCLUDED.universe
            RETURNING variable_id
            """,
            (var.key, var.label, var.unit, var.aggregation, dataset_id, var.table,
             f"{var.table}_{var.column:03d}" if isinstance(var.column, int) else str(var.column),
             var.universe),
        ).fetchone()["variable_id"]
    return ids


UPSERT_OBSERVATION = """
    INSERT INTO demo.observation (geography_id, variable_id, vintage, estimate, moe, ingestion_run_id)
    VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (geography_id, variable_id, vintage) DO UPDATE SET
        estimate = EXCLUDED.estimate, moe = EXCLUDED.moe, ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def ingest_acs(conn: psycopg.Connection, county_geoid: str, year: int, *, refresh: bool = False) -> dict:
    """Load ACS 5-year estimates for the county and its tracts, block groups and loaded ZCTAs."""
    geographies = conn.execute(
        """
        SELECT geography_id, geography_type, geoid FROM geo.geography
        WHERE (county_geoid = %s AND geography_type IN ('tract', 'block_group'))
           OR (geography_type = 'county' AND geoid = %s)
           OR geography_type = 'zcta'
        """,
        (county_geoid, county_geoid),
    ).fetchall()
    if not geographies:
        raise LookupError(f"no geographies loaded for county {county_geoid}; run the tiger job first")
    wanted = {GEO_ID_PREFIX[g["geography_type"]] + g["geoid"]: g["geography_id"] for g in geographies}

    tables: dict[str, list[Variable]] = {}
    for var in VARIABLES:
        tables.setdefault(var.table, []).append(var)

    vintage = f"{year - 4}-{year}"
    base_url = ACS_URL.format(year=year, table="{table}")
    with ingestion_run(
        conn,
        dataset_key="acs5_demographics",
        coverage_key=f"county:{county_geoid}",
        geographic_coverage=f"County {county_geoid}: county, tracts, block groups, overlapping ZCTAs",
        vintage=vintage,
        source_url=base_url,
        parameters={"tables": sorted(tables)},
    ) as run:
        variable_ids = register_variables(conn, "acs5_demographics", VARIABLES)
        matched: set[str] = set()
        for table, variables in tables.items():
            path = http.download(ACS_URL.format(year=year, table=table.lower()), refresh=refresh)
            by_column = {var.column: variable_ids[var.key] for var in variables}
            batch = []
            with path.open(encoding="utf-8") as fh:
                for geo_id, column, estimate, moe in parse_table(fh, table, list(by_column), set(wanted)):
                    matched.add(geo_id)
                    batch.append((wanted[geo_id], by_column[column], vintage, estimate, moe,
                                  run.ingestion_run_id))
            if not batch:
                raise RuntimeError(f"ACS table {table} had no rows for county {county_geoid}")
            with conn.cursor() as cur:
                cur.executemany(UPSERT_OBSERVATION, batch)
            run.row_count += len(batch)
        run.notes = {"geographies_requested": len(wanted), "geographies_matched": len(matched)}
    return {"observations": run.row_count, **run.notes}
