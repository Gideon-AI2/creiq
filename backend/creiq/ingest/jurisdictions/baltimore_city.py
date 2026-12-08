"""City of Baltimore open-data connectors: neighborhoods, zoning, real property parcels.

Each jurisdiction gets one module like this that maps local layers onto the shared CREIQ tables.
"""

import json
import re
from datetime import date

import psycopg

from creiq.ingest import arcgis
from creiq.ingest.geography import GeographyRow, delete_stale, upsert_geographies
from creiq.ingest.provenance import ingestion_run
from creiq.owner import classify_owner

COUNTY_GEOID = "24510"
_SERVICES = "https://services1.arcgis.com/UWYHeuuJISiGmgXx/arcgis/rest/services"
NEIGHBORHOODS_LAYER = f"{_SERVICES}/Neighborhood_Statistical_Area_(NSA)_Boundaries_(1)/FeatureServer/0"
ZONING_LAYER = f"{_SERVICES}/Zoning_/FeatureServer/0"
PARCELS_LAYER = f"{_SERVICES}/Real_Property_Parcel_Map/FeatureServer/0"

PARCEL_FIELDS = [
    "PIN", "FULLADDR", "ZIP_CODE", "NEIGHBOR", "USEGROUP", "ZONECODE", "YEAR_BUILD", "STRUCTAREA",
    "DWELUNIT", "CURRLAND", "CURRIMPR", "SALEDATE", "SALEPRIC", "NO_IMPRV", "VACIND",
    "OWNER_1", "OWNER_2", "OWNER_3", "MAILTOADD",
]
_OWNER_ENTITY_TYPES = {"llc", "corporation", "government", "institution"}
_OWNER_CARE_OF_LINE = re.compile(
    r"^\s*(?:C\s*/\s*O\b|ATTN\b|ATTENTION\b|CARE OF\b|%)",
    re.IGNORECASE,
)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _text(value) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _positive(value) -> float | None:
    return float(value) if isinstance(value, int | float) and value > 0 else None


def parse_sale_date(raw) -> date | None:
    """The city file stores sale dates as MMDDYYYY text; anything else is treated as unknown."""
    raw = _text(raw)
    if raw is None or len(raw) != 8 or not raw.isdigit():
        return None
    try:
        return date(int(raw[4:]), int(raw[:2]), int(raw[2:4]))
    except ValueError:
        return None


def parcel_row(props: dict) -> dict | None:
    pin = _text(props.get("PIN"))
    if pin is None:
        return None
    owner_lines = [
        value for field in ("OWNER_1", "OWNER_2", "OWNER_3")
        if (value := _text(props.get(field))) is not None
    ]
    owner_name = " ".join(owner_lines) or None
    entity_lines = []
    for line in owner_lines:
        if _OWNER_CARE_OF_LINE.match(line):
            break
        if classify_owner(line) == "trust":
            continue
        entity_lines.append(line)
    entity_candidate = " ".join(entity_lines) or None
    owner_entity_name = (
        entity_candidate
        if entity_candidate and classify_owner(entity_candidate) in _OWNER_ENTITY_TYPES
        else None
    )
    year_built = props.get("YEAR_BUILD")
    units = props.get("DWELUNIT")
    return {
        "source_parcel_id": pin,
        "owner_name": owner_name,
        "owner_entity_name": owner_entity_name,
        "owner_type": classify_owner(owner_name),
        "owner_mailing_address": _text(props.get("MAILTOADD")),
        "address": _text(props.get("FULLADDR")),
        "zip_code": _text(props.get("ZIP_CODE")),
        "neighborhood_name": _text(props.get("NEIGHBOR")),
        "use_group": _text(props.get("USEGROUP")),
        "zoning_code": _text(props.get("ZONECODE")),
        "year_built": int(year_built) if isinstance(year_built, int | float) and year_built > 0 else None,
        "structure_area_sqft": _positive(props.get("STRUCTAREA")),
        "dwelling_units": int(units) if isinstance(units, int | float) and units > 0 else None,
        "assessed_land_value": _positive(props.get("CURRLAND")),
        "assessed_improvement_value": _positive(props.get("CURRIMPR")),
        "last_sale_date": parse_sale_date(props.get("SALEDATE")),
        "last_sale_price": _positive(props.get("SALEPRIC")),
        "is_vacant_lot": _text(props.get("NO_IMPRV")) == "Y",
        "is_vacant_building": _text(props.get("VACIND")) == "Y",
    }


def ingest_neighborhoods(conn: psycopg.Connection) -> dict:
    info = arcgis.layer_info(NEIGHBORHOODS_LAYER)
    effective = arcgis.last_edit_date(info)
    rows = [
        GeographyRow(
            geography_type="neighborhood",
            geoid=f"{COUNTY_GEOID}-neighborhood-{slugify(f['properties']['Name'])}",
            name=f["properties"]["Name"].strip(),
            state_fips=COUNTY_GEOID[:2],
            county_geoid=COUNTY_GEOID,
            geom=json.dumps(f["geometry"]),
        )
        for f in arcgis.iter_features(NEIGHBORHOODS_LAYER, ["Name"])
        if f.get("geometry") and _text(f["properties"].get("Name"))
    ]
    vintage = effective.isoformat() if effective else "unknown"
    with ingestion_run(
        conn,
        dataset_key="baltimore_neighborhoods",
        coverage_key=f"county:{COUNTY_GEOID}",
        geographic_coverage="Baltimore City",
        vintage=vintage,
        effective_date=effective,
        source_url=NEIGHBORHOODS_LAYER,
    ) as run:
        run.row_count = upsert_geographies(conn, run, rows, vintage=vintage, geom_format="geojson_4326")
        delete_stale(conn, run, "geo.geography", "geography_type = 'neighborhood' AND county_geoid = %s",
                     (COUNTY_GEOID,))
        run.notes = {"source_feature_count": arcgis.feature_count(NEIGHBORHOODS_LAYER)}
    return {"neighborhoods": len(rows)}


def ingest_zoning(conn: psycopg.Connection) -> dict:
    info = arcgis.layer_info(ZONING_LAYER)
    effective = arcgis.last_edit_date(info)
    oid = info["objectIdField"]
    sql = """
        WITH g AS (
            SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
                ST_SetSRID(ST_GeomFromGeoJSON(%(geom)s), 4326)), 3)) AS geom
        )
        INSERT INTO property.zoning_district
            (jurisdiction_geoid, source_record_id, zone_code, overlay, reference_url, geom, ingestion_run_id)
        SELECT %(jurisdiction)s, %(source_record_id)s, %(zone_code)s, %(overlay)s, %(reference_url)s,
               g.geom, %(run_id)s
        FROM g WHERE NOT ST_IsEmpty(g.geom)
        ON CONFLICT (jurisdiction_geoid, source_record_id) DO UPDATE SET
            zone_code = EXCLUDED.zone_code, overlay = EXCLUDED.overlay,
            reference_url = EXCLUDED.reference_url, geom = EXCLUDED.geom,
            ingestion_run_id = EXCLUDED.ingestion_run_id
    """
    with ingestion_run(
        conn,
        dataset_key="baltimore_zoning",
        coverage_key=f"county:{COUNTY_GEOID}",
        geographic_coverage="Baltimore City",
        vintage=effective.isoformat() if effective else "unknown",
        effective_date=effective,
        source_url=ZONING_LAYER,
    ) as run:
        batch = []
        for f in arcgis.iter_features(ZONING_LAYER, [oid, "Zoning", "overlay", "URL"]):
            props = f["properties"]
            zone = _text(props.get("Zoning"))
            if not f.get("geometry") or zone is None:
                continue
            batch.append({
                "jurisdiction": COUNTY_GEOID,
                "source_record_id": str(props[oid]),
                "zone_code": zone,
                "overlay": _text(props.get("overlay")),
                "reference_url": _text(props.get("URL")),
                "geom": json.dumps(f["geometry"]),
                "run_id": run.ingestion_run_id,
            })
        with conn.cursor() as cur:
            cur.executemany(sql, batch)
        delete_stale(conn, run, "property.zoning_district", "jurisdiction_geoid = %s", (COUNTY_GEOID,))
        run.row_count = len(batch)
        run.notes = {"source_feature_count": arcgis.feature_count(ZONING_LAYER)}
    return {"zoning_districts": run.row_count}


_PARCEL_COLUMNS = [
    "source_parcel_id", "owner_name", "owner_entity_name", "owner_type", "owner_mailing_address",
    "address", "zip_code", "neighborhood_name", "use_group", "zoning_code",
    "year_built", "structure_area_sqft", "dwelling_units", "assessed_land_value",
    "assessed_improvement_value", "last_sale_date", "last_sale_price", "is_vacant_lot",
    "is_vacant_building",
]

# The source repeats a PIN for multi-part parcels. Parts met within one run are unioned into a
# single parcel; a PIN first seen in an earlier run is replaced.
_PARCEL_SQL = f"""
    WITH g AS (
        SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
            ST_SetSRID(ST_GeomFromGeoJSON(%(geom)s), 4326)), 3)) AS geom
    )
    INSERT INTO property.parcel
        (jurisdiction_geoid, {", ".join(_PARCEL_COLUMNS)}, lot_area_sqm, geom, centroid, ingestion_run_id)
    SELECT %(jurisdiction)s, {", ".join(f"%({c})s" for c in _PARCEL_COLUMNS)},
           0, g.geom, ST_PointOnSurface(g.geom), %(run_id)s
    FROM g WHERE NOT ST_IsEmpty(g.geom)
    ON CONFLICT (jurisdiction_geoid, source_parcel_id) DO UPDATE SET
        {", ".join(f"{c} = EXCLUDED.{c}" for c in _PARCEL_COLUMNS[1:])},
        geom = CASE WHEN property.parcel.ingestion_run_id = EXCLUDED.ingestion_run_id
                    THEN ST_Multi(ST_CollectionExtract(ST_Union(property.parcel.geom, EXCLUDED.geom), 3))
                    ELSE EXCLUDED.geom END,
        ingestion_run_id = EXCLUDED.ingestion_run_id
"""  # noqa: S608 - column names are the fixed list above


def ingest_parcels(conn: psycopg.Connection, *, limit: int | None = None) -> dict:
    """Load the Real Property Parcel Map. `limit` loads a sample for development."""
    info = arcgis.layer_info(PARCELS_LAYER)
    effective = arcgis.last_edit_date(info)
    with ingestion_run(
        conn,
        dataset_key="baltimore_parcels",
        coverage_key=f"county:{COUNTY_GEOID}",
        geographic_coverage="Baltimore City" + (f" (sample of {limit})" if limit else ""),
        vintage=effective.isoformat() if effective else "unknown",
        effective_date=effective,
        source_url=PARCELS_LAYER,
        parameters={"limit": limit},
    ) as run:
        features = skipped = 0
        batch: list[dict] = []

        def flush() -> None:
            with conn.cursor() as cur:
                cur.executemany(_PARCEL_SQL, batch)
            batch.clear()

        for f in arcgis.iter_features(PARCELS_LAYER, PARCEL_FIELDS):
            row = parcel_row(f["properties"]) if f.get("geometry") else None
            if row is None:
                skipped += 1
                continue
            batch.append({**row, "jurisdiction": COUNTY_GEOID, "geom": json.dumps(f["geometry"]),
                          "run_id": run.ingestion_run_id})
            features += 1
            if len(batch) >= 2000:
                flush()
            if limit and features >= limit:
                break
        flush()
        conn.execute(
            """
            UPDATE property.parcel
            SET centroid = ST_PointOnSurface(geom), lot_area_sqm = ST_Area(geom::geography)
            WHERE ingestion_run_id = %s
            """,
            (run.ingestion_run_id,),
        )
        if not limit:
            delete_stale(conn, run, "property.parcel", "jurisdiction_geoid = %s", (COUNTY_GEOID,))
        run.row_count = conn.execute(
            "SELECT count(*) AS n FROM property.parcel WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["n"]
        run.notes = {
            "source_feature_count": arcgis.feature_count(PARCELS_LAYER),
            "features_read": features,
            "features_skipped": skipped,
            "multi_part_features_merged": features - run.row_count,
        }
    return {"parcels": run.row_count, **run.notes}
