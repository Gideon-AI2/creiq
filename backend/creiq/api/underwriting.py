from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from creiq.analytics import trade_area
from creiq.api.routes import parcel as parcel_detail
from creiq.db import get_conn
from creiq.underwriting.engine import run
from creiq.underwriting.inputs import DealInputs

router = APIRouter(prefix="/api/v1/underwriting")
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
_SAFE_OWNER_TYPES = {"llc", "corporation", "government", "institution"}
_SAMPLE_DEAL_PATH = Path(__file__).resolve().parents[3] / "data" / "underwriting" / "sample_deal.json"


class DealWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=300)
    parcel_id: int | None = Field(default=None, gt=0)
    inputs: DealInputs


def _deal_values(payload: DealWrite) -> tuple[str, int | None, Jsonb]:
    return payload.name, payload.parcel_id, Jsonb(payload.inputs.model_dump(mode="json"))


def _validate_parcel(conn: psycopg.Connection, parcel_id: int | None) -> None:
    if parcel_id is not None and conn.execute(
        "SELECT 1 FROM property.parcel WHERE parcel_id = %s",
        (parcel_id,),
    ).fetchone() is None:
        raise HTTPException(422, f"parcel {parcel_id} not found")


@router.get("/template")
def template() -> dict:
    try:
        inputs = DealInputs.model_validate_json(_SAMPLE_DEAL_PATH.read_text(encoding="utf-8"))
    except OSError as exc:
        raise HTTPException(500, "underwriting template is unavailable") from exc
    return inputs.model_dump(mode="json")


@router.post("/run")
def run_deal(inputs: DealInputs) -> dict:
    return run(inputs)


@router.get("/deals")
def list_deals(conn: Conn) -> list[dict]:
    return conn.execute(
        """
        SELECT d.deal_id, d.name, d.parcel_id, COALESCE(p.address, d.inputs->>'address') AS address,
               d.updated_at
        FROM underwriting.deal d
        LEFT JOIN property.parcel p USING (parcel_id)
        ORDER BY d.updated_at DESC, d.deal_id DESC
        """
    ).fetchall()


@router.post("/deals")
def create_deal(conn: Conn, payload: DealWrite) -> dict:
    name, parcel_id, inputs = _deal_values(payload)
    _validate_parcel(conn, parcel_id)
    row = conn.execute(
        """
        INSERT INTO underwriting.deal (name, parcel_id, inputs)
        VALUES (%s, %s, %s)
        RETURNING deal_id
        """,
        (name, parcel_id, inputs),
    ).fetchone()
    return {"deal_id": row["deal_id"]}


@router.get("/deals/{deal_id}")
def get_deal(conn: Conn, deal_id: int) -> dict:
    row = conn.execute(
        """
        SELECT deal_id, name, parcel_id, inputs, updated_at
        FROM underwriting.deal WHERE deal_id = %s
        """,
        (deal_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "underwriting deal not found")
    return row


@router.put("/deals/{deal_id}")
def update_deal(conn: Conn, deal_id: int, payload: DealWrite) -> dict:
    name, parcel_id, inputs = _deal_values(payload)
    _validate_parcel(conn, parcel_id)
    row = conn.execute(
        """
        UPDATE underwriting.deal
        SET name = %s, parcel_id = %s, inputs = %s, updated_at = now()
        WHERE deal_id = %s
        RETURNING deal_id
        """,
        (name, parcel_id, inputs, deal_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "underwriting deal not found")
    return {"deal_id": row["deal_id"]}


@router.delete("/deals/{deal_id}")
def delete_deal(conn: Conn, deal_id: int) -> dict:
    row = conn.execute(
        "DELETE FROM underwriting.deal WHERE deal_id = %s RETURNING deal_id",
        (deal_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "underwriting deal not found")
    return {"deal_id": row["deal_id"], "deleted": True}


def _estimate(summary: dict, variable_key: str) -> float | None:
    return next(
        (row["value"] for row in summary["estimates"] if row["variable_key"] == variable_key),
        None,
    )


def _nearby_activity(summary: dict) -> dict:
    market = summary["market_activity"]
    sales = market["sales"]
    sale_summary = sales["summary"]
    permits = market["permits"]
    permit_summary = permits["summary"]
    return {
        "radius_m": 805,
        "window_months": market["window_months"],
        "since": market["since"],
        "sales": {
            "coverage_ratio": sales["coverage_ratio"],
            "arms_length_count": sale_summary["arms_length_sales"] if sale_summary else None,
            "median_price": sale_summary["median_price"] if sale_summary else None,
        },
        "permits": {
            "coverage_ratio": permits["coverage_ratio"],
            "count": permit_summary["permits"] if permit_summary else None,
            "declared_cost": permit_summary["declared_cost_total"] if permit_summary else None,
        },
    }


@router.get("/site/{parcel_id}")
def site(conn: Conn, parcel_id: int) -> dict:
    detail = parcel_detail(conn, parcel_id)
    owner_type = detail["owner_type"]
    owner_entity_name = detail["owner_name"] if owner_type in _SAFE_OWNER_TYPES else None
    tract = conn.execute(
        """
        SELECT g.geoid, g.name
        FROM geo.geography g JOIN property.parcel p ON p.parcel_id = %s
        WHERE g.geography_type = 'tract' AND ST_Covers(g.geom, p.centroid)
        ORDER BY g.geoid
        LIMIT 1
        """,
        (parcel_id,),
    ).fetchone()

    trade_area_summary = None
    nearby = None
    sources = []
    if detail["lon"] is not None and detail["lat"] is not None:
        nearby_geometry = trade_area.radius_area(conn, detail["lon"], detail["lat"], 805)
        nearby_summary = trade_area.summarize(conn, nearby_geometry)
        nearby = _nearby_activity(nearby_summary)

        trade_area_geometry = trade_area.radius_area(conn, detail["lon"], detail["lat"], 1609.344)
        trade_area_summary = trade_area.summarize(conn, trade_area_geometry)
        sources = trade_area_summary["sources"]

    assessed_land = detail["assessed_land_value"]
    assessed_improvement = detail["assessed_improvement_value"]
    assessed_total = (
        sum(value if value is not None else 0 for value in (assessed_land, assessed_improvement))
        if assessed_land is not None or assessed_improvement is not None
        else None
    )
    parcel = {
        "parcel_id": detail["id"],
        "source_parcel_id": detail["source_parcel_id"],
        "address": detail["address"],
        "use_group": detail["use_group"],
        "zoning_code": detail["zoning_code"],
        "lot_area_sqm": detail["lot_area_sqm"],
        "year_built": detail["year_built"],
        "assessed_land_value": assessed_land,
        "assessed_improvement_value": assessed_improvement,
        "assessed_total_value": assessed_total,
        "last_sale_date": detail["last_sale_date"],
        "last_sale_price": detail["last_sale_price"],
        "history_loaded": detail["history_loaded"],
        "history_partial": detail["history_partial"],
        "owner_type": owner_type,
        "owner_entity_name": owner_entity_name,
        "neighborhood": detail["neighborhood_name"],
        "longitude": detail["lon"],
        "latitude": detail["lat"],
        "zoning_districts": detail["zoning"],
        "census_tract": tract,
        "recent_sales": detail["sales"],
        "recent_permits": detail["permits"],
        "designated_areas": detail["designations"],
    }
    metrics = (
        {
            "population": _estimate(trade_area_summary, "population_total"),
            "households": _estimate(trade_area_summary, "households_total"),
            "median_household_income": trade_area_summary["derived"][
                "median_household_income_interpolated"
            ],
            "jobs": _estimate(trade_area_summary, "jobs_total"),
        }
        if trade_area_summary is not None
        else None
    )
    return {
        "parcel": parcel,
        "nearby_activity": nearby,
        "trade_area_1mi": {"metrics": metrics, "summary": trade_area_summary},
        "sources": sources,
    }
