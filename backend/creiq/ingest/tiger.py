"""Census TIGER/Line boundaries (county, tract, block group) and TIGERweb ZCTAs."""

import json

import psycopg
import pyogrio.raw

from creiq.ingest import http
from creiq.ingest.fips import split_county
from creiq.ingest.geography import GeographyRow, county_bbox, delete_stale, upsert_geographies
from creiq.ingest.provenance import ingestion_run

TIGER_BASE = "https://www2.census.gov/geo/tiger/TIGER{year}"
ZCTA_LAYER = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer/1"
)


def _read(path, where: str, columns: list[str]) -> list[dict]:
    meta, _fids, geometry, field_data = pyogrio.raw.read(path, where=where, columns=columns)
    names = list(meta["fields"])
    records = []
    for i in range(len(geometry)):
        record = {name: field_data[j][i] for j, name in enumerate(names)}
        record["geom"] = bytes(geometry[i])
        records.append(record)
    return records


def _tract_label(tractce: str) -> str:
    whole, suffix = int(tractce[:4]), tractce[4:]
    return f"{whole}.{suffix}" if suffix != "00" else str(whole)


def ingest_tiger(conn: psycopg.Connection, county_geoid: str, year: int, *, refresh: bool = False) -> dict:
    state, county = split_county(county_geoid)
    base = TIGER_BASE.format(year=year)
    layers = [
        ("tiger_county", "county", f"{base}/COUNTY/tl_{year}_us_county.zip",
         ["GEOID", "NAMELSAD", "ALAND", "AWATER"]),
        ("tiger_tract", "tract", f"{base}/TRACT/tl_{year}_{state}_tract.zip",
         ["GEOID", "NAMELSAD", "ALAND", "AWATER"]),
        ("tiger_block_group", "block_group", f"{base}/BG/tl_{year}_{state}_bg.zip",
         ["GEOID", "NAMELSAD", "TRACTCE", "ALAND", "AWATER"]),
    ]
    counts = {}
    for dataset_key, geography_type, url, columns in layers:
        path = http.download(url, refresh=refresh)
        records = _read(path, f"GEOID LIKE '{county_geoid}%'", columns)
        if not records:
            raise RuntimeError(f"no {geography_type} features for county {county_geoid} in {url}")
        rows = []
        for rec in records:
            name = str(rec["NAMELSAD"])
            if geography_type == "block_group":
                name = f"{name}, Tract {_tract_label(str(rec['TRACTCE']))}"
            rows.append(
                GeographyRow(
                    geography_type=geography_type,
                    geoid=str(rec["GEOID"]),
                    name=name,
                    state_fips=state,
                    county_geoid=county_geoid,
                    geom=rec["geom"],
                    land_area_sqm=float(rec["ALAND"]),
                    water_area_sqm=float(rec["AWATER"]),
                )
            )
        with ingestion_run(
            conn,
            dataset_key=dataset_key,
            coverage_key=f"county:{county_geoid}",
            geographic_coverage=f"County {county_geoid}",
            vintage=str(year),
            source_url=url,
        ) as run:
            run.row_count = upsert_geographies(conn, run, rows, vintage=str(year), geom_format="wkb_4269")
            delete_stale(conn, run, "geo.geography", "geography_type = %s AND county_geoid = %s",
                         (geography_type, county_geoid))
        counts[geography_type] = len(rows)
    return counts


def ingest_zcta(conn: psycopg.Connection, county_geoid: str) -> dict:
    """Load 2020 ZCTAs that overlap the county. ZCTAs cross county lines, so county_geoid is null."""
    state, _ = split_county(county_geoid)
    xmin, ymin, xmax, ymax = county_bbox(conn, county_geoid)
    params = {
        "where": "1=1",
        "geometry": f"{xmin},{ymin},{xmax},{ymax}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "GEOID,AREALAND,AREAWATER",
        "outSR": "4326",
        "f": "geojson",
    }
    payload = http.get_json(f"{ZCTA_LAYER}/query", params)
    rows = [
        GeographyRow(
            geography_type="zcta",
            geoid=str(f["properties"]["GEOID"]),
            name=f"ZCTA {f['properties']['GEOID']}",
            state_fips=state,
            county_geoid=None,
            geom=json.dumps(f["geometry"]),
            land_area_sqm=float(f["properties"]["AREALAND"]),
            water_area_sqm=float(f["properties"]["AREAWATER"]),
        )
        for f in payload["features"]
    ]
    if not rows:
        raise RuntimeError("TIGERweb returned no ZCTAs")
    with ingestion_run(
        conn,
        dataset_key="tigerweb_zcta",
        coverage_key=f"county:{county_geoid}",
        geographic_coverage=f"ZCTAs overlapping county {county_geoid}",
        vintage="2020",
        source_url=f"{ZCTA_LAYER}/query",
        parameters={"bbox": [xmin, ymin, xmax, ymax]},
    ) as run:
        upsert_geographies(conn, run, rows, vintage="2020", geom_format="geojson_4326")
        # The envelope query also returns ZCTAs that only touch the bounding box.
        conn.execute(
            """
            DELETE FROM geo.geography z USING geo.geography c
            WHERE z.ingestion_run_id = %s AND c.geography_type = 'county' AND c.geoid = %s
              AND ST_Area(ST_Intersection(z.geom, c.geom)::geography) < 0.01 * ST_Area(z.geom::geography)
            """,
            (run.ingestion_run_id, county_geoid),
        )
        run.row_count = conn.execute(
            "SELECT count(*) AS n FROM geo.geography WHERE ingestion_run_id = %s", (run.ingestion_run_id,)
        ).fetchone()["n"]
    return {"zcta": run.row_count}
