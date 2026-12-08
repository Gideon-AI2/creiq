# 08. Development Roadmap

Sequenced so that data and methods are validated before the features that depend on them. No dates:
phases 4 onward depend on licensing and hosting decisions listed in `11-status-register.md`.

| Phase | Scope | Exit criteria | State |
| --- | --- | --- | --- |
| 0. Foundation | Specifications, schema, provenance, ingestion, API, map workspace for Baltimore City | Full city load; trade-area totals reconcile with published county figures; tests pass | Done |
| 1. Harden the foundation | Vector tiles, polygon drawing, drive-time areas, age/race/ethnicity variables, block-weighted apportionment (TA-8), confidence calibration, NAICS crosswalk | Trade-area error measured against decennial blocks | Next |
| 2. Retail and property depth | Liquor-license and other City business datasets, brand normalization, Maryland statewide parcels, parcel detail page | Establishment coverage measured against an independent list | Planned |
| 3. Models | Consumer spending (CS-1), retail void (RV-1), site scoring (SS-1) | Each model documented with assumptions and back-tested | Planned |
| 4. Accounts and research | Authentication, roles, saved areas, reports, exports | Security review | Planned |
| 5. Licensed data | Mobility vendor for Foot Traffic; evaluate POI and listings vendors | Signed license; ClickHouse store if volumes require | Blocked on vendor selection |
| 6. Production | AWS deployment, scheduled ingestion (Celery), caching (Redis), monitoring, backups | Load test and recovery drill | Planned |
| 7. Expansion | Baltimore County, Greater Baltimore, DMV, nationwide | One command loads a county's national datasets; a loader exists per added jurisdiction | Planned |

## Expanding to another county
1. `creiq-ingest tiger|acs|lodes|osm --county <GEOID>` (national sources, no code changes; LODES and
   OSM need the state added to `ingest/fips.py`).
2. Add `ingest/jurisdictions/<name>.py` for parcels, zoning and neighborhoods, and register the
   datasets and their license position in `sources.yaml`.
3. Add a market selector to the interface (today the market is `NEXT_PUBLIC_DEFAULT_COUNTY`).
