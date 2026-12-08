"""Maryland incentive areas and Baltimore historic districts."""

import json
from dataclasses import dataclass
from datetime import date, datetime

import psycopg
from psycopg.types.json import Jsonb

from creiq.ingest import arcgis
from creiq.ingest.geography import delete_stale
from creiq.ingest.provenance import ingestion_run

MD_INCENTIVE_ZONES = (
    "https://mdgeodata.md.gov/imap/rest/services/BusinessEconomy/MD_IncentiveZones/FeatureServer"
)
CHAP_LAYER = "https://services1.arcgis.com/43Lm3JYE3nM91DAF/arcgis/rest/services/CHAP/FeatureServer/0"
BALTIMORE_CITY_GEOID = "24510"

@dataclass(frozen=True)
class Program:
    dataset_key: str
    layer_id: int
    source_record_field: str
    name_field: str
    attribute_fields: tuple[str, ...]
    where: str = "1=1"
    county_field: str | None = None
    designated_field: str | None = None
    designated_is_year: bool = False
    expires_field: str | None = None
    name_prefix: str = ""

    @property
    def fields(self) -> list[str]:
        return list(dict.fromkeys(
            field for field in (
                self.source_record_field,
                self.name_field,
                self.county_field,
                self.designated_field,
                self.expires_field,
                *self.attribute_fields,
            ) if field is not None
        ))


MD_PROGRAMS = (
    Program(
        "md_opportunity_zone_2", 17, "GEOID", "NAMELSA",
        ("pop", "mfi", "mfi_rat", "pov_rte", "rurl_dj", "COUNTY_"),
        where="OZ='Yes'", county_field="COUNTY_",
    ),
    Program(
        "md_opportunity_zone_1", 14, "CT_2010", "CT_2010", ("MHI", "COUNTY_N"),
        where="Selected_T='Yes'", county_field="COUNTY_N", name_prefix="Census tract ",
    ),
    Program(
        "md_enterprise_zone", 4, "OBJECTID", "sitename", ("county", "website"),
        county_field="county", expires_field="Expiration",
    ),
    Program(
        "md_enterprise_zone_focus_area", 5, "OBJECTID", "sitename", ("county", "website"),
        county_field="county",
    ),
    Program(
        "md_sustainable_community", 6, "OBJECTID", "Name", ("County", "Program"),
        county_field="County", designated_field="Date_Des",
    ),
    Program(
        "md_brni_area", 16, "OBJECTID_1", "BRNI_AREAS", ("BRNI_Short",),
        designated_field="Induction_Date1", designated_is_year=True,
    ),
    Program(
        "md_arts_entertainment_district", 2, "OBJECTID", "sitename", ("county", "website"),
        county_field="county",
    ),
)

_PROGRAM_BY_KEY = {program.dataset_key: program for program in MD_PROGRAMS}


def _text(value) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _date_value(value) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, int | float):
        return arcgis.epoch_date(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return date.fromisoformat(cleaned[:10])
        except ValueError:
            try:
                return arcgis.epoch_date(float(cleaned))
            except ValueError:
                return None
    return None


def _year_value(value) -> int | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not numeric.is_integer():
        return None
    year = int(numeric)
    return year if 1900 <= year <= 2100 else None


def _county_geoid(value) -> str | None:
    return BALTIMORE_CITY_GEOID if (_text(value) or "").casefold() == "baltimore city" else None


def parse_md_area(program: str, properties: dict) -> dict | None:
    spec = _PROGRAM_BY_KEY[program]
    source_record_id = _text(properties.get(spec.source_record_field))
    raw_name = _text(properties.get(spec.name_field))
    if source_record_id is None or raw_name is None:
        return None
    attributes = {field: properties.get(field) for field in spec.attribute_fields}
    designated_on = _date_value(properties.get(spec.designated_field)) if spec.designated_field else None
    if spec.designated_is_year:
        induction_year = _year_value(properties.get(spec.designated_field))
        designated_on = date(induction_year, 1, 1) if induction_year is not None else None
        attributes["induction_year"] = induction_year
    return {
        "program": program,
        "source_record_id": source_record_id,
        "name": f"{spec.name_prefix}{raw_name}",
        "state_fips": "24",
        "county_geoid": _county_geoid(properties.get(spec.county_field)) if spec.county_field else None,
        "designated_on": designated_on,
        "expires_on": _date_value(properties.get(spec.expires_field)) if spec.expires_field else None,
        "attributes": attributes,
        "reference_url": None,
    }


def parse_chap_area(properties: dict) -> dict | None:
    source_record_id = _text(properties.get("OBJECTID"))
    name = _text(properties.get("AREA_NAME"))
    if source_record_id is None or name is None:
        return None
    return {
        "program": "baltimore_chap_historic_district",
        "source_record_id": source_record_id,
        "name": name,
        "state_fips": "24",
        "county_geoid": BALTIMORE_CITY_GEOID,
        "designated_on": None,
        "expires_on": None,
        "attributes": {field: properties.get(field) for field in ("AREA_TYPE", "CHAPcode", "ACRE")},
        "reference_url": _text(properties.get("URL")),
    }


_UPSERT_SQL = """
WITH g AS (
    SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
        ST_SetSRID(ST_GeomFromGeoJSON(%(geometry)s), 4326)), 3)) AS geom
)
INSERT INTO geo.designated_area
    (program, source_record_id, name, state_fips, county_geoid, designated_on, expires_on,
     attributes, reference_url, geom, ingestion_run_id)
SELECT %(program)s, %(source_record_id)s, %(name)s, %(state_fips)s, %(county_geoid)s,
       %(designated_on)s, %(expires_on)s, %(attributes)s, %(reference_url)s, g.geom, %(run_id)s
FROM g WHERE NOT ST_IsEmpty(g.geom)
ON CONFLICT (program, source_record_id) DO UPDATE SET
    name = EXCLUDED.name, state_fips = EXCLUDED.state_fips, county_geoid = EXCLUDED.county_geoid,
    designated_on = EXCLUDED.designated_on, expires_on = EXCLUDED.expires_on,
    attributes = EXCLUDED.attributes, reference_url = EXCLUDED.reference_url,
    geom = EXCLUDED.geom, ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def _load_layer(
    conn: psycopg.Connection,
    *,
    dataset_key: str,
    program: str,
    layer_url: str,
    fields: list[str],
    coverage_key: str,
    geographic_coverage: str,
    parser,
    where: str = "1=1",
    statewide: bool = False,
) -> dict:
    info = arcgis.layer_info(layer_url)
    effective = arcgis.last_edit_date(info)
    batch: list[dict] = []
    records_read = 0
    records_skipped = 0
    with ingestion_run(
        conn,
        dataset_key=dataset_key,
        coverage_key=coverage_key,
        geographic_coverage=geographic_coverage,
        vintage=effective.isoformat() if effective else "unknown",
        effective_date=effective,
        source_url=layer_url,
    ) as run:
        for feature in arcgis.iter_features(layer_url, fields, where=where):
            records_read += 1
            area = parser(feature.get("properties") or {})
            geometry = feature.get("geometry")
            if area is None or geometry is None:
                records_skipped += 1
                continue
            batch.append({
                **area,
                "geometry": json.dumps(geometry),
                "attributes": Jsonb(area["attributes"]),
                "run_id": run.ingestion_run_id,
            })
        if batch:
            with conn.cursor() as cur:
                cur.executemany(_UPSERT_SQL, batch)
        if statewide:
            delete_stale(
                conn, run, "geo.designated_area",
                "program = %s AND state_fips = %s", (program, "24"),
            )
        else:
            delete_stale(conn, run, "geo.designated_area", "program = %s", (program,))
        run.row_count = conn.execute(
            "SELECT count(*) FROM geo.designated_area WHERE ingestion_run_id = %s AND program = %s",
            (run.ingestion_run_id, program),
        ).fetchone()["count"]
        run.notes = {
            "source_record_count": arcgis.feature_count(layer_url, where=where),
            "records_read": records_read,
            "records_skipped": records_skipped,
        }
    return {"rows": run.row_count, **run.notes}


def ingest_md_incentive_zones(conn: psycopg.Connection) -> dict[str, dict]:
    result = {}
    for spec in MD_PROGRAMS:
        result[spec.dataset_key] = _load_layer(
            conn,
            dataset_key=spec.dataset_key,
            program=spec.dataset_key,
            layer_url=f"{MD_INCENTIVE_ZONES}/{spec.layer_id}",
            fields=spec.fields,
            coverage_key="state:24",
            geographic_coverage="Maryland",
            parser=lambda properties, key=spec.dataset_key: parse_md_area(key, properties),
            where=spec.where,
            statewide=True,
        )
    return result


def ingest_chap(conn: psycopg.Connection) -> dict:
    return _load_layer(
        conn,
        dataset_key="baltimore_chap_historic_district",
        program="baltimore_chap_historic_district",
        layer_url=CHAP_LAYER,
        fields=["OBJECTID", "AREA_NAME", "AREA_TYPE", "CHAPcode", "ACRE", "URL"],
        coverage_key="county:24510",
        geographic_coverage="Baltimore City",
        parser=parse_chap_area,
    )
