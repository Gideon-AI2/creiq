# 10. Testing & QA Framework

## Levels
| Level | What it covers | Where | Runs in CI |
| --- | --- | --- | --- |
| Unit | Formulas (median interpolation, MOE, ratios, confidence), parsers, taxonomy and registry rules | `backend/tests/test_estimates.py`, `test_ingest_parsers.py` | yes |
| Database integration | Migration, upserts, trade-area apportionment on synthetic block groups with known answers | `backend/tests/test_trade_area_db.py` | yes (PostGIS service) |
| Static | `ruff` (incl. security rules), `tsc --noEmit`, `eslint`, `next build` | both packages | yes |
| Data validation | Loaded totals reconciled against published figures | manual, table below | no |
| End to end | Map workspace in a browser | manual | no |

## Data validation checks
Run after every full load; record results in `06-methodology.md`.

| Check | Expectation |
| --- | --- |
| ACS geographies matched | Every loaded county, tract, block group and ZCTA has observations |
| County population from apportioned block groups | Equals the published county total |
| Interpolated county median income | Within 2% of the published median |
| LODES block groups without a boundary | None |
| Parcels loaded vs source feature count | Difference explained by missing PINs and merged multi-part parcels |
| Ingestion runs | One current succeeded run per dataset and scope; no `running` rows left |

Last full load (Baltimore City): 850 of 850 ACS geographies matched; population 573,243 equals
published; median income $62,112 vs $62,177 published; no unmatched LODES block groups; 236,971
parcels from 238,369 source features (1 skipped, 1,397 multi-part features merged).

## Rules
- A formula change needs a unit test with a hand-computed expectation.
- A new ingestion job needs a parser test and a reconciliation check against a published total.
- A new estimate must expose method, assumptions and confidence before it is shown.
- Tests never call external services; network loaders are exercised by the data validation checks.

## Gaps
- No automated browser tests (Playwright planned with phase 1).
- No load or performance tests.
- No small-area accuracy measurement for apportionment (planned: compare with decennial blocks).
- No security testing; there is no authentication yet.
