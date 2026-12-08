"""Integration test against PostGIS. Uses its own database so it never touches loaded data."""

import json
import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from creiq.analytics import trade_area
from creiq.api.routes import economy as county_economy
from creiq.api.routes import parcel as parcel_detail
from creiq.api.routes import parcels as parcel_geojson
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
        admin.execute(
            "DROP SCHEMA IF EXISTS underwriting, civic, econ, demo, business, property, geo, meta CASCADE"
        )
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
    assert summary["parcels"] == {"coverage_ratio": 0.0, "summary": None, "by_owner_type": None}


def test_area_outside_loaded_data_has_low_confidence_and_no_estimates(conn):
    area = trade_area.radius_area(conn, -100.0, 40.0, 1000)
    summary = trade_area.summarize(conn, area)
    assert summary["estimates"] == []
    assert summary["confidence"]["level"] == "low"
    assert summary["establishments"] == {"coverage_ratio": 0.0, "total": None, "groups": []}
    assert summary["parcels"]["summary"] is None
    for dataset in ("sales", "permits"):
        assert summary["market_activity"][dataset] == {"coverage_ratio": 0.0, "summary": None}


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


def test_market_activity_and_parcel_detail_hide_party_names(conn):
    with ingestion_run(
        conn, dataset_key="baltimore_parcels", coverage_key="county:24510", geographic_coverage="test",
        vintage="2024", source_url="test://",
    ) as run:
        parcel_id = conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm, geom, centroid, ingestion_run_id
            )
            VALUES (
                '24510', 'test-pin', '1 Test Street', 100,
                ST_Multi(ST_MakeEnvelope(-76.616, 39.294, -76.614, 39.296, 4326)),
                ST_SetSRID(ST_MakePoint(-76.615, 39.295), 4326), %s
            )
            RETURNING parcel_id
            """,
            (run.ingestion_run_id,),
        ).fetchone()["parcel_id"]
        conn.execute(
            "UPDATE property.parcel SET neighborhood_name = 'Harbor East' WHERE parcel_id = %s",
            (parcel_id,),
        )
        parcel_id_2 = conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm, geom, centroid, ingestion_run_id
            )
            VALUES (
                '24510', 'test-pin-2', '2 Test Street', 100,
                ST_Multi(ST_MakeEnvelope(-76.6135, 39.294, -76.6125, 39.296, 4326)),
                ST_SetSRID(ST_MakePoint(-76.613, 39.295), 4326), %s
            )
            RETURNING parcel_id
            """,
            (run.ingestion_run_id,),
        ).fetchone()["parcel_id"]
        conn.execute(
            "UPDATE property.parcel SET neighborhood_name = 'Highlandtown' WHERE parcel_id = %s",
            (parcel_id_2,),
        )
        no_history_parcel_id = conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm, geom, centroid, ingestion_run_id
            )
            VALUES (
                '24005', 'no-history-pin', '3 Test Street', 100,
                ST_Multi(ST_MakeEnvelope(-76.6125, 39.294, -76.6115, 39.296, 4326)),
                ST_SetSRID(ST_MakePoint(-76.612, 39.295), 4326), %s
            )
            RETURNING parcel_id
            """,
            (run.ingestion_run_id,),
        ).fetchone()["parcel_id"]
        sample_history_parcel_id = conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm, geom, centroid, ingestion_run_id
            )
            VALUES (
                '24003', 'sample-history-pin', '4 Test Street', 100,
                ST_Multi(ST_MakeEnvelope(-76.701, 39.199, -76.699, 39.201, 4326)),
                ST_SetSRID(ST_MakePoint(-76.7, 39.2), 4326), %s
            )
            RETURNING parcel_id
            """,
            (run.ingestion_run_id,),
        ).fetchone()["parcel_id"]

    with ingestion_run(
        conn, dataset_key="md_opportunity_zone_2", coverage_key="state:24", geographic_coverage="Maryland",
        vintage="2026", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO geo.designated_area (
                program, source_record_id, name, state_fips, county_geoid, attributes, geom, ingestion_run_id
            )
            VALUES (
                'md_opportunity_zone_2', 'test-zone', 'Test opportunity zone', '24', '24510', '{}'::jsonb,
                ST_Multi(ST_MakeEnvelope(-76.62, 39.29, -76.615, 39.30, 4326)), %s
            )
            """,
            (run.ingestion_run_id,),
        )
    with ingestion_run(
        conn, dataset_key="baltimore_community_associations", coverage_key="county:24510",
        geographic_coverage="Baltimore City", vintage="2026", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO civic.community_association (
                source_record_id, name, address, city, state, zip, website, council_districts,
                community_category, boundary_description, source_last_update, ingestion_run_id
            )
            VALUES (
                'test-association', 'Harbor East Association', '1 Harbor Street', 'Baltimore', 'MD',
                '21201', 'https://example.org', ARRAY['4', '14'], 'Residential', 'Harbor East',
                current_date, %s
            )
            """,
            (run.ingestion_run_id,),
        )
        conn.execute(
            """
            INSERT INTO civic.community_association (
                source_record_id, name, address, city, state, zip, website, council_districts,
                community_category, boundary_description, source_last_update, ingestion_run_id
            )
            VALUES (
                'test-highlandtown-association', 'Highlandtown Community Association', '2 East Ave',
                'Baltimore', 'MD', '21224', 'https://highlandtown.example.org', ARRAY['1'],
                'Residential', 'Eastern Avenue to Lombard Street', current_date, %s
            )
            """,
            (run.ingestion_run_id,),
        )

    with ingestion_run(
        conn, dataset_key="baltimore_sales_history", coverage_key="county:24510",
        geographic_coverage="test", vintage="unknown", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO property.parcel_sale (
                jurisdiction_geoid, source_record_id, source_parcel_id, sale_number, deed_date, price,
                conveyance_type, is_arms_length, grantee, grantor, deed_liber, deed_folio, ingestion_run_id
            )
            VALUES
                ('24510', 'sale-multi-1', 'test-pin', 1, current_date - 20, 125000,
                 'ARMS LENGTH MULTIPLE', true, 'Private buyer', 'Private seller', 'L1', 'F1', %s),
                ('24510', 'sale-multi-duplicate', 'test-pin', 2, current_date - 20, 125000,
                 'ARMS LENGTH MULTIPLE', true, null, null, 'L1', 'F1', %s),
                ('24510', 'sale-multi-2', 'test-pin-2', 1, current_date - 20, 125000,
                 'ARMS LENGTH MULTIPLE', true, null, null, 'L1', 'F1', %s),
                ('24510', 'sale-single', 'test-pin', 3, current_date - 10, 300000,
                 'ARMS LENGTH', true, null, null, 'L2', 'F2', %s),
                ('24510', 'sale-placeholder-1', 'test-pin', 6, current_date - 5, 100000,
                 'ARMS LENGTH', true, null, null, 'LTR99999', '9999', %s),
                ('24510', 'sale-placeholder-2', 'test-pin-2', 2, current_date - 5, 200000,
                 'ARMS LENGTH', true, null, null, 'LTR99999', '9999', %s),
                ('24510', 'sale-future', 'test-pin', 5, current_date + 365, 999999,
                 'ARMS LENGTH', true, null, null, 'L3', 'F3', %s),
                ('24510', 'sale-old', 'test-pin', 4, current_date - 1500, 400000,
                 'ARMS LENGTH', true, null, null, null, null, %s)
            """,
            (run.ingestion_run_id,) * 8,
        )

    with ingestion_run(
        conn, dataset_key="baltimore_permits", coverage_key="county:24510",
        geographic_coverage="test", vintage="unknown", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO property.permit (
                jurisdiction_geoid, source_record_id, source_parcel_id, case_number, case_type,
                declared_cost, issued_date, ingestion_run_id
            )
            VALUES
                ('24510', 'permit-1', 'test-pin', 'CASE-1', 'Building', 25000, current_date - 300, %s),
                ('24510', 'permit-2', 'test-pin', 'CASE-2', 'Electrical', 4000, current_date - 120, %s),
                ('24510', 'permit-bad', 'test-pin', 'CASE-BAD', 'Plumbing', 4439778693, current_date - 10, %s),
                ('24510', 'permit-future', 'test-pin', 'CASE-FUTURE', 'Building', 100000, current_date + 365, %s),
                ('24510', 'permit-old', 'test-pin', 'CASE-3', 'Building', 100000, current_date - 1500, %s)
            """,
            (run.ingestion_run_id,) * 5,
        )
    conn.commit()

    area = trade_area.polygon_area(conn, {
        "type": "Polygon",
        "coordinates": [[[-76.62, 39.29], [-76.61, 39.29], [-76.61, 39.30], [-76.62, 39.30], [-76.62, 39.29]]],
    })
    summary = trade_area.summarize(conn, area)
    sales = summary["market_activity"]["sales"]
    assert sales["coverage_ratio"] == pytest.approx(1.0, abs=1e-6)
    assert sales["summary"]["arms_length_sales"] == 4
    assert sales["summary"]["median_price"] == pytest.approx(225000)
    assert sales["summary"]["total_volume"] == pytest.approx(850000)
    assert sales["summary"]["all_transfers"] == 4
    assert sales["summary"]["parcel_transfers"] == 5
    assert len(summary["designations"]) == 1
    assert summary["designations"][0]["program"] == "md_opportunity_zone_2"
    assert summary["designations"][0]["program_label"] == "Opportunity Zone 2.0 (designated 2026)"
    assert summary["designations"][0]["share_of_area"] == pytest.approx(0.5, abs=0.001)

    permits = summary["market_activity"]["permits"]
    assert permits["coverage_ratio"] == pytest.approx(1.0, abs=1e-6)
    assert permits["summary"]["permits"] == 3
    assert permits["summary"]["declared_cost_total"] == pytest.approx(29000)
    assert permits["summary"]["implausible_cost_excluded"] == 1
    by_case_type = {item["case_type"]: item for item in permits["summary"]["by_case_type"]}
    assert set(by_case_type) == {"Building", "Electrical", "Plumbing"}
    assert by_case_type["Building"]["permits"] == 1
    assert by_case_type["Building"]["declared_cost"] == pytest.approx(25000)
    assert by_case_type["Electrical"]["declared_cost"] == pytest.approx(4000)
    assert by_case_type["Plumbing"]["permits"] == 1
    assert by_case_type["Plumbing"]["declared_cost"] is None

    detail = parcel_detail(conn, parcel_id)
    assert detail["history_loaded"] == {"sales": True, "permits": True}
    assert detail["history_partial"] == {"sales": False, "permits": False}
    assert detail["sales_count"] == 5
    assert detail["permits_count"] == 5
    assert detail["sales"] and detail["permits"]
    assert detail["designations"] == [{
        "program": "md_opportunity_zone_2",
        "name": "Test opportunity zone",
        "expires_on": None,
        "program_label": "Opportunity Zone 2.0 (designated 2026)",
    }]
    assert detail["community_associations"] == [{
        "name": "Harbor East Association",
        "community_category": "Residential",
        "website": "https://example.org",
    }]
    assert "grantee" not in detail
    assert "grantor" not in detail
    assert all("grantee" not in sale and "grantor" not in sale for sale in detail["sales"])
    multi_sales = [sale for sale in detail["sales"] if sale["deed_parcel_count"] == 2]
    assert [sale["sale_number"] for sale in multi_sales] == [2]
    multi_sale = multi_sales[0]
    assert multi_sale["deed_parcel_count"] == 2
    assert multi_sale["deed_total_price"] == pytest.approx(250000)
    placeholder_sale = next(sale for sale in detail["sales"] if sale["sale_number"] == 6)
    assert placeholder_sale["deed_parcel_count"] == 1
    assert placeholder_sale["deed_total_price"] == pytest.approx(100000)
    detail_2 = parcel_detail(conn, parcel_id_2)
    assert detail_2["community_associations"] == [{
        "name": "Highlandtown Community Association",
        "community_category": "Residential",
        "website": "https://highlandtown.example.org",
    }]
    placeholder_sale_2 = next(sale for sale in detail_2["sales"] if sale["sale_number"] == 2)
    assert placeholder_sale_2["deed_parcel_count"] == 1
    assert placeholder_sale_2["deed_total_price"] == pytest.approx(200000)
    unloaded_detail = parcel_detail(conn, no_history_parcel_id)
    assert unloaded_detail["owner_type"] == "unknown"
    assert unloaded_detail["history_loaded"] == {"sales": False, "permits": False}
    assert unloaded_detail["history_partial"] == {"sales": False, "permits": False}
    assert unloaded_detail["sales_count"] is None
    assert unloaded_detail["sales"] == []
    assert unloaded_detail["permits_count"] is None
    assert unloaded_detail["permits"] == []
    old_sale = next(sale for sale in detail["sales"] if sale["sale_number"] == 4)
    assert old_sale["deed_parcel_count"] == 1
    assert old_sale["deed_total_price"] == pytest.approx(400000)
    assert detail["sales"][-1]["sale_number"] == 5
    assert detail["permits"][-1]["case_number"] == "CASE-FUTURE"
    bad_permit = next(permit for permit in detail["permits"] if permit["case_number"] == "CASE-BAD")
    assert bad_permit["cost_implausible"] is True

    with ingestion_run(
        conn, dataset_key="baltimore_sales_history", coverage_key="county:24003",
        geographic_coverage="test", vintage="unknown", source_url="test://", parameters={"limit": 1},
    ) as run:
        conn.execute(
            """
            INSERT INTO property.parcel_sale (
                jurisdiction_geoid, source_record_id, source_parcel_id, sale_number, deed_date, price,
                conveyance_type, is_arms_length, ingestion_run_id
            )
            VALUES ('24003', 'sale-sample', 'sample-history-pin', 1, current_date - 5,
                    50000, 'ARMS LENGTH', true, %s)
            """,
            (run.ingestion_run_id,),
        )
    with ingestion_run(
        conn, dataset_key="baltimore_permits", coverage_key="county:24003",
        geographic_coverage="test", vintage="unknown", source_url="test://", parameters={"limit": 1},
    ) as run:
        conn.execute(
            """
            INSERT INTO property.permit (
                jurisdiction_geoid, source_record_id, source_parcel_id, case_number, case_type,
                declared_cost, issued_date, ingestion_run_id
            )
            VALUES ('24003', 'permit-sample', 'sample-history-pin', 'CASE-SAMPLE', 'Building',
                    10000, current_date - 2, %s)
            """,
            (run.ingestion_run_id,),
        )
    sample_detail = parcel_detail(conn, sample_history_parcel_id)
    assert sample_detail["history_loaded"] == {"sales": True, "permits": True}
    assert sample_detail["history_partial"] == {"sales": True, "permits": True}
    assert sample_detail["sales_count"] == 1
    assert sample_detail["sales"][0]["price"] == pytest.approx(50000)
    assert sample_detail["permits_count"] == 1
    assert sample_detail["permits"][0]["case_number"] == "CASE-SAMPLE"


def test_economy_api_returns_numeric_values(conn):
    with ingestion_run(
        conn, dataset_key="bls_qcew", coverage_key="county:24510", geographic_coverage="test",
        vintage="2026Q2", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO econ.qcew (
                area_fips, year, qtr, own_code, industry_code, agglvl_code, size_code,
                establishments, month3_emplvl, avg_wkly_wage, lq_month3_emplvl,
                oty_month3_emplvl_pct_chg, ingestion_run_id
            )
            VALUES
                ('24510', 2026, 2, '0', '10', '70', '0', 50, 100, 1200, 1.25, -1.5, %s),
                ('24510', 2026, 2, '5', '62', '74', '0', 10, 25, 1500, 1.25, -1.5, %s)
            """,
            (run.ingestion_run_id,) * 2,
        )
    with ingestion_run(
        conn, dataset_key="bls_laus", coverage_key="county:24510", geographic_coverage="test",
        vintage="2026", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO econ.laus (area_fips, year, month, measure, value, preliminary, ingestion_run_id)
            VALUES ('24510', 2026, 10, 'unemployment_rate', 4.9, true, %s)
            """,
            (run.ingestion_run_id,),
        )
    conn.commit()

    result = county_economy(conn, "24510")

    assert isinstance(result["qcew"]["oty_month3_emplvl_pct_chg"], float)
    assert isinstance(result["top_industries"][0]["lq_month3_emplvl"], float)
    unemployment_rate = next(row for row in result["laus"] if row["measure"] == "unemployment_rate")
    assert isinstance(unemployment_rate["value"], float)


def test_economy_api_hides_suppressed_qcew_values(conn):
    with ingestion_run(
        conn, dataset_key="bls_qcew", coverage_key="county:24510", geographic_coverage="test",
        vintage="2026Q3", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO econ.qcew (
                area_fips, year, qtr, own_code, industry_code, agglvl_code, size_code, disclosure_code,
                establishments, month3_emplvl, avg_wkly_wage, lq_month3_emplvl,
                oty_month3_emplvl_pct_chg, ingestion_run_id
            )
            VALUES
                ('24510', 2026, 3, '0', '10', '70', '0', 'N', 0, 0, 0, NULL, NULL, %s),
                ('24510', 2026, 3, '5', '62', '74', '0', 'N', 0, 0, 0, NULL, NULL, %s),
                ('24510', 2026, 3, '5', '54', '74', '0', NULL, 10, 50, 1200, 1.25, 2.0, %s)
            """,
            (run.ingestion_run_id,) * 3,
        )
    conn.commit()

    result = county_economy(conn, "24510")

    assert result["qcew"]["establishments"] is None
    assert result["qcew"]["month3_emplvl"] is None
    assert result["qcew"]["avg_wkly_wage"] is None
    assert result["qcew"]["oty_month3_emplvl_pct_chg"] is None
    assert [industry["industry_code"] for industry in result["top_industries"]] == ["54"]


def test_parcel_owner_privacy_and_trade_area_breakdown(conn):
    owners = [
        (
            "owner-llc-pin", "Harbor East Holdings LLC C/O John Smith", "Harbor East Holdings LLC",
            "llc", 100, 50, -76.616,
        ),
        ("owner-individual-pin", "Smith John", None, "individual", 200, None, -76.6155),
        ("owner-unknown-pin", "Unclassified Owner", None, "unknown", 300, 100, -76.615),
        ("owner-government-pin", "City of Baltimore", "City of Baltimore", "government", 400, 100, -76.6145),
        ("owner-null-type-pin", None, None, None, 0, None, -76.614),
    ]
    parcel_ids = {}
    with ingestion_run(
        conn, dataset_key="baltimore_parcels", coverage_key="county:24510",
        geographic_coverage="test", vintage="2026", source_url="test://",
    ) as run:
        for source_parcel_id, owner_name, owner_entity_name, owner_type, land_value, improvement_value, west in owners:
            parcel_ids[source_parcel_id] = conn.execute(
                """
                INSERT INTO property.parcel (
                    jurisdiction_geoid, source_parcel_id, address, lot_area_sqm,
                    assessed_land_value, assessed_improvement_value, geom, centroid,
                    owner_name, owner_entity_name, owner_type, owner_mailing_address, ingestion_run_id
                )
                VALUES (
                    '24510', %s, '1 Owner Test Street', 100, %s, %s,
                    ST_Multi(ST_MakeEnvelope(%s, 39.294, %s, 39.295, 4326)),
                    ST_SetSRID(ST_MakePoint(%s, 39.2945), 4326),
                    %s, %s, %s, 'Private mailing address', %s
                )
                RETURNING parcel_id
                """,
                (
                    source_parcel_id, land_value, improvement_value, west, west + 0.0002,
                    west + 0.0001, owner_name, owner_entity_name, owner_type, run.ingestion_run_id,
                ),
            ).fetchone()["parcel_id"]
    conn.commit()

    entity_detail = parcel_detail(conn, parcel_ids["owner-llc-pin"])
    assert entity_detail["owner_type"] == "llc"
    assert entity_detail["owner_name"] == "Harbor East Holdings LLC"
    assert "C/O John Smith" not in entity_detail["owner_name"]
    assert entity_detail["owner_name"] != "Harbor East Holdings LLC C/O John Smith"
    assert "owner_mailing_address" not in entity_detail

    individual_detail = parcel_detail(conn, parcel_ids["owner-individual-pin"])
    assert individual_detail["owner_type"] == "individual"
    assert individual_detail["owner_name"] is None
    assert "owner_mailing_address" not in individual_detail
    unknown_detail = parcel_detail(conn, parcel_ids["owner-unknown-pin"])
    assert unknown_detail["owner_type"] == "unknown"
    assert unknown_detail["owner_name"] is None
    assert "owner_mailing_address" not in unknown_detail

    feature_collection = parcel_geojson(conn, "-76.62,39.29,-76.61,39.30")
    owner_features = {
        feature["properties"]["source_parcel_id"]: feature["properties"]
        for feature in feature_collection["features"]
        if feature["properties"]["source_parcel_id"] in parcel_ids
    }
    assert owner_features["owner-llc-pin"]["owner_type"] == "llc"
    assert owner_features["owner-null-type-pin"]["owner_type"] == "unknown"
    for properties in owner_features.values():
        assert "owner_name" not in properties
        assert "owner_mailing_address" not in properties
    llc_features = parcel_geojson(conn, "-76.62,39.29,-76.61,39.30", owner_type="llc")
    assert llc_features["features"]
    assert all(feature["properties"]["owner_type"] == "llc" for feature in llc_features["features"])
    unknown_features = parcel_geojson(conn, "-76.62,39.29,-76.61,39.30", owner_type="unknown")
    assert "owner-null-type-pin" in {
        feature["properties"]["source_parcel_id"] for feature in unknown_features["features"]
    }

    area = trade_area.polygon_area(conn, {
        "type": "Polygon",
        "coordinates": [[
            [-76.62, 39.29], [-76.61, 39.29], [-76.61, 39.30], [-76.62, 39.30], [-76.62, 39.29],
        ]],
    })
    parcel_summary = trade_area.summarize(conn, area)["parcels"]
    assert parcel_summary["summary"]["assessed_value_total"] == pytest.approx(1250)
    owner_summary = parcel_summary["by_owner_type"]
    owner_counts = {row["owner_type"]: row for row in owner_summary}
    for owner_type, expected_value in (
        ("llc", 150), ("individual", 200), ("government", 500),
    ):
        assert owner_counts[owner_type]["parcels"] == 1
        assert owner_counts[owner_type]["assessed_value"] == pytest.approx(expected_value)
    assert owner_counts["unknown"]["parcels"] >= 1
    assert owner_counts["unknown"]["assessed_value"] == pytest.approx(400)
    assert all("owner_name" not in row and "owner_mailing_address" not in row for row in owner_summary)


def test_trade_area_assessment_totals_are_null_when_all_values_are_missing(conn):
    with ingestion_run(
        conn, dataset_key="baltimore_parcels", coverage_key="county:24510",
        geographic_coverage="test", vintage="2026", source_url="test://",
    ) as run:
        conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm,
                assessed_land_value, assessed_improvement_value, geom, centroid,
                owner_type, ingestion_run_id
            )
            VALUES (
                '24510', 'missing-assessments-pin', '1 Missing Assessments Street', 100,
                NULL, NULL,
                ST_Multi(ST_MakeEnvelope(-76.6199, 39.2994, -76.6197, 39.2996, 4326)),
                ST_SetSRID(ST_MakePoint(-76.6198, 39.2995), 4326),
                'unknown', %s
            )
            """,
            (run.ingestion_run_id,),
        )
    conn.commit()

    area = trade_area.polygon_area(conn, {
        "type": "Polygon",
        "coordinates": [[
            [-76.62, 39.299], [-76.619, 39.299], [-76.619, 39.3],
            [-76.62, 39.3], [-76.62, 39.299],
        ]],
    })
    parcels = trade_area.summarize(conn, area)["parcels"]

    assert parcels["summary"]["parcels"] == 1
    assert parcels["summary"]["assessed_value_total"] is None
    assert parcels["by_owner_type"] == [{
        "owner_type": "unknown",
        "parcels": 1,
        "assessed_value": None,
    }]


def test_underwriting_persistence_and_site_never_expose_party_names(conn):
    from creiq.api.underwriting import DealWrite, create_deal, delete_deal, get_deal, site, update_deal
    from creiq.underwriting.inputs import DealInputs

    with ingestion_run(
        conn, dataset_key="baltimore_parcels", coverage_key="county:24510",
        geographic_coverage="test", vintage="2026", source_url="test://",
    ) as run:
        parcel_id = conn.execute(
            """
            INSERT INTO property.parcel (
                jurisdiction_geoid, source_parcel_id, address, lot_area_sqm, geom, centroid,
                assessed_land_value, assessed_improvement_value, owner_name, owner_entity_name, owner_type,
                owner_mailing_address, ingestion_run_id
            )
            VALUES (
                '24510', 'underwriting-site-pin', '5 N Calvert St', 500,
                ST_Multi(ST_MakeEnvelope(-76.613, 39.29, -76.612, 39.291, 4326)),
                ST_SetSRID(ST_MakePoint(-76.6125, 39.2905), 4326),
                1200000, NULL,
                'HARBOR EAST HOLDINGS LLC C/O Jane Doe', 'Harbor East Holdings LLC', 'llc',
                '123 Private Mailing Address', %s
            )
            RETURNING parcel_id
            """,
            (run.ingestion_run_id,),
        ).fetchone()["parcel_id"]
    conn.commit()

    sample_path = Path(__file__).resolve().parents[2] / "data" / "underwriting" / "sample_deal.json"
    inputs = DealInputs.model_validate_json(sample_path.read_text(encoding="utf-8"))
    payload = DealWrite(name="Persistence test deal", parcel_id=parcel_id, inputs=inputs)
    created = create_deal(conn, payload)
    saved = get_deal(conn, created["deal_id"])
    assert saved["name"] == payload.name
    assert saved["parcel_id"] == parcel_id
    assert saved["inputs"]["name"] == inputs.name

    updated = update_deal(conn, created["deal_id"], payload.model_copy(update={"name": "Updated test deal"}))
    assert updated == {"deal_id": created["deal_id"]}
    assert get_deal(conn, created["deal_id"])["name"] == "Updated test deal"
    assert delete_deal(conn, created["deal_id"]) == {"deal_id": created["deal_id"], "deleted": True}

    response = site(conn, parcel_id)
    assert response["parcel"]["owner_type"] == "llc"
    assert response["parcel"]["owner_entity_name"] == "Harbor East Holdings LLC"
    assert response["parcel"]["assessed_total_value"] == 1200000
    detail = parcel_detail(conn, parcel_id)
    assert response["parcel"]["history_loaded"] == detail["history_loaded"]
    assert response["parcel"]["history_partial"] == detail["history_partial"]
    response_json = json.dumps(response, default=str)
    assert "Jane Doe" not in response_json
    assert "123 Private Mailing Address" not in response_json

    def response_keys(value):
        if isinstance(value, dict):
            return set(value) | set().union(*(response_keys(child) for child in value.values()))
        if isinstance(value, list):
            return set().union(*(response_keys(child) for child in value))
        return set()

    assert not {"owner_name", "owner_mailing_address", "grantee", "grantor"} & response_keys(response)


def test_underwriting_deals_reject_missing_parcel_references(conn):
    from fastapi import HTTPException

    from creiq.api.underwriting import DealWrite, create_deal, delete_deal, update_deal
    from creiq.underwriting.inputs import DealInputs

    sample_path = Path(__file__).resolve().parents[2] / "data" / "underwriting" / "sample_deal.json"
    inputs = DealInputs.model_validate_json(sample_path.read_text(encoding="utf-8"))
    missing_parcel_id = conn.execute(
        "SELECT COALESCE(max(parcel_id), 0) + 1 AS parcel_id FROM property.parcel"
    ).fetchone()["parcel_id"]
    invalid_payload = DealWrite(
        name="Missing parcel test deal",
        parcel_id=missing_parcel_id,
        inputs=inputs,
    )

    with pytest.raises(HTTPException) as create_error:
        create_deal(conn, invalid_payload)
    assert create_error.value.status_code == 422
    assert create_error.value.detail == f"parcel {missing_parcel_id} not found"

    created = create_deal(
        conn,
        DealWrite(name="Unlinked test deal", parcel_id=None, inputs=inputs),
    )
    with pytest.raises(HTTPException) as update_error:
        update_deal(conn, created["deal_id"], invalid_payload)
    assert update_error.value.status_code == 422
    assert update_error.value.detail == f"parcel {missing_parcel_id} not found"
    delete_deal(conn, created["deal_id"])
    conn.commit()
