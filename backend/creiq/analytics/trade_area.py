"""Trade-area analysis: resolve an area of interest and summarise what falls inside it.

Counts published for block groups are apportioned to the area by the share of each block
group's surface that lies inside it (areal weighting). See docs/06-methodology.md, TA-1..TA-6.
"""

import json
import math

import psycopg
from psycopg import sql

from creiq.analytics.estimates import (
    INCOME_BIN_EDGES,
    apportioned_moe,
    confidence_level,
    median_from_bins,
    ratio,
)
from creiq.config import get_settings
from creiq.designated_areas import PROGRAM_LABELS


class AreaError(ValueError):
    """The requested area is invalid or outside what the service will compute."""


def radius_area(conn: psycopg.Connection, lon: float, lat: float, radius_m: float) -> str:
    """GeoJSON polygon of a geodesic buffer around a point."""
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise AreaError("longitude/latitude out of range")
    if not (0 < radius_m <= get_settings().max_trade_area_radius_m):
        raise AreaError(f"radius must be between 0 and {get_settings().max_trade_area_radius_m:.0f} m")
    return conn.execute(
        "SELECT ST_AsGeoJSON(ST_Buffer(ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s, 32)::geometry) AS g",
        (lon, lat, radius_m),
    ).fetchone()["g"]


def polygon_area(conn: psycopg.Connection, geometry: dict) -> str:
    """Validate a user-drawn GeoJSON Polygon/MultiPolygon and return it normalised."""
    if geometry.get("type") not in ("Polygon", "MultiPolygon"):
        raise AreaError("geometry must be a GeoJSON Polygon or MultiPolygon")
    try:
        row = conn.execute(
            """
            WITH g AS (SELECT ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)) AS geom)
            SELECT ST_AsGeoJSON(ST_CollectionExtract(geom, 3)) AS g, ST_Area(geom::geography) AS area_sqm
            FROM g
            """,
            (json.dumps(geometry),),
        ).fetchone()
    except psycopg.errors.DataError as exc:
        raise AreaError("geometry is not valid GeoJSON") from exc
    max_area = math.pi * get_settings().max_trade_area_radius_m ** 2
    if not row["area_sqm"] or row["area_sqm"] > max_area:
        raise AreaError("polygon is empty or larger than the maximum trade area")
    return row["g"]


def geography_area(conn: psycopg.Connection, geography_id: int) -> tuple[str, dict]:
    row = conn.execute(
        "SELECT geography_id, geography_type, geoid, name, ST_AsGeoJSON(geom) AS g "
        "FROM geo.geography WHERE geography_id = %s",
        (geography_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"geography {geography_id} not found")
    geojson = row.pop("g")
    return geojson, row


_WEIGHTS_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT g.geography_id,
       ST_Covers(ta.geom, g.geom) AS fully_inside,
       ST_Area(ST_Intersection(g.geom, ta.geom)::geography) AS overlap_sqm,
       ST_Area(g.geom::geography) AS area_sqm
FROM geo.geography g, ta
WHERE g.geography_type = 'block_group' AND ST_Intersects(g.geom, ta.geom)
"""

_OBSERVATIONS_SQL = """
SELECT o.geography_id, v.variable_key, v.label, v.unit, o.estimate, o.moe
FROM demo.observation o
JOIN demo.variable v USING (variable_id)
JOIN meta.ingestion_run r ON r.ingestion_run_id = o.ingestion_run_id AND r.is_current
WHERE v.aggregation = 'sum' AND o.geography_id = ANY(%s)
"""


def block_group_weights(conn: psycopg.Connection, area_geojson: str) -> tuple[dict[int, float], float]:
    """TA-1: weight of each block group = overlap area / block group area (1 when fully inside).

    Also returns the trade-area surface (sq m) that the loaded block groups cover.
    """
    weights: dict[int, float] = {}
    covered_sqm = 0.0
    for row in conn.execute(_WEIGHTS_SQL, (area_geojson,)):
        if not row["area_sqm"] or row["overlap_sqm"] <= 0:
            continue
        weights[row["geography_id"]] = 1.0 if row["fully_inside"] else min(row["overlap_sqm"] / row["area_sqm"], 1.0)
        covered_sqm += row["overlap_sqm"]
    return weights, covered_sqm


def apportion(observations: list[dict], weights: dict[int, float]) -> dict[str, dict]:
    """TA-2: weighted sum of block-group estimates per variable, with a root-sum-of-squares MOE."""
    totals: dict[str, dict] = {}
    for obs in observations:
        if obs["estimate"] is None:
            continue
        weight = weights[obs["geography_id"]]
        entry = totals.setdefault(
            obs["variable_key"],
            {"label": obs["label"], "unit": obs["unit"], "value": 0.0, "partial": 0.0, "moes": [],
             "has_moe": True},
        )
        entry["value"] += obs["estimate"] * weight
        if weight < 1.0:
            entry["partial"] += obs["estimate"] * weight
        if obs["moe"] is None:
            entry["has_moe"] = False
        else:
            entry["moes"].append(obs["moe"] * weight)
    for entry in totals.values():
        entry["moe"] = apportioned_moe(entry.pop("moes")) if entry.pop("has_moe") else None
    return totals


def _value(totals: dict[str, dict], key: str) -> float | None:
    return totals[key]["value"] if key in totals else None


def derived_metrics(totals: dict[str, dict]) -> dict[str, float | None]:
    """TA-3..TA-5: metrics recomputed from apportioned counts (published medians cannot be combined)."""
    households = _value(totals, "households_total")
    owner = _value(totals, "housing_occupied_owner")
    renter = _value(totals, "housing_occupied_renter")
    occupied = None if owner is None or renter is None else owner + renter
    degrees = [_value(totals, k) for k in ("edu_bachelors", "edu_masters", "edu_professional", "edu_doctorate")]
    bins = [_value(totals, key) for key, _lo, _hi in INCOME_BIN_EDGES]
    median_income = None
    if all(b is not None for b in bins):
        median_income = median_from_bins(bins, [(lo, hi) for _key, lo, hi in INCOME_BIN_EDGES])
    return {
        "mean_household_income": ratio(_value(totals, "aggregate_household_income"), households),
        "median_household_income_interpolated": median_income,
        "owner_occupied_share": ratio(owner, occupied),
        "bachelors_or_higher_share": (
            ratio(sum(degrees), _value(totals, "edu_population_25_plus"))
            if all(d is not None for d in degrees) else None
        ),
        "unemployment_rate": ratio(_value(totals, "labor_force_unemployed"), _value(totals, "labor_force_civilian")),
        "jobs_per_resident": ratio(_value(totals, "jobs_total"), _value(totals, "population_total")),
    }


_ESTABLISHMENTS_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT p.category_key AS group_key, p.name AS group_name, c.category_key, c.name AS category_name,
       count(*) AS establishments
FROM business.establishment e
JOIN ta ON ST_Covers(ta.geom, e.geom)
JOIN business.category c USING (category_key)
JOIN business.category p ON p.category_key = c.parent_key
GROUP BY p.category_key, p.name, p.sort_order, c.category_key, c.name, c.sort_order
ORDER BY p.sort_order, c.sort_order
"""

_PARCELS_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT count(*) AS parcels,
       count(*) FILTER (WHERE is_vacant_lot) AS vacant_lots,
       count(*) FILTER (WHERE is_vacant_building) AS vacant_buildings,
       CASE
           WHEN count(assessed_land_value) + count(assessed_improvement_value) = 0 THEN NULL
           ELSE sum(COALESCE(assessed_land_value, 0) + COALESCE(assessed_improvement_value, 0))
       END AS assessed_value_total,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY year_built) AS median_year_built
FROM property.parcel p JOIN ta ON ST_Covers(ta.geom, p.centroid)
"""

_PARCELS_BY_OWNER_TYPE_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT COALESCE(p.owner_type, 'unknown') AS owner_type,
       count(*) AS parcels,
       CASE
           WHEN count(p.assessed_land_value) + count(p.assessed_improvement_value) = 0 THEN NULL
           ELSE sum(COALESCE(p.assessed_land_value, 0) + COALESCE(p.assessed_improvement_value, 0))
       END AS assessed_value
FROM property.parcel p JOIN ta ON ST_Covers(ta.geom, p.centroid)
GROUP BY COALESCE(p.owner_type, 'unknown')
ORDER BY owner_type
"""

_DESIGNATIONS_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom),
shares AS (
    SELECT da.program, da.name,
           ST_Area(ST_Intersection(ta.geom, da.geom)::geography)
               / NULLIF(ST_Area(ta.geom::geography), 0) AS share
    FROM geo.designated_area da
    JOIN ta ON da.geom && ta.geom AND ST_Intersects(da.geom, ta.geom)
)
SELECT program, name, round(share::numeric, 3) AS share_of_area
FROM shares
WHERE share > 0
ORDER BY program, share DESC, name
"""

_COUNTY_FOR_AREA_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT g.geoid
FROM geo.geography g, ta
WHERE g.geography_type = 'county' AND ST_Covers(g.geom, ST_PointOnSurface(ta.geom))
ORDER BY g.geoid
LIMIT 1
"""

_REAL_DEED_CONDITION_SQL = (
    "s.deed_liber IS NOT NULL AND s.deed_folio IS NOT NULL "
    "AND s.deed_liber !~ '99999$' AND s.deed_folio <> '9999'"
)
_REAL_DEED_KEY_SQL = (
    f"CASE WHEN {_REAL_DEED_CONDITION_SQL} "
    "THEN s.deed_liber || '|' || s.deed_folio || '|' || s.deed_date::text "
    "ELSE 'row:' || s.parcel_sale_id::text END"
)

_MARKET_SALES_SQL = sql.SQL("""
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom),
s AS (
  SELECT DISTINCT ON (deed_key, s.source_parcel_id)
         s.parcel_sale_id, s.source_parcel_id, s.sale_number, s.price, s.is_arms_length, s.deed_key
  FROM (
    SELECT s.parcel_sale_id, s.source_parcel_id, s.sale_number, s.price, s.is_arms_length,
           {deed_key_sql} AS deed_key
    FROM property.parcel_sale s
    JOIN property.parcel p USING (jurisdiction_geoid, source_parcel_id)
    JOIN ta ON ST_Covers(ta.geom, p.centroid)
    WHERE s.deed_date >= (current_date - interval '36 months')::date
      AND s.deed_date <= current_date
  ) s
  ORDER BY deed_key, s.source_parcel_id, s.sale_number DESC NULLS LAST, s.parcel_sale_id DESC
),
deeds AS (
  SELECT deed_key, bool_or(is_arms_length) AS arms_length, sum(price) AS price, count(price) AS priced
  FROM s GROUP BY deed_key
)
SELECT count(*) FILTER (WHERE arms_length AND priced > 0) AS arms_length_sales,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY price) FILTER (WHERE arms_length AND priced > 0) AS median_price,
       sum(price) FILTER (WHERE arms_length AND priced > 0) AS total_volume,
       count(*) AS all_transfers,
       (SELECT count(*) FROM s) AS parcel_transfers
FROM deeds
""").format(deed_key_sql=sql.SQL(_REAL_DEED_KEY_SQL))

IMPLAUSIBLE_PERMIT_COST = 1_000_000_000

_MARKET_PERMITS_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT count(*) AS permits,
       sum(m.declared_cost) FILTER (WHERE m.declared_cost < %s) AS declared_cost_total,
       count(*) FILTER (WHERE m.declared_cost >= %s) AS implausible_cost_excluded
FROM property.permit m
JOIN property.parcel p USING (jurisdiction_geoid, source_parcel_id)
JOIN ta ON ST_Covers(ta.geom, p.centroid)
WHERE m.issued_date >= (current_date - interval '36 months')::date
  AND m.issued_date <= current_date
"""

_MARKET_PERMIT_TYPES_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom)
SELECT m.case_type, count(*) AS permits,
       sum(m.declared_cost) FILTER (WHERE m.declared_cost < %s) AS declared_cost
FROM property.permit m
JOIN property.parcel p USING (jurisdiction_geoid, source_parcel_id)
JOIN ta ON ST_Covers(ta.geom, p.centroid)
WHERE m.issued_date >= (current_date - interval '36 months')::date
  AND m.issued_date <= current_date
GROUP BY m.case_type
ORDER BY permits DESC, declared_cost DESC NULLS LAST, m.case_type NULLS LAST
LIMIT 8
"""

# County-scoped loads are the unit of coverage: a dataset covers the counties it has a complete
# current run for. `known` is false when that cannot be established (a sample load, or a run whose
# county boundary is not loaded).
_COVERAGE_SQL = """
WITH ta AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS geom),
loaded AS (
    SELECT d.target_table, ST_Union(g.geom) AS geom,
           bool_and(g.geography_id IS NOT NULL AND r.parameters->>'limit' IS NULL) AS known
    FROM meta.ingestion_run r
    JOIN meta.dataset d USING (dataset_id)
    LEFT JOIN geo.geography g ON g.geography_type = 'county' AND r.coverage_key = 'county:' || g.geoid
    WHERE r.is_current AND d.target_table = ANY(%s)
    GROUP BY d.target_table
)
SELECT loaded.target_table, loaded.known,
       ST_Area(ST_Intersection(loaded.geom, ta.geom)::geography) / NULLIF(ST_Area(ta.geom::geography), 0) AS ratio
FROM loaded, ta
"""

_COUNTY_HISTORY_STATUS_SQL = """
SELECT d.target_table,
       bool_or(r.parameters->>'limit' IS NOT NULL) AS partial
FROM meta.ingestion_run r
JOIN meta.dataset d USING (dataset_id)
WHERE r.is_current AND d.target_table = ANY(%s)
  AND r.coverage_key = 'county:' || %s
GROUP BY d.target_table
"""


def dataset_coverage(conn: psycopg.Connection, area_geojson: str) -> dict[str, float | None]:
    """Share of the area lying in counties where each point/parcel table is fully loaded.

    0.0 means nothing is loaded there; None means data is loaded but its extent is unknown.
    """
    tables = [
        "business.establishment", "property.parcel", "property.parcel_sale", "property.permit",
    ]
    ratios: dict[str, float | None] = dict.fromkeys(tables, 0.0)
    for row in conn.execute(_COVERAGE_SQL, (area_geojson, tables)):
        ratios[row["target_table"]] = min(row["ratio"] or 0.0, 1.0) if row["known"] else None
    return ratios


def county_history_status(
    conn: psycopg.Connection,
    jurisdiction_geoid: str,
    tables: list[str],
) -> dict[str, dict[str, bool]]:
    status = {table: {"loaded": False, "partial": False} for table in tables}
    for row in conn.execute(_COUNTY_HISTORY_STATUS_SQL, (tables, jurisdiction_geoid)):
        status[row["target_table"]] = {"loaded": True, "partial": row["partial"]}
    return status


def _joint_coverage(history_coverage: float | None, parcel_coverage: float | None) -> float | None:
    if history_coverage == 0 or parcel_coverage == 0:
        return 0.0
    if history_coverage is None or parcel_coverage is None:
        return None
    return min(history_coverage, parcel_coverage)


_SOURCES_SQL = """
SELECT dataset_key, dataset_name, source_name, publisher, access_class, license_name, license_verified,
       quality_status, vintage, effective_date, ingested_at, geographic_coverage
FROM meta.dataset_status
WHERE ingestion_run_id IS NOT NULL AND dataset_key = ANY(%s)
ORDER BY dataset_key, coverage_key
"""

SUMMARY_DATASETS = [
    "acs5_demographics", "lodes_wac", "osm_establishments", "baltimore_parcels",
    "baltimore_sales_history", "baltimore_permits",
    "md_opportunity_zone_2", "md_opportunity_zone_1", "md_enterprise_zone",
    "md_enterprise_zone_focus_area", "md_sustainable_community", "md_brni_area",
    "md_arts_entertainment_district", "baltimore_chap_historic_district",
    "baltimore_community_associations", "bls_qcew", "bls_qcew_industry_titles", "bls_laus",
]


def market_activity(
    conn: psycopg.Connection,
    area_geojson: str,
    sales_coverage: float | None,
    permits_coverage: float | None,
) -> dict:
    since = conn.execute(
        "SELECT (current_date - interval '36 months')::date AS since"
    ).fetchone()["since"]

    sales = None
    if sales_coverage != 0:
        sales = conn.execute(_MARKET_SALES_SQL, (area_geojson,)).fetchone()

    permits = None
    if permits_coverage != 0:
        permit_summary = conn.execute(
            _MARKET_PERMITS_SQL,
            (area_geojson, IMPLAUSIBLE_PERMIT_COST, IMPLAUSIBLE_PERMIT_COST),
        ).fetchone()
        permit_summary["by_case_type"] = conn.execute(
            _MARKET_PERMIT_TYPES_SQL, (area_geojson, IMPLAUSIBLE_PERMIT_COST)
        ).fetchall()
        permits = permit_summary

    return {
        "window_months": 36,
        "since": since,
        "sales": {"coverage_ratio": sales_coverage, "summary": sales},
        "permits": {"coverage_ratio": permits_coverage, "summary": permits},
    }


def summarize(conn: psycopg.Connection, area_geojson: str) -> dict:
    """Everything the Trade Area module reports for one area of interest."""
    area_sqm = conn.execute(
        "SELECT ST_Area(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)::geography) AS a", (area_geojson,)
    ).fetchone()["a"]
    weights, covered_sqm = block_group_weights(conn, area_geojson)
    observations = conn.execute(_OBSERVATIONS_SQL, (list(weights),)).fetchall() if weights else []
    totals = apportion(observations, weights)

    population = totals.get("population_total")
    coverage = min(covered_sqm / area_sqm, 1.0) if area_sqm else 0.0
    partial_share = ratio(population["partial"], population["value"]) if population else None
    confidence = confidence_level(coverage, partial_share or 0.0, population["value"] if population else None)

    data_coverage = dataset_coverage(conn, area_geojson)
    establishment_coverage = data_coverage["business.establishment"]
    parcel_coverage = data_coverage["property.parcel"]
    sales_coverage = _joint_coverage(data_coverage["property.parcel_sale"], parcel_coverage)
    permits_coverage = _joint_coverage(data_coverage["property.permit"], parcel_coverage)

    # No rows found where nothing is loaded means "unknown", not zero.
    parcels = None
    parcels_by_owner_type = None
    if parcel_coverage != 0:
        parcels = conn.execute(_PARCELS_SQL, (area_geojson,)).fetchone()
        parcels_by_owner_type = conn.execute(_PARCELS_BY_OWNER_TYPE_SQL, (area_geojson,)).fetchall()

    groups: dict[str, dict] = {}
    for row in conn.execute(_ESTABLISHMENTS_SQL, (area_geojson,)) if establishment_coverage != 0 else []:
        group = groups.setdefault(
            row["group_key"],
            {"group_key": row["group_key"], "name": row["group_name"], "establishments": 0, "categories": []},
        )
        group["establishments"] += row["establishments"]
        group["categories"].append(
            {"category_key": row["category_key"], "name": row["category_name"],
             "establishments": row["establishments"]}
        )

    designations = conn.execute(_DESIGNATIONS_SQL, (area_geojson,)).fetchall()
    for designation in designations:
        designation["program_label"] = PROGRAM_LABELS[designation["program"]]
    county = conn.execute(_COUNTY_FOR_AREA_SQL, (area_geojson,)).fetchone()

    return {
        "area": {"geometry": json.loads(area_geojson), "area_sqm": area_sqm},
        "county_geoid": county["geoid"] if county else None,
        "is_estimate": True,
        "method": "areal_weighting_block_group",
        "methodology_ref": "docs/06-methodology.md#trade-area",
        "confidence": {
            "level": confidence,
            "block_groups": len(weights),
            "block_groups_partial": sum(1 for w in weights.values() if w < 1.0),
            "coverage_ratio": coverage,
            "partial_weight_share": partial_share,
        },
        "estimates": [
            {"variable_key": key, "label": e["label"], "unit": e["unit"], "value": e["value"], "moe": e["moe"]}
            for key, e in totals.items()
        ],
        "derived": derived_metrics(totals),
        "establishments": {
            "coverage_ratio": establishment_coverage,
            "total": sum(g["establishments"] for g in groups.values()) if establishment_coverage != 0 else None,
            "groups": list(groups.values()),
        },
        "parcels": {
            "coverage_ratio": parcel_coverage,
            "summary": parcels,
            "by_owner_type": parcels_by_owner_type,
        },
        "designations": designations,
        "market_activity": market_activity(conn, area_geojson, sales_coverage, permits_coverage),
        "sources": conn.execute(_SOURCES_SQL, (SUMMARY_DATASETS,)).fetchall(),
    }
