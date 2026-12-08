"""Baltimore City Community Association Directory."""

import csv
import hashlib
import io
import re
from datetime import date, datetime
from html.parser import HTMLParser

import httpx
import psycopg

from creiq.ingest.geography import delete_stale
from creiq.ingest.provenance import ingestion_run

CAD_URL = "https://cityservices.baltimorecity.gov/CAD/SearchAssociations.aspx"
COUNTY_GEOID = "24510"
EXPORT_BUTTON = "ctl00$ctl00$rootMasterContent$LocalContentPlaceHolder$btnExport"

_FIELD_ALIASES = {
    "name": ("organizationname", "associationname", "communityassociation", "communityassociationname", "name"),
    "address": ("organizationaddress", "mailingaddress", "address"),
    "city": ("city",),
    "state": ("state",),
    "zip": ("zip", "zipcode", "postalcode"),
    "website": ("website", "webaddress", "url"),
    "council_districts": ("councildistricts", "citycouncildistricts", "councildistrict"),
    "community_category": ("communitycategory", "category"),
    "community_subcategory": ("communitysubcategory", "subcategory"),
    "boundary_description": ("organizationboundary", "boundarydescription", "boundary"),
    "source_last_update": ("sourcelastupdate", "lastupdated", "lastupdate", "dateupdated", "updated"),
}
_BARE_WEBSITE = re.compile(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/\S*)?$")


class _HiddenInputs(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() != "input":
            return
        attributes = {key.casefold(): value for key, value in attrs}
        name = attributes.get("name")
        if (attributes.get("type") or "").casefold() == "hidden" and name:
            self.values[name] = attributes.get("value") or ""


def download_export() -> bytes:
    with httpx.Client(
        timeout=120,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0"},
    ) as client:
        page = client.get(CAD_URL)
        page.raise_for_status()
        form = _HiddenInputs()
        form.feed(page.text)
        if not form.values:
            raise RuntimeError("CAD page did not contain hidden form inputs")
        form.values[EXPORT_BUTTON] = "Export"
        response = client.post(CAD_URL, data=form.values)
        response.raise_for_status()
        return response.content


def _clean(value) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _website(value: str | None) -> str | None:
    if value is None or value.casefold().startswith(("http://", "https://")):
        return value
    if _BARE_WEBSITE.fullmatch(value):
        return f"https://{value}"
    return value


def _normalize_header(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _column(row: dict, field: str) -> str | None:
    aliases = _FIELD_ALIASES[field]
    for header, value in row.items():
        if _normalize_header(header) in aliases:
            return _clean(value)
    return None


def _districts(value: str | None) -> list[str]:
    result = []
    for item in (value or "").split(";"):
        match = re.search(r"\d+", item)
        if match:
            district = str(int(match.group()))
            if district not in result:
                result.append(district)
    return result


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    for fmt in (
        "%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m/%d/%Y %I:%M:%S %p",
    ):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _record_id(name: str, address: str | None, zip_code: str | None) -> str:
    key = f"{name.strip().upper()}|{(address or '').strip().upper()}|{(zip_code or '').strip()}"
    return hashlib.md5(key.encode("utf-8"), usedforsecurity=False).hexdigest()  # noqa: S324


def _parse_rows(content: bytes | str) -> tuple[list[dict], int, int]:
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(text))
    if not any(_normalize_header(header) in _FIELD_ALIASES["name"] for header in reader.fieldnames or []):
        raise RuntimeError("CAD export is missing a Name column")
    records: list[dict] = []
    records_read = 0
    records_skipped = 0
    for raw in reader:
        if not any(_clean(value) for value in raw.values()):
            continue
        records_read += 1
        name = _column(raw, "name")
        if name is None:
            records_skipped += 1
            continue
        address = _column(raw, "address")
        zip_code = _column(raw, "zip")
        records.append({
            "source_record_id": _record_id(name, address, zip_code),
            "name": name,
            "address": address,
            "city": _column(raw, "city"),
            "state": _column(raw, "state"),
            "zip": zip_code,
            "website": _website(_column(raw, "website")),
            "council_districts": _districts(_column(raw, "council_districts")),
            "community_category": _column(raw, "community_category"),
            "community_subcategory": _column(raw, "community_subcategory"),
            "boundary_description": _column(raw, "boundary_description"),
            "source_last_update": _parse_date(_column(raw, "source_last_update")),
        })
    if not records:
        raise RuntimeError("CAD export contains no valid association records")
    return records, records_read, records_skipped


def parse_cad_csv(content: bytes | str) -> list[dict]:
    """Parse only the public organization fields; contact columns are never returned."""
    return _parse_rows(content)[0]


def merge_duplicate_records(records: list[dict]) -> tuple[list[dict], int]:
    merged_by_id: dict[str, dict] = {}
    duplicate_records_merged = 0
    for record in records:
        record_id = record["source_record_id"]
        existing = merged_by_id.get(record_id)
        if existing is None:
            merged_by_id[record_id] = dict(record)
            continue
        duplicate_records_merged += 1
        for field, value in record.items():
            existing_value = existing.get(field)
            if _has_value(value) and not _has_value(existing_value):
                existing[field] = value
    return list(merged_by_id.values()), duplicate_records_merged


def _has_value(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return True


_UPSERT_SQL = """
INSERT INTO civic.community_association
    (source_record_id, name, address, city, state, zip, website, council_districts,
     community_category, community_subcategory, boundary_description, source_last_update, ingestion_run_id)
VALUES
    (%(source_record_id)s, %(name)s, %(address)s, %(city)s, %(state)s, %(zip)s, %(website)s,
     %(council_districts)s, %(community_category)s, %(community_subcategory)s,
     %(boundary_description)s, %(source_last_update)s, %(run_id)s)
ON CONFLICT (source_record_id) DO UPDATE SET
    name = EXCLUDED.name, address = EXCLUDED.address, city = EXCLUDED.city, state = EXCLUDED.state,
    zip = EXCLUDED.zip, website = EXCLUDED.website, council_districts = EXCLUDED.council_districts,
    community_category = EXCLUDED.community_category, community_subcategory = EXCLUDED.community_subcategory,
    boundary_description = EXCLUDED.boundary_description, source_last_update = EXCLUDED.source_last_update,
    ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def ingest_associations(conn: psycopg.Connection) -> dict:
    records, records_read, records_skipped = _parse_rows(download_export())
    records, duplicate_records_merged = merge_duplicate_records(records)
    updates = [row["source_last_update"] for row in records if row["source_last_update"] is not None]
    vintage = max(updates).isoformat() if updates else "unknown"
    with ingestion_run(
        conn,
        dataset_key="baltimore_community_associations",
        coverage_key=f"county:{COUNTY_GEOID}",
        geographic_coverage="Baltimore City",
        vintage=vintage,
        source_url=CAD_URL,
    ) as run:
        if records:
            with conn.cursor() as cur:
                cur.executemany(
                    _UPSERT_SQL,
                    [{**record, "run_id": run.ingestion_run_id} for record in records],
                )
        delete_stale(conn, run, "civic.community_association", "true", ())
        run.row_count = conn.execute(
            "SELECT count(*) FROM civic.community_association WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["count"]
        run.notes = {
            "source_record_count": records_read,
            "records_read": records_read,
            "records_skipped": records_skipped,
            "duplicate_records_merged": duplicate_records_merged,
        }
    return {"rows": run.row_count, **run.notes}
