# CREIQ

Location intelligence for commercial real estate: site selection, trade-area analysis, retail and
property research. Baltimore City first, built so the same pipeline extends to any U.S. county.

This repository holds the foundation: the specification set in `docs/`, a PostGIS schema with dataset
provenance, a FastAPI backend, ingestion jobs for public Baltimore data, and a Next.js map workspace.

## What works today

- Boundaries: county, tracts, block groups (Census TIGER/Line), ZCTAs (TIGERweb), neighborhoods (City).
- Demographics: ACS 5-year estimates with margins of error; LODES workplace jobs.
- Businesses: OpenStreetMap points classified into a CREIQ category taxonomy.
- Property: Baltimore City parcels with assessment, sale and vacancy attributes; zoning districts.
- Trade areas: radius, boundary or polygon. Counts are apportioned from block groups and returned as
  labelled estimates with method, margin of error, confidence level and sources.
- Map workspace: choropleths, business and parcel layers, search, trade-area results, data-source page.

Not built yet: foot traffic (needs a licensed mobility vendor), consumer spending, retail void
analysis, site scoring, saved research and reports, accounts. See `docs/11-status-register.md`.

## Run it

Requires Docker.

```sh
cp .env.example .env
docker compose up -d --build
docker compose exec api creiq-ingest baltimore-city      # parcels (about 238,000) take the longest
```

Then open http://localhost:3000. API docs are at http://localhost:8000/docs.

Add `--parcel-limit 20000` to the ingest command for a quick development sample. Each ingestion
command is idempotent; `creiq-ingest --help` lists them.

## Develop

```sh
# backend (Python 3.12+), from backend/
pip install -e ".[dev]"
REGISTRY_DIR=../data/registry CACHE_DIR=../data/cache uvicorn creiq.api.main:app --reload
ruff check . && pytest            # set CREIQ_TEST_DATABASE_URL to include the PostGIS tests

# frontend (Node 22+), from frontend/
npm install && npm run dev
npm run lint && npm run typecheck
```

`CREIQ_TEST_DATABASE_URL` must point at a scratch database with the `postgis` and `pg_trgm`
extensions available: the tests drop and recreate the CREIQ schemas in it.

## Layout

| Path | Contents |
| --- | --- |
| `docs/` | Specifications, methodology, roadmap and the status register |
| `data/registry/` | Machine-readable data source registry and business taxonomy |
| `backend/creiq/ingest/` | Ingestion jobs; `jurisdictions/` holds locality-specific loaders |
| `backend/creiq/analytics/` | Estimation formulas and trade-area analysis |
| `backend/creiq/api/` | FastAPI routes |
| `backend/migrations/` | Alembic migrations (PostGIS schema) |
| `frontend/` | Next.js map workspace |

## Data and licensing

Every dataset is registered in `data/registry/sources.yaml` with its access class (public, licensed,
proprietary) and license position, and every load is recorded in `meta.ingestion_run`. Baltimore City
and Maryland open-data items do not publish license terms on the items themselves; they are marked
unverified and must not be redistributed until the terms are confirmed. OpenStreetMap data is ODbL.
