"""Minimal ArcGIS REST feature-layer client: metadata and paged GeoJSON queries."""

from collections.abc import Iterator
from datetime import UTC, date, datetime

from creiq.ingest import http


def layer_info(layer_url: str) -> dict:
    return http.get_json(layer_url, {"f": "json"})


def last_edit_date(info: dict) -> date | None:
    millis = (info.get("editingInfo") or {}).get("lastEditDate")
    return datetime.fromtimestamp(millis / 1000, tz=UTC).date() if millis else None


def feature_count(layer_url: str) -> int:
    return http.get_json(f"{layer_url}/query", {"where": "1=1", "returnCountOnly": "true", "f": "json"})["count"]


def iter_features(layer_url: str, out_fields: list[str], *, page_size: int = 2000) -> Iterator[dict]:
    """Yield every feature as GeoJSON in EPSG:4326, ordered by object id so paging is stable."""
    info = layer_info(layer_url)
    oid = info["objectIdField"]
    page_size = min(page_size, info.get("maxRecordCount") or page_size)
    offset = 0
    while True:
        page = http.get_json(
            f"{layer_url}/query",
            {
                "where": "1=1",
                "outFields": ",".join(out_fields),
                "outSR": "4326",
                "orderByFields": oid,
                "resultOffset": offset,
                "resultRecordCount": page_size,
                "f": "geojson",
            },
        )
        features = page.get("features", [])
        if not features:
            return
        yield from features
        offset += len(features)
