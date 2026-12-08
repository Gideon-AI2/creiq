"""Integration test against PostGIS. Uses its own database so it never touches loaded data."""

import json
import os

import psycopg
import pytest
from psycopg.rows import dict_row

from creiq.analytics import trade_area
from creiq.ingest.acs import VARIABLES, register_variables
from creiq.ingest.geography import GeographyRow, upsert_geographies
from creiq.ingest.provenance import ingestion_run
from creiq.ingest.registry import sync_registry

URL = os.environ.get("CREIQ_TEST_DATABASE_URL")
pytestmark = [pytest.mark.db, pytest.mark.skipif(not URL, reason="CREIQ_TEST_DATABASE_URL not set")]


def _square(west: float) -> str:
    """A 0.01-degree square block group starting at `west`, as GeoJSON."""
    e = west + 0.01
    ring = [[west, 39.29], [e, 39.29], [e, 39.30], [west, 39.30], [west, 39.29]]
    return json.dumps({"type": "Polygon", "coordinates": [ring]})


@pytest.fixture(scope="module")
def conn():
    from alembic import command
    from alembic.config import Config

    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute("DROP SCHEMA IF EXISTS demo, business, property, geo, meta CASCADE")
        admin.execute("DROP TABLE IF EXISTS alembic_version")
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", URL)
    command.upgrade(config, "head")

    with psycopg.connect(URL, row_factory=dict_row) as connection:
        sync_registry(connection)
        with ingestion_run(
            connection, dataset_key="tiger_block_group", coverage_key="test", geographic_coverage="test",
            vintage="2024", source_url="test://",
        ) as run:
            upsert_geographies(
                connection, run,
                [GeographyRow("block_group", f"24510000100{i}", f"BG {i}", "24", "24510", _square(west))
                 for i, west in enumerate((-76.62, -76.61), start=1)],
                vintage="2024", geom_format="geojson_4326",
            )
        with ingestion_run(
            connection, dataset_key="acs5_demographics", coverage_key="test", geographic_coverage="test",
            vintage="2024", source_url="test://",
        ) as run:
            register_variables(connection, "acs5_demographics", VARIABLES)
            connection.execute(
                """
                INSERT INTO demo.observation (geography_id, variable_id, vintage, estimate, moe, ingestion_run_id)
                SELECT g.geography_id, v.variable_id, '2024', 1000, 100, %s
                FROM geo.geography g, demo.variable v WHERE v.variable_key = 'population_total'
                """,
                (run.ingestion_run_id,),
            )
        # The county covers only the western block group, and only establishments are loaded for it.
        with ingestion_run(
            connection, dataset_key="tiger_county", coverage_key="test", geographic_coverage="test",
            vintage="2024", source_url="test://",
        ) as run:
            upsert_geographies(
                connection, run, [GeographyRow("county", "24510", "Test county", "24", "24510", _square(-76.62))],
                vintage="2024", geom_format="geojson_4326",
            )
        with ingestion_run(
            connection, dataset_key="osm_establishments", coverage_key="county:24510",
            geographic_coverage="test", vintage="2024", source_url="test://",
        ):
            pass
        connection.commit()
        yield connection


def test_area_covering_one_and_a_half_block_groups(conn):
    area = trade_area.polygon_area(conn, {
        "type": "Polygon",
        "coordinates": [[[-76.62, 39.29], [-76.605, 39.29], [-76.605, 39.30], [-76.62, 39.30], [-76.62, 39.29]]],
    })
    summary = trade_area.summarize(conn, area)
    population = next(e for e in summary["estimates"] if e["variable_key"] == "population_total")
    assert population["value"] == pytest.approx(1500, rel=1e-3)
    assert population["moe"] == pytest.approx((100**2 + 50**2) ** 0.5, rel=1e-3)
    assert summary["confidence"]["block_groups"] == 2
    assert summary["confidence"]["block_groups_partial"] == 1
    assert summary["confidence"]["coverage_ratio"] == pytest.approx(1.0, abs=1e-6)
    assert summary["is_estimate"] is True
    # Establishments are loaded for two thirds of the area and none were found: a real zero.
    assert summary["establishments"]["coverage_ratio"] == pytest.approx(2 / 3, rel=1e-3)
    assert summary["establishments"]["total"] == 0
    # Parcels are not loaded anywhere: unknown, not zero.
    assert summary["parcels"] == {"coverage_ratio": 0.0, "summary": None}


def test_area_outside_loaded_data_has_low_confidence_and_no_estimates(conn):
    area = trade_area.radius_area(conn, -100.0, 40.0, 1000)
    summary = trade_area.summarize(conn, area)
    assert summary["estimates"] == []
    assert summary["confidence"]["level"] == "low"
    assert summary["establishments"] == {"coverage_ratio": 0.0, "total": None, "groups": []}
    assert summary["parcels"]["summary"] is None


def test_radius_limits(conn):
    with pytest.raises(trade_area.AreaError):
        trade_area.radius_area(conn, -76.6, 39.3, 10_000_000)


def test_sample_load_has_unknown_coverage(conn):
    with ingestion_run(
        conn, dataset_key="baltimore_parcels", coverage_key="county:24510", geographic_coverage="test",
        vintage="2024", source_url="test://", parameters={"limit": 10},
    ):
        pass
    area = trade_area.radius_area(conn, -76.615, 39.295, 200)
    summary = trade_area.summarize(conn, area)
    assert summary["parcels"]["coverage_ratio"] is None
    assert summary["parcels"]["summary"]["parcels"] == 0
