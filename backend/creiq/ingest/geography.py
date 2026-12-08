"""Shared loader for geo.geography."""

from dataclasses import dataclass

import psycopg

from creiq.ingest.provenance import Run


@dataclass
class GeographyRow:
    geography_type: str
    geoid: str
    name: str
    state_fips: str
    county_geoid: str | None
    geom: bytes | str  # WKB bytes or a GeoJSON geometry string
    land_area_sqm: float | None = None
    water_area_sqm: float | None = None


_GEOM_SQL = {
    # TIGER/Line is NAD83 (EPSG:4269).
    "wkb_4269": "ST_Transform(ST_SetSRID(ST_GeomFromWKB(%(geom)s), 4269), 4326)",
    "geojson_4326": "ST_SetSRID(ST_GeomFromGeoJSON(%(geom)s), 4326)",
}


def upsert_geographies(
    conn: psycopg.Connection, run: Run, rows: list[GeographyRow], *, vintage: str, geom_format: str
) -> int:
    """Insert or update boundaries, keeping geography_id stable so observations stay attached."""
    geom_sql = _GEOM_SQL[geom_format]
    sql = f"""
        WITH g AS (
            SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid({geom_sql}), 3)) AS geom
        )
        INSERT INTO geo.geography
            (geography_type, geoid, name, state_fips, county_geoid, vintage, land_area_sqm,
             water_area_sqm, geom, centroid, ingestion_run_id)
        SELECT %(geography_type)s, %(geoid)s, %(name)s, %(state_fips)s, %(county_geoid)s, %(vintage)s,
               %(land_area_sqm)s, %(water_area_sqm)s, g.geom, ST_PointOnSurface(g.geom), %(run_id)s
        FROM g WHERE NOT ST_IsEmpty(g.geom)
        ON CONFLICT (geography_type, geoid) DO UPDATE SET
            name = EXCLUDED.name, state_fips = EXCLUDED.state_fips, county_geoid = EXCLUDED.county_geoid,
            vintage = EXCLUDED.vintage, land_area_sqm = EXCLUDED.land_area_sqm,
            water_area_sqm = EXCLUDED.water_area_sqm, geom = EXCLUDED.geom, centroid = EXCLUDED.centroid,
            ingestion_run_id = EXCLUDED.ingestion_run_id
    """  # noqa: S608 - geom_sql comes from the fixed _GEOM_SQL table, never from input
    params = [
        {**row.__dict__, "vintage": vintage, "run_id": run.ingestion_run_id} for row in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(sql, params)
    return len(rows)


def delete_stale(conn: psycopg.Connection, run: Run, table: str, scope_sql: str, scope_params: tuple) -> int:
    """Remove rows of this dataset's scope that the current run did not touch."""
    if table not in {
        "geo.geography",
        "geo.designated_area",
        "property.parcel",
        "property.zoning_district",
        "business.establishment",
        "civic.community_association",
        "econ.qcew",
        "econ.qcew_industry_title",
        "econ.laus",
    }:
        raise ValueError(table)
    cur = conn.execute(
        f"DELETE FROM {table} WHERE ingestion_run_id <> %s AND {scope_sql}",  # noqa: S608
        (run.ingestion_run_id, *scope_params),
    )
    return cur.rowcount


def county_bbox(conn: psycopg.Connection, county_geoid: str) -> tuple[float, float, float, float]:
    row = conn.execute(
        """
        SELECT ST_XMin(geom) AS xmin, ST_YMin(geom) AS ymin, ST_XMax(geom) AS xmax, ST_YMax(geom) AS ymax
        FROM geo.geography WHERE geography_type = 'county' AND geoid = %s
        """,
        (county_geoid,),
    ).fetchone()
    if row is None:
        raise LookupError(f"county {county_geoid} is not loaded; run the tiger job first")
    return row["xmin"], row["ymin"], row["xmax"], row["ymax"]
