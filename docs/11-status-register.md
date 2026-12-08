# 11. Project Status Register

Single place for what is done, what is not, open decisions and risks. Update with every change.

## Completed
| Item | Evidence |
| --- | --- |
| Specification set (docs 01-11) | `docs/` |
| Source registry with access class and license position | `data/registry/sources.yaml`, doc 04 |
| PostGIS schema with enforced provenance | `backend/migrations/versions/0001_foundation.py` |
| Ingestion: TIGER, ZCTA, ACS, LODES WAC, OSM, Baltimore neighborhoods, zoning, parcels | `creiq-ingest baltimore-city` |
| CoDeMap sales history and permit ingestion, parcel API and trade-area market activity | `backend/creiq/ingest/jurisdictions/baltimore_dhcd.py`, `backend/creiq/api/routes.py`, `backend/creiq/analytics/trade_area.py` |
| Trade-area analytics with margins of error and confidence | `backend/creiq/analytics/` |
| API | `backend/creiq/api/routes.py` |
| Map workspace and data-sources page | `frontend/` |
| Automated tests and CI workflow | `backend/tests/`, `.github/workflows/ci.yml` |

## Loaded data (Baltimore City)
| Dataset | Vintage | Rows |
| --- | --- | --- |
| County / tracts / block groups | TIGER 2024 | 1 / 199 / 618 |
| ZCTAs | 2020 | 32 |
| Neighborhoods | 2026-07-31 | 279 |
| ACS 5-year observations | 2020-2024 | 28,894 |
| LODES WAC observations | 2024 | 3,708 |
| OSM establishments | 2026-12-07 extract | 4,302 |
| Zoning districts | 2025-09-08 | 2,464 |
| Parcels | 2026-06-30 | 236,971 |
| Sales history (CoDeMap) | unknown | 919,027 |
| Permits (CoDeMap) | unknown | 1,121,939 |

Dates for City layers are the service's last-edit date.

## Not built
Foot traffic, consumer spending, retail void, competitive intelligence, market trends, site
scoring, reports, saved research, accounts, production deployment, scheduled refresh, vector tiles,
drive-time areas, polygon drawing in the interface.

## Decisions needed
| # | Decision | Why it matters |
| --- | --- | --- |
| D1 | Mobility data vendor and budget | Foot Traffic and visitor-origin trade areas cannot exist without it |
| D2 | Written confirmation of Baltimore City open-data terms | Parcel, zoning, neighborhood, sales and permit data are restricted to internal analysis until then |
| D3 | Licensed POI vendor vs. improving on OSM and City licence data | Void analysis needs near-complete establishment coverage |
| D4 | Cloud account and hosting budget | Production deployment |
| D5 | Identity provider and tenancy model | Accounts, saved research |
| D6 | Mapbox account, or stay on MapLibre with open tiles | Basemap terms at production traffic; OpenFreeMap is a donation-funded public service |

## Risks and known limitations
| Risk | Effect | Mitigation |
| --- | --- | --- |
| Areal weighting assumes uniform density | Small trade areas can be materially off | Confidence level shown; TA-8 block weighting planned |
| Reported MOE excludes apportionment error | Uncertainty understated | Stated wherever MOE is shown |
| OSM coverage incomplete and uneven | Business counts are lower bounds | Labelled; D3 |
| Vacancy flags interpreted from field names | `is_vacant_*` may not match the City's definition | Check the City data dictionary |
| City ArcGIS layers can change schema without notice | Loader failure | Failed runs keep previous data and record the error |
| LODES counts are noise-infused | Small-area job counts approximate | Labelled; no MOE published |
| GeoJSON layer delivery | Will not scale past one county | Vector tiles in phase 1 |
| No authentication | Must not be exposed publicly | Compose binds to localhost only |
