"""BLS Quarterly Census of Employment and Wages and Local Area Unemployment Statistics."""

import csv
import io
from datetime import date

import httpx
import psycopg

from creiq.ingest import http
from creiq.ingest.geography import delete_stale
from creiq.ingest.provenance import ingestion_run

QCEW_URL = "https://data.bls.gov/cew/data/api/{year}/{qtr}/area/{area_fips}.csv"
QCEW_TITLES_URL = "https://data.bls.gov/cew/doc/titles/industry/industry_titles.csv"
LAUS_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
LAUS_MEASURES = {
    "3": "unemployment_rate",
    "4": "unemployment",
    "5": "employment",
    "6": "labor_force",
}


def _cell(row: dict, *names: str) -> str | None:
    normalized = {str(key).strip().casefold(): value for key, value in row.items() if key is not None}
    for name in names:
        value = normalized.get(name.casefold())
        if value is not None:
            cleaned = str(value).strip()
            if cleaned and cleaned != "-":
                return cleaned
    return None


def _integer(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _number(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse_qcew_csv(
    content: bytes | str,
    area_fips: str,
    year: int | None = None,
    qtr: int | None = None,
) -> list[dict]:
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content.lstrip("\ufeff")
    records = []
    for row in csv.DictReader(io.StringIO(text)):
        row_year = _integer(_cell(row, "year")) or year
        row_qtr = _integer(_cell(row, "qtr")) or qtr
        row_fips = _cell(row, "area_fips")
        own_code = _cell(row, "own_code")
        industry_code = _cell(row, "industry_code")
        agglvl_code = _cell(row, "agglvl_code")
        size_code = _cell(row, "size_code")
        lq_disclosure_code = _cell(row, "lq_disclosure_code")
        oty_disclosure_code = _cell(row, "oty_disclosure_code")
        if row_year is None or row_qtr is None or not all((own_code, industry_code, agglvl_code, size_code)):
            continue
        if row_fips and row_fips.zfill(5) != area_fips.zfill(5):
            continue
        records.append({
            "area_fips": (row_fips or area_fips).zfill(5),
            "year": row_year,
            "qtr": row_qtr,
            "own_code": own_code,
            "industry_code": industry_code,
            "agglvl_code": agglvl_code,
            "size_code": size_code,
            "disclosure_code": _cell(row, "disclosure_code"),
            "establishments": _integer(_cell(row, "qtrly_estabs", "annual_avg_estabs")),
            "month1_emplvl": _integer(_cell(row, "month1_emplvl")),
            "month2_emplvl": _integer(_cell(row, "month2_emplvl")),
            "month3_emplvl": _integer(_cell(row, "month3_emplvl")),
            "total_qtrly_wages": _integer(_cell(row, "total_qtrly_wages")),
            "avg_wkly_wage": _integer(_cell(row, "avg_wkly_wage")),
            "lq_month3_emplvl": (
                None if lq_disclosure_code == "N" else _number(_cell(row, "lq_month3_emplvl"))
            ),
            "oty_month3_emplvl_pct_chg": (
                None
                if oty_disclosure_code == "N"
                else _number(_cell(row, "oty_month3_emplvl_pct_chg"))
            ),
        })
    return records


def parse_industry_titles(content: bytes | str) -> list[dict]:
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content.lstrip("\ufeff")
    titles = []
    for row in csv.DictReader(io.StringIO(text)):
        code = _cell(row, "industry_code")
        title = _cell(row, "industry_title", "title")
        if code and title:
            titles.append({"industry_code": code, "title": title})
    return titles


def parse_laus_response(payload: dict) -> list[dict]:
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS LAUS request failed: {payload.get('message') or payload.get('status')}")
    records = []
    series_list = (payload.get("Results") or {}).get("series") or []
    for series in series_list:
        series_id = str(series.get("seriesID") or "")
        area_fips = series_id[5:10]
        measure = LAUS_MEASURES.get(series_id[-1:])
        if len(area_fips) != 5 or measure is None:
            continue
        for observation in series.get("data") or []:
            period = str(observation.get("period") or "")
            if not period.startswith("M") or not period[1:].isdigit():
                continue
            month = int(period[1:])
            if not 1 <= month <= 12:
                continue
            footnotes = observation.get("footnotes") or []
            records.append({
                "area_fips": area_fips,
                "year": int(observation["year"]),
                "month": month,
                "measure": measure,
                "value": _number(str(observation.get("value", "")).strip() or None),
                "preliminary": any(item.get("code") == "P" for item in footnotes if isinstance(item, dict)),
            })
    return records


def _quarter_sequence(today: date):
    year = today.year
    qtr = (today.month - 1) // 3 + 1
    while year >= 2000:
        yield year, qtr
        qtr -= 1
        if qtr == 0:
            year -= 1
            qtr = 4


def _available_qcew(area_fips: str, today: date, refresh: bool) -> list[tuple[int, int, list[dict]]]:
    quarters = []
    for year, qtr in _quarter_sequence(today):
        url = QCEW_URL.format(year=year, qtr=qtr, area_fips=area_fips)
        try:
            path = http.download(url, refresh=refresh)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                continue
            raise
        records = parse_qcew_csv(path.read_bytes(), area_fips, year, qtr)
        quarters.append((year, qtr, records))
        if len(quarters) == 8:
            break
    if not quarters:
        raise RuntimeError(f"No QCEW quarters are available for area {area_fips}")
    return quarters


_QCEW_UPSERT = """
INSERT INTO econ.qcew
    (area_fips, year, qtr, own_code, industry_code, agglvl_code, size_code, disclosure_code,
     establishments, month1_emplvl, month2_emplvl, month3_emplvl, total_qtrly_wages, avg_wkly_wage,
     lq_month3_emplvl, oty_month3_emplvl_pct_chg, ingestion_run_id)
VALUES
    (%(area_fips)s, %(year)s, %(qtr)s, %(own_code)s, %(industry_code)s, %(agglvl_code)s, %(size_code)s,
     %(disclosure_code)s, %(establishments)s, %(month1_emplvl)s, %(month2_emplvl)s, %(month3_emplvl)s,
     %(total_qtrly_wages)s, %(avg_wkly_wage)s, %(lq_month3_emplvl)s, %(oty_month3_emplvl_pct_chg)s,
     %(run_id)s)
ON CONFLICT (area_fips, year, qtr, own_code, industry_code, size_code) DO UPDATE SET
    agglvl_code = EXCLUDED.agglvl_code, disclosure_code = EXCLUDED.disclosure_code,
    establishments = EXCLUDED.establishments, month1_emplvl = EXCLUDED.month1_emplvl,
    month2_emplvl = EXCLUDED.month2_emplvl, month3_emplvl = EXCLUDED.month3_emplvl,
    total_qtrly_wages = EXCLUDED.total_qtrly_wages, avg_wkly_wage = EXCLUDED.avg_wkly_wage,
    lq_month3_emplvl = EXCLUDED.lq_month3_emplvl,
    oty_month3_emplvl_pct_chg = EXCLUDED.oty_month3_emplvl_pct_chg,
    ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def ingest_qcew(conn: psycopg.Connection, area_fips: str, *, refresh: bool = False) -> dict:
    if len(area_fips) != 5 or not area_fips.isdigit():
        raise ValueError("county must be a 5-digit FIPS code")
    quarters = _available_qcew(area_fips, date.today(), refresh)
    latest_year, latest_qtr, _ = quarters[0]
    with ingestion_run(
        conn,
        dataset_key="bls_qcew",
        coverage_key=f"county:{area_fips}",
        geographic_coverage=f"County {area_fips}",
        vintage=f"{latest_year}Q{latest_qtr}",
        source_url=QCEW_URL.format(year=latest_year, qtr=latest_qtr, area_fips=area_fips),
    ) as run:
        records = [record for _, _, rows in quarters for record in rows]
        if records:
            with conn.cursor() as cur:
                cur.executemany(
                    _QCEW_UPSERT,
                    [{**record, "run_id": run.ingestion_run_id} for record in records],
                )
        delete_stale(conn, run, "econ.qcew", "area_fips = %s", (area_fips,))
        run.row_count = conn.execute(
            "SELECT count(*) FROM econ.qcew WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["count"]
        run.notes = {
            "quarters_loaded": [f"{year}Q{qtr}" for year, qtr, _ in quarters],
            "source_record_count": len(records),
            "records_read": len(records),
        }
    return {"rows": run.row_count, **run.notes}


_TITLE_UPSERT = """
INSERT INTO econ.qcew_industry_title (industry_code, title, ingestion_run_id)
VALUES (%(industry_code)s, %(title)s, %(run_id)s)
ON CONFLICT (industry_code) DO UPDATE SET
    title = EXCLUDED.title, ingestion_run_id = EXCLUDED.ingestion_run_id
"""


def ingest_industry_titles(conn: psycopg.Connection, *, refresh: bool = False) -> dict:
    path = http.download(QCEW_TITLES_URL, refresh=refresh)
    records = parse_industry_titles(path.read_bytes())
    with ingestion_run(
        conn,
        dataset_key="bls_qcew_industry_titles",
        coverage_key="national",
        geographic_coverage="United States",
        vintage=str(date.today().year),
        source_url=QCEW_TITLES_URL,
    ) as run:
        if records:
            with conn.cursor() as cur:
                cur.executemany(
                    _TITLE_UPSERT,
                    [{**record, "run_id": run.ingestion_run_id} for record in records],
                )
        delete_stale(conn, run, "econ.qcew_industry_title", "true", ())
        run.row_count = conn.execute(
            "SELECT count(*) FROM econ.qcew_industry_title WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["count"]
        run.notes = {"source_record_count": len(records), "records_read": len(records)}
    return {"rows": run.row_count, **run.notes}


def _laus_series(area_fips: str) -> list[str]:
    return [f"LAUCN{area_fips}{'0' * 9}{measure}" for measure in LAUS_MEASURES]


def ingest_laus(conn: psycopg.Connection, area_fips: str) -> dict:
    if len(area_fips) != 5 or not area_fips.isdigit():
        raise ValueError("county must be a 5-digit FIPS code")
    today = date.today()
    payload = http.post_json(
        LAUS_URL,
        {
            "seriesid": _laus_series(area_fips),
            "startyear": str(today.year - 2),
            "endyear": str(today.year),
        },
    )
    records = parse_laus_response(payload)
    if records:
        latest_month = max(row["year"] * 12 + row["month"] for row in records)
        records = [row for row in records if row["year"] * 12 + row["month"] >= latest_month - 23]
    with ingestion_run(
        conn,
        dataset_key="bls_laus",
        coverage_key=f"county:{area_fips}",
        geographic_coverage=f"County {area_fips}",
        vintage=str(max((row["year"] for row in records), default=today.year)),
        source_url=LAUS_URL,
        parameters={"series_ids": _laus_series(area_fips)},
    ) as run:
        if records:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO econ.laus
                        (area_fips, year, month, measure, value, preliminary, ingestion_run_id)
                    VALUES
                        (%(area_fips)s, %(year)s, %(month)s, %(measure)s, %(value)s, %(preliminary)s, %(run_id)s)
                    ON CONFLICT (area_fips, year, month, measure) DO UPDATE SET
                        value = EXCLUDED.value, preliminary = EXCLUDED.preliminary,
                        ingestion_run_id = EXCLUDED.ingestion_run_id
                    """,
                    [{**record, "run_id": run.ingestion_run_id} for record in records],
                )
        delete_stale(conn, run, "econ.laus", "area_fips = %s", (area_fips,))
        run.row_count = conn.execute(
            "SELECT count(*) FROM econ.laus WHERE ingestion_run_id = %s",
            (run.ingestion_run_id,),
        ).fetchone()["count"]
        run.notes = {"source_record_count": len(records), "records_read": len(records)}
    return {"rows": run.row_count, **run.notes}


def ingest_economy(conn: psycopg.Connection, area_fips: str, *, refresh: bool = False) -> dict:
    return {
        "qcew": ingest_qcew(conn, area_fips, refresh=refresh),
        "industry_titles": ingest_industry_titles(conn, refresh=refresh),
        "laus": ingest_laus(conn, area_fips),
    }
