"""OpenStreetMap establishments from a Geofabrik state extract, classified into CREIQ categories."""

from datetime import date

import psycopg

from creiq.ingest import http
from creiq.ingest.fips import STATE_GEOFABRIK, split_county
from creiq.ingest.geography import county_bbox, delete_stale
from creiq.ingest.provenance import ingestion_run
from creiq.ingest.registry import load_categories

GEOFABRIK_URL = "https://download.geofabrik.de/north-america/us/{state}-latest.osm.pbf"
TAG_KEYS = ("shop", "amenity", "leisure", "tourism")
# Values that mean "not an operating business".
_EXCLUDED = {"shop=vacant", "shop=no", "shop=yes"}


class CategoryMatcher:
    """Maps OSM tags to a CREIQ category. Exact key=value rules win over key=* wildcards."""

    def __init__(self, categories: list[dict] | None = None):
        self.exact: dict[str, str] = {}
        self.wildcard: dict[str, str] = {}
        for parent in categories if categories is not None else load_categories():
            for child in parent["children"]:
                for rule in child["match"]:
                    key, _, value = rule.partition("=")
                    target = self.wildcard if value == "*" else self.exact
                    lookup = key if value == "*" else rule
                    if lookup in target:
                        raise ValueError(f"OSM rule {rule!r} is mapped twice")
                    target[lookup] = child["key"]

    def classify(self, tags) -> tuple[str, str] | None:
        """Return (category_key, 'key=value') or None when the feature is not a tracked business."""
        present = [(key, tags.get(key)) for key in TAG_KEYS if tags.get(key)]
        for key, value in present:
            tag = f"{key}={value}"
            if tag in _EXCLUDED:
                return None
            if tag in self.exact:
                return self.exact[tag], tag
        for key, value in present:
            if key in self.wildcard:
                return self.wildcard[key], f"{key}={value}"
        return None


def _address(tags) -> str | None:
    number, street = tags.get("addr:housenumber"), tags.get("addr:street")
    if street:
        return f"{number} {street}" if number else street
    return None


def read_establishments(pbf_path, bbox: tuple[float, float, float, float], matcher: CategoryMatcher):
    """Yield establishment dicts for nodes and ways inside `bbox` (xmin, ymin, xmax, ymax).

    Ways (building outlines) are placed at the mean of their node coordinates. Relations are
    not read, so a business mapped only as a multipolygon relation is missed.
    """
    import osmium

    xmin, ymin, xmax, ymax = bbox
    processor = (
        osmium.FileProcessor(str(pbf_path), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.KeyFilter(*TAG_KEYS))
    )
    for obj in processor:
        match = matcher.classify(obj.tags)
        if match is None:
            continue
        if obj.is_node():
            if not obj.location.valid():
                continue
            lon, lat, kind = obj.location.lon, obj.location.lat, "node"
        else:
            points = [(n.lon, n.lat) for n in obj.nodes if n.location.valid()]
            if not points:
                continue
            lon = sum(p[0] for p in points) / len(points)
            lat = sum(p[1] for p in points) / len(points)
            kind = "way"
        if not (xmin <= lon <= xmax and ymin <= lat <= ymax):
            continue
        yield {
            "source_record_id": f"{kind}/{obj.id}",
            "name": obj.tags.get("name"),
            "brand": obj.tags.get("brand"),
            "brand_wikidata": obj.tags.get("brand:wikidata"),
            "category_key": match[0],
            "source_category": match[1],
            "address": _address(obj.tags),
            "postcode": obj.tags.get("addr:postcode"),
            "lon": lon,
            "lat": lat,
        }


def extract_timestamp(pbf_path) -> date:
    """Date the extract was cut from OSM, from the PBF header; falls back to the download date."""
    import osmium

    reader = osmium.io.Reader(str(pbf_path))
    try:
        stamp = reader.header().get("osmosis_replication_timestamp")
    finally:
        reader.close()
    if stamp:
        return date.fromisoformat(stamp[:10])
    return date.fromtimestamp(pbf_path.stat().st_mtime)


_SQL = """
    INSERT INTO business.establishment
        (source_key, source_record_id, name, brand, brand_wikidata, category_key, source_category,
         address, postcode, geom, ingestion_run_id)
    VALUES ('osm', %(source_record_id)s, %(name)s, %(brand)s, %(brand_wikidata)s, %(category_key)s,
            %(source_category)s, %(address)s, %(postcode)s,
            ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326), %(run_id)s)
    ON CONFLICT (source_key, source_record_id) DO UPDATE SET
        name = EXCLUDED.name, brand = EXCLUDED.brand, brand_wikidata = EXCLUDED.brand_wikidata,
        category_key = EXCLUDED.category_key, source_category = EXCLUDED.source_category,
        address = EXCLUDED.address, postcode = EXCLUDED.postcode, geom = EXCLUDED.geom,
        ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def ingest_osm(conn: psycopg.Connection, county_geoid: str, *, refresh: bool = False) -> dict:
    state, _ = split_county(county_geoid)
    if state not in STATE_GEOFABRIK:
        raise LookupError(f"no Geofabrik extract name registered for state {state}")
    url = GEOFABRIK_URL.format(state=STATE_GEOFABRIK[state])
    path = http.download(url, refresh=refresh)
    bbox = county_bbox(conn, county_geoid)
    matcher = CategoryMatcher()
    extract_date = extract_timestamp(path)
    with ingestion_run(
        conn,
        dataset_key="osm_establishments",
        coverage_key=f"county:{county_geoid}",
        geographic_coverage=f"County {county_geoid}",
        vintage=extract_date.isoformat(),
        effective_date=extract_date,
        source_url=url,
    ) as run:
        batch = [{**row, "run_id": run.ingestion_run_id} for row in read_establishments(path, bbox, matcher)]
        with conn.cursor() as cur:
            cur.executemany(_SQL, batch)
        # Keep only points inside the county; the bounding box overshoots its outline.
        conn.execute(
            """
            DELETE FROM business.establishment e
            WHERE e.ingestion_run_id = %s AND NOT EXISTS (
                SELECT 1 FROM geo.geography c
                WHERE c.geography_type = 'county' AND c.geoid = %s AND ST_Covers(c.geom, e.geom))
            """,
            (run.ingestion_run_id, county_geoid),
        )
        # Rows from earlier runs that fall in this county and were not refreshed no longer exist in OSM.
        delete_stale(
            conn, run, "business.establishment",
            "source_key = 'osm' AND EXISTS (SELECT 1 FROM geo.geography c WHERE c.geography_type = 'county' "
            "AND c.geoid = %s AND ST_Covers(c.geom, business.establishment.geom))",
            (county_geoid,),
        )
        run.row_count = conn.execute(
            "SELECT count(*) AS n FROM business.establishment WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["n"]
    return {"establishments": run.row_count}
