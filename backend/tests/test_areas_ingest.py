import hashlib

import pytest

from creiq.ingest import arcgis
from creiq.ingest.bls_economy import parse_industry_titles, parse_laus_response, parse_qcew_csv
from creiq.ingest.community_associations import merge_duplicate_records, parse_cad_csv
from creiq.ingest.designated_areas import parse_chap_area, parse_md_area


def test_cad_parser_drops_contacts_parses_districts_and_hashes_natural_key():
    content = (
        "\ufeff,Organization Name,Organization Address,City,State,Zip Code,Website,Council Districts,"
        "Community Category,Community Subcategory,Organization Boundary,Last Updated,"
        "Contact First Name,Contact Last Name,Phone,Email,President Name\n"
        ', Harbor East Association , 123 Main St ,Baltimore,MD,21201,https://example.org,'
        '" District 4; District 14 ",Residential,Neighborhood,Harbor East,01/02/2025,'
        "Private,Person,410-555-1234,person@example.org,Another Person\n"
    )
    [record] = parse_cad_csv(content)
    expected = hashlib.md5(
        b"HARBOR EAST ASSOCIATION|123 MAIN ST|21201", usedforsecurity=False
    ).hexdigest()
    assert record["source_record_id"] == expected
    assert record["council_districts"] == ["4", "14"]
    assert record["source_last_update"].isoformat() == "2025-01-02"
    assert record["boundary_description"] == "Harbor East"
    assert not any("contact" in key or "phone" in key or "email" in key or "president" in key for key in record)
    assert not any(
        value in str(record)
        for value in ("Private", "Person", "410-555-1234", "person@example.org", "Another Person")
    )


def test_cad_parser_accepts_real_export_headers():
    content = (
        '"","Name","Address","City","State","Zip","Contact First Name","Contact Last Name",'
        '"Phone","Email","Website","Secondary Contact First Name","Secondary Contact Last Name",'
        '"Secondary Contact Email","Secondary Contact Phone","City Council Districts","President Name",'
        '"Community Category","Community Subcategory","Organization Boundary","Last Update"\n'
        '"","Harbor East Association","123 Main St","Baltimore","MD","21201","","","","","","",'
        '"","","","District 4; District 14","","Residential","Neighborhood","Harbor East","01/02/2025"\n'
    )

    [record] = parse_cad_csv(content)

    assert record["council_districts"] == ["4", "14"]
    assert record["source_last_update"].isoformat() == "2025-01-02"


@pytest.mark.parametrize(
    ("website", "expected"),
    [
        ("www.highlandtown.com", "https://www.highlandtown.com"),
        ("http://example.com", "http://example.com"),
        ("contact@example.com", "contact@example.com"),
    ],
)
def test_cad_parser_normalizes_bare_website_hosts(website, expected):
    [record] = parse_cad_csv(f"Name,Website\nAssociation,{website}\n")
    assert record["website"] == expected


@pytest.mark.parametrize("content", ["<html><body>Export failed</body></html>", '"Name","Address"\n'])
def test_cad_parser_rejects_invalid_or_empty_exports(content):
    with pytest.raises(RuntimeError, match="CAD export"):
        parse_cad_csv(content)


def test_cad_duplicate_records_merge_missing_fields():
    content = (
        ",Organization Name,Organization Address,City,State,Zip Code,Website,Council Districts,"
        "Community Category,Community Subcategory,Organization Boundary\n"
        ",Charles Johnson Park Development Corp,1 Park Rd,Baltimore,MD,21201,,4,Nonprofit,,Park area\n"
        ",Charles Johnson Park Development Corp,1 Park Rd,Baltimore,MD,21201,https://cjpark.org,,Nonprofit,,"
        "Later boundary\n"
    )
    records, duplicates_merged = merge_duplicate_records(parse_cad_csv(content))

    assert len(records) == 1
    assert duplicates_merged == 1
    assert records[0]["website"] == "https://cjpark.org"
    assert records[0]["council_districts"] == ["4"]
    assert records[0]["boundary_description"] == "Park area"


def test_md_designated_area_parser_whitelists_attributes_and_maps_baltimore_city():
    record = parse_md_area(
        "md_opportunity_zone_2",
        {
            "GEOID": "24001000100",
            "NAMELSA": "Opportunity tract",
            "COUNTY_": " Baltimore city ",
            "pop": 1000,
            "mfi": 55000,
            "Contact_Name": "Do not retain",
        },
    )
    assert record["source_record_id"] == "24001000100"
    assert record["name"] == "Opportunity tract"
    assert record["county_geoid"] == "24510"
    assert record["attributes"] == {"pop": 1000, "mfi": 55000, "mfi_rat": None,
                                    "pov_rte": None, "rurl_dj": None, "COUNTY_": " Baltimore city "}
    assert "Contact_Name" not in record["attributes"]

    tract = parse_md_area(
        "md_opportunity_zone_1",
        {"CT_2010": "24510000100", "COUNTY_N": "Baltimore city", "MHI": 40000},
    )
    assert tract["name"] == "Census tract 24510000100"
    assert tract["county_geoid"] == "24510"

    sustainable = parse_md_area(
        "md_sustainable_community",
        {
            "OBJECTID": 6,
            "Name": "Sustainable place",
            "County": "Baltimore city",
            "Date_Des": 1735689600000,
            "Program": "SC",
        },
    )
    assert sustainable["designated_on"].isoformat() == "2025-01-01"


def test_brni_induction_year_is_parsed_as_year():
    area = parse_md_area(
        "md_brni_area",
        {"OBJECTID_1": 1, "BRNI_AREAS": "Neighborhood", "BRNI_Short": "BRNI", "Induction_Date1": 2017.0},
    )
    assert area["designated_on"].isoformat() == "2017-01-01"
    assert area["attributes"]["induction_year"] == 2017

    invalid_year = parse_md_area(
        "md_brni_area",
        {"OBJECTID_1": 2, "BRNI_AREAS": "Invalid year", "Induction_Date1": 2201.0},
    )
    assert invalid_year["designated_on"] is None
    assert invalid_year["attributes"]["induction_year"] is None


def test_chap_parser_uses_objectid_and_preserves_raw_area_type():
    record = parse_chap_area({
        "OBJECTID": 38,
        "GIS_ID": "duplicate-id",
        "AREA_NAME": "Historic District",
        "AREA_TYPE": 2,
        "CHAPcode": "H-1",
        "ACRE": 12.5,
        "URL": "https://example.org",
        "Contact_Email": "Do not retain",
    })
    assert record["source_record_id"] == "38"
    assert record["county_geoid"] == "24510"
    assert record["attributes"] == {"AREA_TYPE": 2, "CHAPcode": "H-1", "ACRE": 12.5}
    assert record["reference_url"] == "https://example.org"
    assert "Contact_Email" not in record["attributes"]


def test_qcew_csv_maps_empty_cells_to_none():
    content = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages,"
        "avg_wkly_wage,lq_month3_emplvl,oty_month3_emplvl_pct_chg\n"
        "24510,0,10,10,0,2025,1,,15301,340000,345000,346722,1000000000,1300,1.12,\n"
    )
    [record] = parse_qcew_csv(content, "24510")
    assert record["year"] == 2025
    assert record["qtr"] == 1
    assert record["establishments"] == 15301
    assert record["month3_emplvl"] == 346722
    assert record["disclosure_code"] is None
    assert record["oty_month3_emplvl_pct_chg"] is None


def test_qcew_csv_nulls_suppressed_comparison_values():
    content = (
        "area_fips,own_code,industry_code,agglvl_code,size_code,year,qtr,disclosure_code,"
        "qtrly_estabs,month1_emplvl,month2_emplvl,month3_emplvl,total_qtrly_wages,avg_wkly_wage,"
        "lq_month3_emplvl,lq_disclosure_code,oty_month3_emplvl_pct_chg,oty_disclosure_code\n"
        "24510,5,62,74,0,2025,1,,10,100,100,100,1000,2000,0,N,1.5,\n"
        "24510,5,54,74,0,2025,1,,10,100,100,100,1000,2000,1.25,,0,N\n"
    )
    lq_suppressed, oty_suppressed = parse_qcew_csv(content, "24510")

    assert lq_suppressed["lq_month3_emplvl"] is None
    assert lq_suppressed["oty_month3_emplvl_pct_chg"] == pytest.approx(1.5)
    assert oty_suppressed["lq_month3_emplvl"] == pytest.approx(1.25)
    assert oty_suppressed["oty_month3_emplvl_pct_chg"] is None


def test_qcew_industry_title_parser():
    assert parse_industry_titles("industry_code,industry_title\n10,Total covered\n") == [
        {"industry_code": "10", "title": "Total covered"}
    ]


def test_laus_response_parser_reads_preliminary_observation():
    records = parse_laus_response({
        "status": "REQUEST_SUCCEEDED",
        "Results": {
            "series": [{
                "seriesID": "LAUCN245100000000003",
                "data": [{
                    "year": "2026",
                    "period": "M10",
                    "periodName": "October",
                    "value": "4.9",
                    "footnotes": [{"code": "P", "text": "Preliminary"}],
                }],
            }]
        },
    })
    assert records == [{
        "area_fips": "24510",
        "year": 2026,
        "month": 10,
        "measure": "unemployment_rate",
        "value": 4.9,
        "preliminary": True,
    }]


def test_arcgis_iter_features_uses_where_filter(monkeypatch):
    monkeypatch.setattr(
        arcgis, "layer_info", lambda _url: {"objectIdField": "OBJECTID", "maxRecordCount": 1}
    )
    calls = []

    def get_json(_url, params):
        calls.append(params)
        if params["resultOffset"] == 0:
            return {"features": [{"type": "Feature", "properties": {"OBJECTID": 1}, "geometry": None}]}
        return {"features": []}

    monkeypatch.setattr(arcgis.http, "get_json", get_json)
    features = list(arcgis.iter_features("https://example.org/0", ["OBJECTID"], where="OZ='Yes'"))
    assert len(features) == 1
    assert all(call["where"] == "OZ='Yes'" for call in calls)
