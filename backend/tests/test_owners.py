import pytest

from creiq.ingest.jurisdictions import baltimore_city
from creiq.owner import classify_owner


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("MAYOR AND CITY COUNCIL OF BALTIMORE", "government"),
        ("ABC L.L.C.", "llc"),
        ("XYZ LLC THE", "llc"),
        ("NEW HOPE CHURCH INC", "corporation"),
        ("JONES FAMILY TRUST", "trust"),
        ("BALTIMORE MINISTRIES INC", "corporation"),
        ("BALTIMORE MINISTRIES", "institution"),
        ("SMITH JOHN & MARY", "individual"),
        ("DOLLCO", "individual"),
        ("", "unknown"),
        ("  ", "unknown"),
        (None, "unknown"),
    ],
)
def test_classify_owner(name, expected):
    assert classify_owner(name) == expected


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
    assert row["owner_mailing_address"] == "1 Private Road"
