import pytest

from creiq.ingest.jurisdictions import baltimore_city
from creiq.owner import classify_owner


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("MAYOR AND CITY COUNCIL OF BALTIMORE", "government"),
        ("BALTIMORE CITY MAYOR AND COUNCIL", "government"),
        ("BALTIMORE CITY BOARD OF SCHOOL COMMISSIONERS, THE", "government"),
        ("UNITED STATES POSTAL SERVICE", "government"),
        ("SECRETARY OF VETERANS AFFAIRS", "government"),
        ("SECRETARY OF HOUSING AND URBAN DEVELOPMENT, THE", "government"),
        ("DEPARTMENT OF HOUSING AND COMMUNITY DEVELOPMENT", "government"),
        ("JOHN & SAMUEL TYSON POST #8509 V.F.W. OF THE UNITED STATES INC", "corporation"),
        ("AMERICAN LEGION DEPARTMENT OF MARYLAND INC", "corporation"),
        ("FEDERAL NATIONAL MORTGAGE ASSOCIATION (FANNIE MAE)", "corporation"),
        ("ASSOCIATED SULPICIANS OF THE UNITED STATES", "individual"),
        ("BEST PLACE (UNITED STATES) LIMITED PARTNERSHIP", "corporation"),
        ("MDP LIMITED LIABILITY PARTNERSHIP", "corporation"),
        ("ABC L.L.C.", "llc"),
        ("XYZ LLC THE", "llc"),
        ("HARBOR VIEW L.P.", "corporation"),
        ("SMITH L. P.", "corporation"),
        ("ACME CO.", "corporation"),
        ("BANK OF AMERICA, N.A", "corporation"),
        ("HARBOR BANK OF MARYLAND, THE", "corporation"),
        ("NEW HOPE CHURCH INC", "corporation"),
        ("JONES FAMILY TRUST", "trust"),
        ("BALTIMORE MINISTRIES INC", "corporation"),
        ("BALTIMORE MINISTRIES", "institution"),
        ("SMITH JOHN & MARY", "individual"),
        ("DOLLCO", "individual"),
        ("JONES COLLEEN", "individual"),
        ("MAYORGA, LORIE A", "individual"),
        ("LEE NA", "individual"),
        ("", "unknown"),
        ("  ", "unknown"),
        (None, "unknown"),
        ("UNKNOWN", "unknown"),
        ("OWNER UNKNOWN", "unknown"),
        ("UNKNOWN OWNER", "unknown"),
        ("unknown.", "unknown"),
        ("Owner, Unknown", "unknown"),
        ("UNKNOWN, OWNER", "unknown"),
        ("UNKNOWN PROPERTIES LLC", "llc"),
    ],
)
def test_classify_owner(name, expected):
    assert classify_owner(name) == expected


@pytest.mark.parametrize(
    "name",
    ["ACME LIMITED LIABILITY COMPANY", "ACME LIMITED LIABILITY CO"],
)
def test_classify_spelled_out_llc(name):
    assert classify_owner(name) == "llc"


def test_parcel_row_extracts_owner_fields():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": " ABC ",
        "OWNER_2": None,
        "OWNER_3": "L.L.C.",
        "MAILTOADD": " 1 Private Road ",
    })

    assert row["owner_name"] == "ABC L.L.C."
    assert row["owner_type"] == "llc"
    assert row["owner_entity_name"] == "ABC L.L.C."
    assert row["owner_mailing_address"] == "1 Private Road"


def test_parcel_row_joins_city_owner_name_fragments():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": "7 NORTH CALVERT STREET ASSOCIATES",
        "OWNER_2": "LLC",
    })

    assert row["owner_entity_name"] == "7 NORTH CALVERT STREET ASSOCIATES LLC"


def test_parcel_row_joins_city_government_name_fragments():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": "MAYOR AND CITY COUNCIL OF",
        "OWNER_2": "BALTIMORE",
    })

    assert row["owner_entity_name"] == "MAYOR AND CITY COUNCIL OF BALTIMORE"


def test_parcel_row_excludes_personal_care_of_line_from_entity_name():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": "ABC LLC",
        "OWNER_2": "C/O JOHN SMITH",
    })

    assert row["owner_name"] == "ABC LLC C/O JOHN SMITH"
    assert row["owner_type"] == "llc"
    assert row["owner_entity_name"] == "ABC LLC"


@pytest.mark.parametrize(
    ("owner_lines", "expected"),
    [
        (
            ["DR LOGAN KEARSE TRUSTEE", "CORNER STONE BAPTIST CHURCH OF CHRIST INC"],
            "CORNER STONE BAPTIST CHURCH OF CHRIST INC",
        ),
        (["ABC LLC", "JOHN SMITH TRUSTEE"], "ABC LLC"),
        (["FOUNTAIN BAPTIST CHURCH TRUSTEES INC"], "FOUNTAIN BAPTIST CHURCH TRUSTEES INC"),
        (
            ["ARMISTEAD GARDENS CHURCH OF GOD, TRUSTEES"],
            "ARMISTEAD GARDENS CHURCH OF GOD, TRUSTEES",
        ),
        (["JOHN SMITH TRUSTEE"], None),
    ],
)
def test_parcel_row_filters_trust_lines_from_entity_candidate(owner_lines, expected):
    props = {"PIN": "123"}
    for index, line in enumerate(owner_lines, start=1):
        props[f"OWNER_{index}"] = line

    row = baltimore_city.parcel_row(props)

    assert row["owner_name"] == " ".join(owner_lines)
    assert row["owner_entity_name"] == expected


def test_parcel_row_excludes_attention_line_from_entity_name():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": "ABC LLC",
        "OWNER_2": "ATTN: JANE DOE",
    })

    assert row["owner_entity_name"] == "ABC LLC"


def test_parcel_row_does_not_treat_trustee_as_entity_name():
    row = baltimore_city.parcel_row({
        "PIN": "123",
        "OWNER_1": "SMITH JOHN",
        "OWNER_2": "TRUSTEE",
    })

    assert row["owner_type"] == "trust"
    assert row["owner_entity_name"] is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("AMERIS BANK", "corporation"),
        ("WELLS FARGO BANK, N.A.", "corporation"),
        ("HARBOR LLLP", "corporation"),
        ("BANK, DANIEL", "individual"),
        ("BANKARD, REBECCA A", "individual"),
    ],
)
def test_classify_lllp_and_bank_entities(name, expected):
    assert classify_owner(name) == expected
