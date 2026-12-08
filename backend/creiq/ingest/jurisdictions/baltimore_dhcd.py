"""Baltimore City DHCD (CoDeMap) per-parcel history: deed transfers and permits.

Both tables carry the City block-lot ("3732 006A"), which equals the parcel PIN ("3732006A") once
whitespace is removed.
"""

from collections.abc import Callable

import psycopg

from creiq.ingest import arcgis
from creiq.ingest.jurisdictions.baltimore_city import COUNTY_GEOID, _positive, _text
from creiq.ingest.provenance import ingestion_run

_SERVICE = "https://baltegis.baltimorecity.gov/mapping/rest/services/Housing/Property_Info_v3_Ext/MapServer"
PERMITS_TABLE = f"{_SERVICE}/1"
SALES_TABLE = f"{_SERVICE}/2"

SALE_FIELDS = [
    "blocklot", "salenum", "date_of_deed", "ADJUSTED_PRICE", "HOW_CONVEYED", "liber", "folio",
    "NEW_OWNER1", "NEW_OWNER2", "NEW_OWNER3", "PREV_OWNER1", "PREV_OWNER2", "PREV_OWNER3",
]
SALE_COLUMNS = [
    "source_parcel_id", "sale_number", "deed_date", "price", "conveyance_type", "is_arms_length",
    "grantee", "grantor", "deed_liber", "deed_folio",
]
PERMIT_FIELDS = [
    "blocklot", "csm_caseno", "case_type", "NewPermitType", "csm_description", "csm_cost",
    "csm_issued_date", "csm_expr_date", "com_existing_use", "csm_use", "ACAUrl",
]
PERMIT_COLUMNS = [
    "source_parcel_id", "case_number", "case_type", "permit_type", "description", "declared_cost",
    "issued_date", "expiration_date", "existing_use", "proposed_use", "reference_url",
]


def parcel_key(blocklot) -> str | None:
    text = _text(blocklot)
    return "".join(text.split()).upper() if text else None


def _names(props: dict, prefix: str) -> str | None:
    names = [n for n in (_text(props.get(f"{prefix}{i}")) for i in (1, 2, 3)) if n]
    return "; ".join(names) or None


def sale_row(props: dict) -> dict | None:
    key = parcel_key(props.get("blocklot"))
    if key is None:
        return None
    conveyance = _text(props.get("HOW_CONVEYED"))
    number = props.get("salenum")
    return {
        "source_parcel_id": key,
        "sale_number": int(number) if isinstance(number, int | float) else None,
        "deed_date": arcgis.epoch_date(props.get("date_of_deed")),
        # The source records transfers without consideration as a price of 0.
        "price": _positive(props.get("ADJUSTED_PRICE")),
        "conveyance_type": conveyance,
        "is_arms_length": conveyance.upper().startswith("ARMS LENGTH") if conveyance else None,
        "grantee": _names(props, "NEW_OWNER"),
        "grantor": _names(props, "PREV_OWNER"),
        "deed_liber": _text(props.get("liber")),
        "deed_folio": _text(props.get("folio")),
    }


def permit_row(props: dict) -> dict | None:
    key = parcel_key(props.get("blocklot"))
    if key is None:
        return None
    return {
        "source_parcel_id": key,
        "case_number": _text(props.get("csm_caseno")),
        "case_type": _text(props.get("case_type")),
        "permit_type": _text(props.get("NewPermitType")),
        "description": _text(props.get("csm_description")),
        "declared_cost": _positive(props.get("csm_cost")),
        "issued_date": arcgis.epoch_date(props.get("csm_issued_date")),
        "expiration_date": arcgis.epoch_date(props.get("csm_expr_date")),
        "existing_use": _text(props.get("com_existing_use")),
        "proposed_use": _text(props.get("csm_use")),
        "reference_url": _text(props.get("ACAUrl")),
    }


def _sale_record_id(props: dict) -> str | None:
    blocklot = _text(props.get("blocklot"))
    salenum = props.get("salenum")
    if blocklot is None or salenum is None:
        return None
    return f"{blocklot.strip()}#{salenum}"


def _ingest_table(
    conn: psycopg.Connection,
    *,
    dataset_key: str,
    table: str,
    layer_url: str,
    fields: list[str],
    key_field: str | None = None,
    columns: list[str],
    parse: Callable[[dict], dict | None],
    record_id: Callable[[dict], str | None],
    limit: int | None,
) -> dict:
    sql = f"""
        INSERT INTO {table} (jurisdiction_geoid, source_record_id, {", ".join(columns)}, ingestion_run_id)
        VALUES (%(jurisdiction)s, %(source_record_id)s, {", ".join(f"%({c})s" for c in columns)}, %(run_id)s)
        ON CONFLICT (jurisdiction_geoid, source_record_id) DO UPDATE SET
            {", ".join(f"{c} = EXCLUDED.{c}" for c in columns)},
            ingestion_run_id = EXCLUDED.ingestion_run_id
    """  # noqa: S608 - table and column names are fixed in this module
    with ingestion_run(
        conn,
        dataset_key=dataset_key,
        coverage_key=f"county:{COUNTY_GEOID}",
        geographic_coverage="Baltimore City" + (f" (sample of {limit})" if limit else ""),
        vintage="unknown",
        source_url=layer_url,
        parameters={"limit": limit},
    ) as run:
        read = skipped = 0
        batch: list[dict] = []

        def flush() -> None:
            with conn.cursor() as cur:
                cur.executemany(sql, batch)
            batch.clear()

        for props in arcgis.iter_rows(layer_url, fields, key_field=key_field):
            read += 1
            row = parse(props)
            source_record_id = record_id(props)
            if row is None or source_record_id is None:
                skipped += 1
                continue
            batch.append({**row, "jurisdiction": COUNTY_GEOID, "source_record_id": source_record_id,
                          "run_id": run.ingestion_run_id})
            if len(batch) >= 2000:
                flush()
            if limit and read >= limit:
                break
        flush()
        if not limit:
            conn.execute(
                f"DELETE FROM {table} WHERE ingestion_run_id <> %s AND jurisdiction_geoid = %s",  # noqa: S608
                (run.ingestion_run_id, COUNTY_GEOID),
            )
        stats = conn.execute(
            f"""
            SELECT count(*) AS rows,
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM property.parcel p
                       WHERE p.jurisdiction_geoid = t.jurisdiction_geoid
                         AND p.source_parcel_id = t.source_parcel_id)) AS matched
            FROM {table} t WHERE ingestion_run_id = %s
            """,  # noqa: S608
            (run.ingestion_run_id,),
        ).fetchone()
        run.row_count = stats["rows"]
        run.notes = {
            "source_record_count": arcgis.feature_count(layer_url),
            "records_read": read,
            "records_skipped": skipped,
            "rows_matched_to_loaded_parcel": stats["matched"],
        }
    return {"rows": run.row_count, **run.notes}


def ingest_sales(conn: psycopg.Connection, *, limit: int | None = None) -> dict:
    """Load CoDeMap Sales History. `limit` loads a sample for development."""
    return _ingest_table(
        conn, dataset_key="baltimore_sales_history", table="property.parcel_sale",
        layer_url=SALES_TABLE, fields=SALE_FIELDS, key_field=None, columns=SALE_COLUMNS, parse=sale_row,
        record_id=_sale_record_id, limit=limit,
    )


def ingest_permits(conn: psycopg.Connection, *, limit: int | None = None) -> dict:
    """Load CoDeMap Permits. `limit` loads a sample for development."""
    return _ingest_table(
        conn, dataset_key="baltimore_permits", table="property.permit",
        layer_url=PERMITS_TABLE, fields=PERMIT_FIELDS, columns=PERMIT_COLUMNS, parse=permit_row,
        key_field="csm_caseno", record_id=lambda props: _text(props.get("csm_caseno")), limit=limit,
    )
