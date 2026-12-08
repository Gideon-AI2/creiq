"""Minimal ArcGIS REST feature-layer client: metadata and paged GeoJSON queries."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

from creiq.ingest import http


def layer_info(layer_url: str) -> dict:
    return http.get_json(layer_url, {"f": "json"})


def last_edit_date(info: dict) -> date | None:
    millis = (info.get("editingInfo") or {}).get("lastEditDate")
    return datetime.fromtimestamp(millis / 1000, tz=UTC).date() if millis else None


def object_id_field(info: dict) -> str:
    """Map-service tables omit `objectIdField`; the field list always types it."""
    return info.get("objectIdField") or next(
        f["name"] for f in info["fields"] if f["type"] == "esriFieldTypeOID"
    )


def feature_count(layer_url: str, *, where: str = "1=1") -> int:
    return http.get_json(
        f"{layer_url}/query", {"where": where, "returnCountOnly": "true", "f": "json"}
    )["count"]


def iter_features(
    layer_url: str,
    out_fields: list[str],
    *,
    where: str = "1=1",
    page_size: int = 2000,
) -> Iterator[dict]:
    """Yield every feature as GeoJSON in EPSG:4326, ordered by object id so paging is stable."""
    info = layer_info(layer_url)
    oid = object_id_field(info)
    page_size = min(page_size, info.get("maxRecordCount") or page_size)
    offset = 0
    while True:
        page = http.get_json(
            f"{layer_url}/query",
            {
                "where": where,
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


def iter_rows(
    layer_url: str,
    out_fields: list[str],
    *,
    key_field: str | None = None,
    page_size: int = 2000,
) -> Iterator[dict]:
    """Yield the attributes of every record of a layer or table, without geometry.

    Pages by a stable key (`key > last`) rather than by offset. Tables whose OID is virtual can
    provide a stable natural key with `key_field`.
    """
    info = layer_info(layer_url)
    page_size = min(page_size, info.get("maxRecordCount") or page_size)
    key = key_field if key_field is not None else object_id_field(info)
    fields = ",".join(dict.fromkeys([key, *out_fields]))
    last: int | str = "" if key_field is not None else -1
    while True:
        if key_field is not None:
            escaped_last = str(last).replace("'", "''")
            where = f"{key_field} > '{escaped_last}'"
        else:
            where = f"{key} > {last}"
        page = http.get_json(
            f"{layer_url}/query",
            {
                "where": where,
                "outFields": fields,
                "orderByFields": key,
                "resultRecordCount": page_size,
                "returnGeometry": "false",
                "f": "json",
            },
        )
        features = page.get("features", [])
        if not features:
            return
        for feature in features:
            row = feature["attributes"]
            value = row.get(key)
            if key_field is not None and value is None:
                continue
            yield row
            last = str(value) if key_field is not None else value


def epoch_date(millis) -> date | None:
    """ArcGIS date fields are epoch milliseconds in UTC."""
    if not isinstance(millis, int | float):
        return None
    try:
        return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=millis)).date()
    except (OverflowError, ValueError):
        return None
