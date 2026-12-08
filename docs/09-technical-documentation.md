# 09. Technical Documentation

## Services
| Service | Port | Start |
| --- | --- | --- |
| PostGIS | 5432 | `docker compose up -d db` |
| API | 8000 | `docker compose up -d api` (runs `alembic upgrade head` first) |
| Web | 3000 | `docker compose up -d web`, or `npm run dev` in `frontend/` |

## Configuration
| Variable | Used by | Default |
| --- | --- | --- |
| `DATABASE_URL` | API, ingestion | `postgresql://creiq:creiq_local_dev@localhost:5432/creiq` |
| `CORS_ORIGINS` | API | `http://localhost:3000` |
| `REGISTRY_DIR` | API, ingestion | `/app/data/registry` |
| `CACHE_DIR` | ingestion | `/app/data/cache` (downloads are cached here) |
| `MAX_TRADE_AREA_RADIUS_M` | API | `80000` |
| `API_INTERNAL_URL` | web (build time) | `http://localhost:8000`; `http://api:8000` in the image. Next proxies `/api` to it |
| `NEXT_PUBLIC_API_URL` | web (build time) | empty (same origin). Set only to call the API directly from the browser |
| `NEXT_PUBLIC_BASEMAP_STYLE_URL` | web (build time) | OpenFreeMap Positron |
| `NEXT_PUBLIC_DEFAULT_COUNTY` | web (build time) | `24510` |
| `CREIQ_TEST_DATABASE_URL` | tests | unset (PostGIS tests are skipped) |

## API
Interactive documentation is served at `/docs`. All data endpoints are under `/api/v1`.

| Method and path | Returns |
| --- | --- |
| `GET /health` | Service and PostGIS version |
| `GET /datasets` | Registry joined to the current ingestion run of each dataset |
| `GET /variables` | Demographic and jobs variables |
| `GET /geography-types` | Boundary types with counts |
| `GET /geographies?type=&county=&variable=` | Boundary GeoJSON, optionally with one variable |
| `GET /geographies/{id}` | One boundary with all published observations |
| `GET /search?q=` | Matching geographies, parcel addresses and establishments |
| `GET /business-categories` | Taxonomy with establishment counts |
| `GET /establishments?bbox=&group=` | Establishment GeoJSON |
| `GET /parcels?bbox=` | Parcel GeoJSON; viewport at most 0.04 degrees wide |
| `GET /parcels/{id}` | One parcel with zoning |
| `POST /trade-areas/summary` | Trade-area estimates (`radius`, `polygon` or `geography`) |

Feature collections are capped at 5,000 features and report `truncated: true` when cut.

## Ingestion
`creiq-ingest <command>`; run inside the API container or with the backend installed.

| Command | Loads |
| --- | --- |
| `sync-registry` | Registry and taxonomy YAML into the database |
| `tiger --county --year` | County, tracts, block groups; ZCTAs overlapping the county |
| `acs --county --year` | ACS 5-year observations for those geographies |
| `lodes --county --year` | Workplace jobs by block group |
| `osm --county` | OSM establishments inside the county |
| `baltimore-neighborhoods`, `baltimore-zoning`, `baltimore-parcels [--limit]` | City layers |
| `baltimore-city [--parcel-limit]` | All of the above in dependency order |
| `registry-doc` | Regenerates `docs/04-data-source-registry.md` on stdout |

Every job opens a `meta.ingestion_run` row, commits it as `running`, loads inside one
transaction, then marks the run `succeeded` and current. A failure rolls the data back and
records the error, leaving the previous data in place.

## Adding things
- **A variable**: add it to `VARIABLES` in `ingest/acs.py` and rerun `acs`. No migration.
- **A dataset**: register it in `sources.yaml`, write the job, add a CLI command, regenerate doc 04.
- **A schema change**: new Alembic revision in `backend/migrations/versions/`.
- **A business category**: edit `business_categories.yaml`, run `sync-registry`, rerun `osm`.

## Known operational notes
- The API container needs `libexpat1` for the `osmium` wheel (installed in the Dockerfile).
- `pyogrio` attribute filters must use a column that is also read; the TIGER loader filters on `GEOID`.
- The Geofabrik state extract is cached; pass `--refresh` to fetch a newer one.
