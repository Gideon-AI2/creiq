import re

_OWNER_CLASSES = (
    ("government", re.compile(
        r"\b(?:MAYOR AND CITY COUNCIL|CITY OF BALTIMORE|STATE OF MARYLAND|UNITED STATES|"
        r"HOUSING AUTHORITY|HOUSING COMMISSION|BOARD OF EDUCATION|COUNTY COMMISSIONERS)\b",
        re.IGNORECASE,
    )),
    ("llc", re.compile(r"\bL\.?\s?L\.?\s?C\b", re.IGNORECASE)),
    ("corporation", re.compile(
        r"\b(?:INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|LP|L P|LLP|LTD|LIMITED PARTNERSHIP)\b",
        re.IGNORECASE,
    )),
    ("institution", re.compile(
        r"\b(?:CHURCH|MINISTR\w*|CONGREGATION|UNIVERSITY|COLLEGE|HOSPITAL|FOUNDATION|SCHOOL)\b",
        re.IGNORECASE,
    )),
    ("trust", re.compile(r"\bTRUST(?:EE|EES|S)?\b", re.IGNORECASE)),
)


def classify_owner(name: str | None) -> str:
    if name is None or not name.strip():
        return "unknown"
    for owner_type, pattern in _OWNER_CLASSES:
        if pattern.search(name):
            return owner_type
    return "individual"
