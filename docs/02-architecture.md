# 02. System Architecture

## Layers

```mermaid
flowchart LR
  subgraph Sources
    C[Census TIGER / ACS / LODES]
    B[Baltimore City ArcGIS]
    O[OpenStreetMap extract]
  end
  subgraph Data infrastructure
    I[Ingestion jobs<br/>creiq.ingest]
    DB[(PostgreSQL + PostGIS<br/>meta, geo, demo, business, property)]
  end
  subgraph Analytics engine
    A[creiq.analytics<br/>apportionment, estimates]
  end
  subgraph Backend
    API[FastAPI<br/>/api/v1]
  end
  subgraph Frontend and visualization
    W[Next.js + MapLibre GL]
  end
  C --> I
  B --> I
  O --> I
  I --> DB
  DB --> A --> API --> W
  DB --> API
```

| Layer | Technology | Location |
| --- | --- | --- |
| Frontend | Next.js 15, React 19, TypeScript | `frontend/` |
| Visualization | MapLibre GL JS, GeoJSON sources | `frontend/lib/mapLayers.ts` |
| Backend API | FastAPI, psycopg 3 connection pool | `backend/creiq/api/` |
| Analytics engine | Python formulas plus PostGIS spatial SQL | `backend/creiq/analytics/` |
| Data infrastructure | PostgreSQL 16, PostGIS 3.4, Alembic, ingestion CLI | `backend/creiq/ingest/`, `backend/migrations/` |

## Decisions

**PostGIS is the system of record.** All boundaries, parcels and points live in one database in
EPSG:4326, with GIST indexes. Areas and buffers are computed on the `geography` type, so they are
geodesic and need no per-region projection.

**One geography table.** `geo.geography` holds every boundary type nationwide, keyed by
`(geography_type, geoid)`. Adding a county adds rows, not tables.

**Demographics are long-format.** `demo.observation` is one row per geography, variable and
vintage, with estimate and margin of error. New variables need no migration.

**Provenance is enforced by foreign key.** Every data row references `meta.ingestion_run`, which
references `meta.dataset` and `meta.data_source`. A row cannot exist without a recorded source.

**The registry is code.** `data/registry/sources.yaml` is loaded into the database; documentation,
API and interface all read the same registry.

**SQL is written by hand** with psycopg. The analytical queries are spatial and are clearer as SQL
than through an ORM. SQLAlchemy is used only by Alembic.

**MapLibre instead of Mapbox GL.** The master instructions recommend Mapbox. MapLibre renders the
same style specification, needs no access token for development, and can load Mapbox-hosted styles
and tiles if a Mapbox account is added later. The basemap is one environment variable.

**ACS from summary files, not the API.** `api.census.gov` rejects requests without a key. The
table-based summary files need none and are national.

**OSM from Geofabrik extracts, not Overpass.** Public Overpass servers were unreliable during
research and are not meant for bulk loads.

## Request flow: trade-area summary

1. The client posts a radius, polygon or geography id.
2. The API resolves it to a polygon (geodesic buffer for a radius).
3. PostGIS intersects the polygon with block groups and returns each overlap share.
4. Python apportions count variables, combines margins of error and derives ratios and the
   interpolated median income.
5. PostGIS counts establishments by category and summarizes parcels inside the polygon.
6. The response carries `is_estimate`, the method, a confidence level and the source datasets.

## Scaling path

| Concern | Now | Next |
| --- | --- | --- |
| Map layers | GeoJSON from the API; parcels only for the viewport at zoom 15+ | Vector tiles (`ST_AsMVT` or PMTiles) before a second county |
| Ingestion | Manual CLI | Celery workers and a schedule per dataset cadence |
| Caching | None | Redis for trade-area results keyed by geometry hash |
| Analytics at scale | PostgreSQL | ClickHouse for visit-level mobility data, once licensed |
| Hosting | Docker Compose | AWS: RDS PostgreSQL, ECS services, S3 for raw files, CloudFront |
| Auth | None | OIDC provider, role-based access, per-tenant saved research |

Redis, Celery, ClickHouse and AWS are deliberately absent until a workload needs them.

## Security position

The scaffold has no authentication and is for local use only. The compose file binds ports to
127.0.0.1. Before any shared deployment: add authentication, replace the development database
password, restrict CORS to the deployed origin, and add rate limiting on the trade-area endpoint.
