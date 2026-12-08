import re

_OWNER_CLASSES = (
    ("government", re.compile(
        r"^\s*(?:UNITED STATES|SECRETARY OF|DEPARTMENT OF)\b|"
        r"\b(?:MAYOR AND (?:CITY )?COUNCIL|CITY OF BALTIMORE|STATE OF MARYLAND|"
        r"HOUSING AUTHORITY|HOUSING COMMISSION|BOARD OF EDUCATION|BOARD OF SCHOOL COMMISSIONERS|"
        r"COUNTY COMMISSIONERS)\b",
        re.IGNORECASE,
    )),
    ("llc", re.compile(
        r"\b(?:L\.?\s?L\.?\s?C\b|LIMITED LIABILITY (?:COMPANY|CO)\b\.?)",
        re.IGNORECASE,
    )),
    ("corporation", re.compile(
        r"\b(?:FEDERAL NATIONAL MORTGAGE ASSOCIATION|NATIONAL ASSOCIATION|"
        r"INCORPORATED|CORPORATION|COMPANY|LIMITED PARTNERSHIP|"
        r"LIMITED LIABILITY PARTNERSHIP|BANK OF|"
        r"L\.?\s?L\.?\s?L\.?\s?P\.?|L\.?\s?L\.?\s?P\.?|L\.?\s?P\.?|"
        r"INC\.?|CORP\.?|CO\.?|LTD\.?)(?=\W|$)|"
        r"\bBANK(?:,?\s+(?:NATIONAL ASSOCIATION|N\.?\s?A\.?))?\s*$|"
        r"\bN\.\s?A\.?\s*$",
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
    normalized_name = " ".join(re.sub(r"[^\w\s]|_", "", name).split()).casefold()
    if normalized_name in {"unknown", "owner unknown", "unknown owner"}:
        return "unknown"
    for owner_type, pattern in _OWNER_CLASSES:
        if pattern.search(name):
            return owner_type
    return "individual"
