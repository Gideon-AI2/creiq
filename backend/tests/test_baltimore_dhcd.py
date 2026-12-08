from datetime import date

from creiq.ingest import arcgis
from creiq.ingest.jurisdictions import baltimore_dhcd


def test_parcel_key_normalizes_blocklot():
    assert baltimore_dhcd.parcel_key("3732 006A") == "3732006A"
    assert baltimore_dhcd.parcel_key(None) is None
    assert baltimore_dhcd.parcel_key("  ") is None


def test_sale_row_converts_zero_price_and_party_names():
    row = baltimore_dhcd.sale_row({
        "blocklot": "3732 006A",
        "salenum": 4,
        "ADJUSTED_PRICE": 0,
        "HOW_CONVEYED": "ARMS LENGTH - WARRANTY DEED",
        "NEW_OWNER1": "New owner one",
        "NEW_OWNER2": "New owner two",
        "PREV_OWNER1": "Previous owner",
    })
    assert row["source_parcel_id"] == "3732006A"
    assert row["price"] is None
    assert row["is_arms_length"] is True
    assert row["grantee"] == "New owner one; New owner two"
    assert row["grantor"] == "Previous owner"
    assert baltimore_dhcd.sale_row({"blocklot": None}) is None
    assert baltimore_dhcd._sale_record_id({"blocklot": "3732 006A ", "salenum": 4}) == "3732 006A#4"
    assert baltimore_dhcd._sale_record_id({"blocklot": None, "salenum": 4}) is None


def test_permit_row_maps_codemmap_fields():
    row = baltimore_dhcd.permit_row({
        "blocklot": "3732 006A",
        "csm_caseno": "B23012345",
        "case_type": "Building",
        "NewPermitType": "Alteration",
        "csm_description": "Renovation",
        "csm_cost": 1200,
        "csm_issued_date": 1704067200000,
        "csm_expr_date": None,
        "com_existing_use": "Residential",
        "csm_use": "Residential",
        "ACAUrl": "https://example.test/permit",
    })
    assert row == {
        "source_parcel_id": "3732006A",
        "case_number": "B23012345",
        "case_type": "Building",
        "permit_type": "Alteration",
        "description": "Renovation",
        "declared_cost": 1200,
        "issued_date": date(2024, 1, 1),
        "expiration_date": None,
        "existing_use": "Residential",
        "proposed_use": "Residential",
        "reference_url": "https://example.test/permit",
    }
    assert baltimore_dhcd.permit_row({"blocklot": ""}) is None


def test_epoch_date_handles_milliseconds_and_invalid_values():
    assert arcgis.epoch_date(1577836800000) == date(2020, 1, 1)
    assert arcgis.epoch_date(None) is None
    assert arcgis.epoch_date("1577836800000") is None


def test_ingestion_uses_stable_source_keys(monkeypatch):
    monkeypatch.setattr(baltimore_dhcd, "_ingest_table", lambda conn, **kwargs: kwargs)
    sales = baltimore_dhcd.ingest_sales(None)
    permits = baltimore_dhcd.ingest_permits(None)
    assert sales["key_field"] is None
    assert permits["key_field"] == "csm_caseno"


def test_iter_rows_pages_by_oid(monkeypatch):
    requests = []
    pages = iter([
        {"features": [{"attributes": {"OBJECTID": 1}}, {"attributes": {"OBJECTID": 5}}]},
        {"features": []},
    ])

    def get_json(url, params):
        if url == "layer":
            return {"objectIdField": "OBJECTID", "fields": [], "maxRecordCount": 2}
        requests.append(params)
        return next(pages)

    monkeypatch.setattr(arcgis.http, "get_json", get_json)
    assert list(arcgis.iter_rows("layer", [])) == [{"OBJECTID": 1}, {"OBJECTID": 5}]
    assert [request["where"] for request in requests] == ["OBJECTID > -1", "OBJECTID > 5"]
    assert all(request["orderByFields"] == "OBJECTID" for request in requests)


def test_iter_rows_pages_by_escaped_natural_key_and_skips_null(monkeypatch):
    requests = []
    pages = iter([
        {"features": [{"attributes": {"ESRI_OID": 1, "csm_caseno": "A'01"}}]},
        {"features": [
            {"attributes": {"ESRI_OID": 2, "csm_caseno": "B"}},
            {"attributes": {"ESRI_OID": 3, "csm_caseno": None}},
        ]},
        {"features": [{"attributes": {"ESRI_OID": 4, "csm_caseno": "C"}}]},
        {"features": []},
    ])

    def get_json(url, params):
        if url == "layer":
            return {
                "fields": [{"name": "ESRI_OID", "type": "esriFieldTypeOID"}],
                "maxRecordCount": 2,
            }
        requests.append(params)
        return next(pages)

    monkeypatch.setattr(arcgis.http, "get_json", get_json)
    rows = list(arcgis.iter_rows("layer", ["csm_caseno"], key_field="csm_caseno"))
    assert [row["csm_caseno"] for row in rows] == ["A'01", "B", "C"]
    assert [request["where"] for request in requests] == [
        "csm_caseno > ''",
        "csm_caseno > 'A''01'",
        "csm_caseno > 'B'",
        "csm_caseno > 'C'",
    ]
    assert all(request["orderByFields"] == "csm_caseno" for request in requests)
