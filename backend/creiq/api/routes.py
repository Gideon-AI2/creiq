import json
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import sql

from creiq.analytics import trade_area
from creiq.api.schemas import GeographyArea, PolygonArea, RadiusArea, TradeAreaRequest
from creiq.db import get_conn

router = APIRouter()
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
V1 = "/api/v1"
MAX_FEATURES = 5000


def _bbox(raw: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(part) for part in raw.split(","))
    except ValueError as exc:
        raise HTTPException(422, "bbox must be 'west,south,east,north'") from exc
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise HTTPException(422, "bbox is out of range")
    return west, south, east, north


def _collection(rows: list[dict], truncated: bool = False) -> dict:
    features = [
        {"type": "Feature", "id": row.pop("id"), "geometry": json.loads(row.pop("geometry")), "properties": row}
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features, "truncated": truncated}


@router.get("/health")
def health(conn: Conn) -> dict:
    row = conn.execute("SELECT postgis_lib_version() AS postgis").fetchone()
    return {"status": "ok", "postgis": row["postgis"]}


@router.get(f"{V1}/datasets")
def datasets(conn: Conn) -> list[dict]:
    """The data source registry with the provenance of whatever is currently loaded."""
    return conn.execute("SELECT * FROM meta.dataset_status ORDER BY source_key, dataset_key, coverage_key").fetchall()


@router.get(f"{V1}/variables")
def variables(conn: Conn) -> list[dict]:
    return conn.execute(
        """
        SELECT v.variable_key, v.label, v.unit, v.aggregation, v.source_table, v.source_column, v.universe,
               d.dataset_key
        FROM demo.variable v JOIN meta.dataset d USING (dataset_id) ORDER BY v.variable_id
        """
    ).fetchall()


@router.get(f"{V1}/geography-types")
def geography_types(conn: Conn) -> list[dict]:
    return conn.execute(
        """
        SELECT t.geography_type, t.name, count(g.geography_id) AS geographies
        FROM geo.geography_type t LEFT JOIN geo.geography g USING (geography_type)
        GROUP BY t.geography_type, t.name, t.sort_order ORDER BY t.sort_order
        """
    ).fetchall()


@router.get(f"{V1}/geographies")
def geographies(
    conn: Conn,
    geography_type: Annotated[str, Query(alias="type")],
    county: Annotated[str | None, Query(pattern=r"^\d{5}$")] = None,
    variable: str | None = None,
) -> dict:
    """Boundaries of one type as GeoJSON, optionally with one variable's value for choropleths.

    ZCTAs and neighborhoods cross or ignore county lines, so `county` selects by intersection.
    """
    params: dict = {"type": geography_type, "county": county, "variable": variable, "limit": MAX_FEATURES + 1}
    rows = conn.execute(
        """
        SELECT g.geography_id AS id, g.geography_type, g.geoid, g.name, g.vintage,
               o.estimate AS value, o.moe AS value_moe,
               ST_AsGeoJSON(g.geom, 6) AS geometry
        FROM geo.geography g
        LEFT JOIN LATERAL (
            SELECT o.estimate, o.moe
            FROM demo.observation o
            JOIN demo.variable v USING (variable_id)
            JOIN meta.ingestion_run r ON r.ingestion_run_id = o.ingestion_run_id AND r.is_current
            WHERE o.geography_id = g.geography_id AND v.variable_key = %(variable)s
            ORDER BY o.vintage DESC LIMIT 1
        ) o ON true
        WHERE g.geography_type = %(type)s
          AND (%(county)s::text IS NULL OR g.county_geoid = %(county)s OR EXISTS (
                SELECT 1 FROM geo.geography c
                WHERE c.geography_type = 'county' AND c.geoid = %(county)s
                  AND g.county_geoid IS NULL AND ST_Intersects(c.geom, g.centroid)))
        ORDER BY g.geoid LIMIT %(limit)s
        """,
        params,
    ).fetchall()
    return _collection(rows[:MAX_FEATURES], truncated=len(rows) > MAX_FEATURES)


@router.get(f"{V1}/geographies/{{geography_id}}")
def geography(conn: Conn, geography_id: int) -> dict:
    """One geography with its published (not apportioned) observations and their margins of error."""
    row = conn.execute(
        """
        SELECT geography_id, geography_type, geoid, name, state_fips, county_geoid, vintage,
               land_area_sqm, water_area_sqm, ST_AsGeoJSON(geom, 6) AS geometry,
               ST_X(centroid) AS lon, ST_Y(centroid) AS lat
        FROM geo.geography WHERE geography_id = %s
        """,
        (geography_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "geography not found")
    row["geometry"] = json.loads(row["geometry"])
    row["observations"] = conn.execute(
        """
        SELECT v.variable_key, v.label, v.unit, v.aggregation, o.vintage, o.estimate, o.moe, d.dataset_key
        FROM demo.observation o
        JOIN demo.variable v USING (variable_id)
        JOIN meta.dataset d USING (dataset_id)
        JOIN meta.ingestion_run r ON r.ingestion_run_id = o.ingestion_run_id AND r.is_current
        WHERE o.geography_id = %s ORDER BY v.variable_id
        """,
        (geography_id,),
    ).fetchall()
    return row


@router.get(f"{V1}/search")
def search(
    conn: Conn,
    q: Annotated[str, Query(min_length=2, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=25)] = 8,
) -> dict:
    """Name search across geographies, parcel addresses and establishments."""
    pattern = f"%{q.replace('%', '').replace('_', ' ').strip()}%"
    args = {"q": q, "pattern": pattern, "limit": limit}
    return {
        "geographies": conn.execute(
            """
            SELECT geography_id, geography_type, geoid, name, ST_X(centroid) AS lon, ST_Y(centroid) AS lat
            FROM geo.geography WHERE name ILIKE %(pattern)s OR geoid = %(q)s
            ORDER BY similarity(name, %(q)s) DESC, geoid LIMIT %(limit)s
            """,
            args,
        ).fetchall(),
        "parcels": conn.execute(
            """
            SELECT parcel_id, address, zip_code, ST_X(centroid) AS lon, ST_Y(centroid) AS lat
            FROM property.parcel WHERE address ILIKE %(pattern)s
            ORDER BY similarity(address, %(q)s) DESC, address LIMIT %(limit)s
            """,
            args,
        ).fetchall(),
        "establishments": conn.execute(
            """
            SELECT establishment_id, name, category_key, address, ST_X(geom) AS lon, ST_Y(geom) AS lat
            FROM business.establishment WHERE name ILIKE %(pattern)s
            ORDER BY similarity(name, %(q)s) DESC, name LIMIT %(limit)s
            """,
            args,
        ).fetchall(),
    }


@router.get(f"{V1}/business-categories")
def business_categories(conn: Conn) -> list[dict]:
    return conn.execute(
        """
        SELECT c.category_key, c.name, c.parent_key, count(e.establishment_id) AS establishments
        FROM business.category c LEFT JOIN business.establishment e USING (category_key)
        GROUP BY c.category_key, c.name, c.parent_key, c.sort_order ORDER BY c.sort_order
        """
    ).fetchall()


@router.get(f"{V1}/establishments")
def establishments(conn: Conn, bbox: str, group: str | None = None) -> dict:
    west, south, east, north = _bbox(bbox)
    rows = conn.execute(
        """
        SELECT e.establishment_id AS id, e.name, e.brand, e.category_key, c.name AS category_name,
               c.parent_key AS group_key, e.source_key, e.source_category, e.address, e.postcode,
               ST_AsGeoJSON(e.geom, 6) AS geometry
        FROM business.establishment e JOIN business.category c USING (category_key)
        WHERE e.geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
          AND (%s::text IS NULL OR c.parent_key = %s)
        ORDER BY e.establishment_id LIMIT %s
        """,
        (west, south, east, north, group, group, MAX_FEATURES + 1),
    ).fetchall()
    return _collection(rows[:MAX_FEATURES], truncated=len(rows) > MAX_FEATURES)


_PARCEL_COLUMNS = """
    parcel_id AS id, source_parcel_id, address, zip_code, neighborhood_name, use_group, zoning_code,
    year_built, structure_area_sqft, dwelling_units, assessed_land_value, assessed_improvement_value,
    last_sale_date, last_sale_price, is_vacant_lot, is_vacant_building, lot_area_sqm
"""


@router.get(f"{V1}/parcels")
def parcels(conn: Conn, bbox: str) -> dict:
    """Parcels in a map viewport. Refuses viewports wider than about 3 km: zoom in first."""
    west, south, east, north = _bbox(bbox)
    if (east - west) > 0.04 or (north - south) > 0.04:
        raise HTTPException(422, "bbox too large for parcels; zoom in")
    rows = conn.execute(
        # _PARCEL_COLUMNS is a module constant, not user input.
        f"""
        SELECT {_PARCEL_COLUMNS}, ST_AsGeoJSON(geom, 6) AS geometry
        FROM property.parcel WHERE geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
        ORDER BY parcel_id LIMIT %s
        """,  # noqa: S608
        (west, south, east, north, MAX_FEATURES + 1),
    ).fetchall()
    return _collection(rows[:MAX_FEATURES], truncated=len(rows) > MAX_FEATURES)


@router.get(f"{V1}/parcels/{{parcel_id}}")
def parcel(conn: Conn, parcel_id: int) -> dict:
    row = conn.execute(
        # _PARCEL_COLUMNS is a module constant, not user input.
        f"""
        SELECT {_PARCEL_COLUMNS}, jurisdiction_geoid, ST_AsGeoJSON(geom, 6) AS geometry,
               ST_X(centroid) AS lon, ST_Y(centroid) AS lat
        FROM property.parcel WHERE parcel_id = %s
        """,  # noqa: S608
        (parcel_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "parcel not found")
    row["geometry"] = json.loads(row["geometry"])
    row["zoning"] = conn.execute(
        """
        SELECT z.zone_code, z.overlay, z.reference_url
        FROM property.zoning_district z JOIN property.parcel p ON ST_Intersects(z.geom, p.centroid)
        WHERE p.parcel_id = %s
        """,
        (parcel_id,),
    ).fetchall()
    key = (row["jurisdiction_geoid"], row["source_parcel_id"])
    history_status_tables = trade_area.county_history_status(
        conn, row["jurisdiction_geoid"], ["property.parcel_sale", "property.permit"]
    )
    row["history_loaded"] = {
        "sales": history_status_tables["property.parcel_sale"]["loaded"],
        "permits": history_status_tables["property.permit"]["loaded"],
    }
    row["history_partial"] = {
        "sales": history_status_tables["property.parcel_sale"]["partial"],
        "permits": history_status_tables["property.permit"]["partial"],
    }
    if row["history_loaded"]["sales"]:
        row["sales_count"] = conn.execute(
            sql.SQL("""
            SELECT count(*)
            FROM (
                SELECT DISTINCT ON (sale_key) sale_key, sale_number, parcel_sale_id
                FROM (
                    SELECT {deed_key_sql} AS sale_key, s.sale_number, s.parcel_sale_id
                    FROM property.parcel_sale s
                    WHERE s.jurisdiction_geoid = %s AND s.source_parcel_id = %s
                ) sales
                ORDER BY sale_key, sale_number DESC NULLS LAST, parcel_sale_id DESC
            ) deduplicated_sales
            """).format(deed_key_sql=sql.SQL(trade_area._REAL_DEED_KEY_SQL)),
            key,
        ).fetchone()["count"]
        row["sales"] = conn.execute(
            sql.SQL("""
        SELECT s.deed_date, s.price, s.conveyance_type, s.is_arms_length, s.sale_number,
               CASE
                   WHEN {real_deed_condition_sql}
                   THEN deed.deed_parcel_count ELSE 1
               END AS deed_parcel_count,
               CASE
                   WHEN {real_deed_condition_sql}
                   THEN deed.deed_total_price ELSE s.price
               END AS deed_total_price
        FROM (
            SELECT DISTINCT ON (sale_key) sales.*
            FROM (
                SELECT s.parcel_sale_id, s.jurisdiction_geoid, s.source_parcel_id, s.deed_date,
                       s.price, s.conveyance_type, s.is_arms_length, s.sale_number, s.deed_liber,
                       s.deed_folio, {deed_key_sql} AS sale_key
                FROM property.parcel_sale s
                WHERE s.jurisdiction_geoid = %s AND s.source_parcel_id = %s
            ) sales
            ORDER BY sale_key, sale_number DESC NULLS LAST, parcel_sale_id DESC
        ) s
        LEFT JOIN LATERAL (
            SELECT count(DISTINCT d.source_parcel_id) AS deed_parcel_count, sum(d.price) AS deed_total_price
            FROM (
                SELECT DISTINCT ON (d.source_parcel_id) d.source_parcel_id, d.price
                FROM property.parcel_sale d
                WHERE d.jurisdiction_geoid = s.jurisdiction_geoid
                  AND d.deed_liber = s.deed_liber
                  AND d.deed_folio = s.deed_folio
                  AND d.deed_date IS NOT DISTINCT FROM s.deed_date
                ORDER BY d.source_parcel_id, d.sale_number DESC NULLS LAST, d.parcel_sale_id DESC
            ) d
        ) deed ON {real_deed_condition_sql}
        ORDER BY (s.deed_date > current_date) NULLS LAST, s.deed_date DESC NULLS LAST,
                 s.sale_number DESC NULLS LAST, s.parcel_sale_id DESC
        LIMIT 10
        """).format(
            deed_key_sql=sql.SQL(trade_area._REAL_DEED_KEY_SQL),
            real_deed_condition_sql=sql.SQL(trade_area._REAL_DEED_CONDITION_SQL),
        ),
            key,
        ).fetchall()
    else:
        row["sales_count"] = None
        row["sales"] = []
    if row["history_loaded"]["permits"]:
        row["permits_count"] = conn.execute(
            """
            SELECT count(*) FROM property.permit
            WHERE jurisdiction_geoid = %s AND source_parcel_id = %s
            """,
            key,
        ).fetchone()["count"]
        row["permits"] = conn.execute(
            """
            SELECT case_number, case_type, permit_type, description, declared_cost, issued_date,
                   expiration_date, existing_use, proposed_use, reference_url
            FROM property.permit
            WHERE jurisdiction_geoid = %s AND source_parcel_id = %s
            ORDER BY (issued_date > current_date) NULLS LAST, issued_date DESC NULLS LAST, permit_id DESC
            LIMIT 10
            """,
            key,
        ).fetchall()
    else:
        row["permits_count"] = None
        row["permits"] = []
    for permit in row["permits"]:
        permit["cost_implausible"] = (
            permit["declared_cost"] is not None
            and permit["declared_cost"] >= trade_area.IMPLAUSIBLE_PERMIT_COST
        )
    return row


@router.post(f"{V1}/trade-areas/summary")
def trade_area_summary(conn: Conn, request: TradeAreaRequest) -> dict:
    """Estimated demographics, jobs, establishments and parcels for a radius, polygon or geography."""
    try:
        if isinstance(request, RadiusArea):
            area = trade_area.radius_area(conn, request.lon, request.lat, request.radius_m)
            definition = request.model_dump()
        elif isinstance(request, PolygonArea):
            area = trade_area.polygon_area(conn, request.geometry)
            definition = {"type": "polygon"}
        else:
            assert isinstance(request, GeographyArea)
            area, geography_row = trade_area.geography_area(conn, request.geography_id)
            definition = {"type": "geography", **geography_row}
    except trade_area.AreaError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    summary = trade_area.summarize(conn, area)
    summary["definition"] = definition
    return summary
