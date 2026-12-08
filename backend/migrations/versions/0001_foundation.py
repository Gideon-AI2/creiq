"""Foundation schema: provenance, geography, property, business, demographics.

Revision ID: 0001
Revises:
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

META = """
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA meta;
CREATE SCHEMA geo;
CREATE SCHEMA property;
CREATE SCHEMA business;
CREATE SCHEMA demo;

CREATE TABLE meta.data_source (
    data_source_id       serial PRIMARY KEY,
    source_key           text NOT NULL UNIQUE,
    name                 text NOT NULL,
    publisher            text NOT NULL,
    homepage_url         text,
    access_class         text NOT NULL CHECK (access_class IN ('public', 'licensed', 'proprietary')),
    license_name         text NOT NULL,
    license_url          text,
    license_restrictions text NOT NULL,
    license_verified     boolean NOT NULL DEFAULT false,
    notes                text,
    updated_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE meta.dataset (
    dataset_id           serial PRIMARY KEY,
    dataset_key          text NOT NULL UNIQUE,
    data_source_id       integer NOT NULL REFERENCES meta.data_source,
    name                 text NOT NULL,
    description          text,
    target_table         text,
    update_frequency     text,
    integration_status   text NOT NULL CHECK (integration_status IN ('integrated', 'planned')),
    quality_status       text NOT NULL DEFAULT 'unvalidated'
        CHECK (quality_status IN ('unvalidated', 'provisional', 'validated', 'deprecated')),
    quality_notes        text,
    updated_at           timestamptz NOT NULL DEFAULT now()
);

-- One row per load of a dataset for one coverage scope (e.g. county:24510).
CREATE TABLE meta.ingestion_run (
    ingestion_run_id     bigserial PRIMARY KEY,
    dataset_id           integer NOT NULL REFERENCES meta.dataset,
    coverage_key         text NOT NULL,
    geographic_coverage  text NOT NULL,
    vintage              text NOT NULL,
    effective_date       date,
    source_url           text NOT NULL,
    parameters           jsonb NOT NULL DEFAULT '{}'::jsonb,
    status               text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'succeeded', 'failed')),
    is_current           boolean NOT NULL DEFAULT false,
    row_count            integer,
    error                text,
    started_at           timestamptz NOT NULL DEFAULT now(),
    finished_at          timestamptz
);
CREATE UNIQUE INDEX ingestion_run_one_current
    ON meta.ingestion_run (dataset_id, coverage_key) WHERE is_current;

CREATE VIEW meta.dataset_status AS
SELECT d.dataset_key, d.name AS dataset_name, d.description, d.target_table, d.update_frequency,
       d.integration_status, d.quality_status, d.quality_notes,
       s.source_key, s.name AS source_name, s.publisher, s.homepage_url, s.access_class,
       s.license_name, s.license_url, s.license_restrictions, s.license_verified,
       r.ingestion_run_id, r.coverage_key, r.geographic_coverage, r.vintage, r.effective_date,
       r.source_url, r.row_count, r.finished_at AS ingested_at
FROM meta.dataset d
JOIN meta.data_source s USING (data_source_id)
LEFT JOIN meta.ingestion_run r ON r.dataset_id = d.dataset_id AND r.is_current;
"""

GEO = """
CREATE TABLE geo.geography_type (
    geography_type text PRIMARY KEY,
    name           text NOT NULL,
    sort_order     integer NOT NULL
);
INSERT INTO geo.geography_type VALUES
    ('county', 'County', 10),
    ('zcta', 'ZIP Code Tabulation Area', 20),
    ('neighborhood', 'Neighborhood', 30),
    ('tract', 'Census Tract', 40),
    ('block_group', 'Census Block Group', 50);

-- Every boundary, national in scope. geoid is the Census GEOID where one exists, otherwise
-- '<county geoid>-<type>-<slug>' for locally defined areas.
CREATE TABLE geo.geography (
    geography_id     bigserial PRIMARY KEY,
    geography_type   text NOT NULL REFERENCES geo.geography_type,
    geoid            text NOT NULL,
    name             text NOT NULL,
    state_fips       char(2) NOT NULL,
    county_geoid     char(5),
    vintage          text NOT NULL,
    land_area_sqm    double precision,
    water_area_sqm   double precision,
    geom             geometry(MultiPolygon, 4326) NOT NULL,
    centroid         geometry(Point, 4326) NOT NULL,
    ingestion_run_id bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (geography_type, geoid)
);
CREATE INDEX geography_geom_gix ON geo.geography USING gist (geom);
CREATE INDEX geography_type_county_ix ON geo.geography (geography_type, county_geoid);
CREATE INDEX geography_name_trgm ON geo.geography USING gin (name gin_trgm_ops);
"""

PROPERTY = """
CREATE TABLE property.parcel (
    parcel_id               bigserial PRIMARY KEY,
    jurisdiction_geoid      char(5) NOT NULL,
    source_parcel_id        text NOT NULL,
    address                 text,
    zip_code                text,
    neighborhood_name       text,
    use_group               text,
    zoning_code             text,
    year_built              integer,
    structure_area_sqft     double precision,
    dwelling_units          integer,
    assessed_land_value     double precision,
    assessed_improvement_value double precision,
    last_sale_date          date,
    last_sale_price         double precision,
    is_vacant_lot           boolean,
    is_vacant_building      boolean,
    lot_area_sqm            double precision NOT NULL,
    geom                    geometry(MultiPolygon, 4326) NOT NULL,
    centroid                geometry(Point, 4326) NOT NULL,
    ingestion_run_id        bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (jurisdiction_geoid, source_parcel_id)
);
CREATE INDEX parcel_geom_gix ON property.parcel USING gist (geom);
CREATE INDEX parcel_centroid_gix ON property.parcel USING gist (centroid);
CREATE INDEX parcel_address_trgm ON property.parcel USING gin (address gin_trgm_ops);

CREATE TABLE property.zoning_district (
    zoning_district_id  bigserial PRIMARY KEY,
    jurisdiction_geoid  char(5) NOT NULL,
    source_record_id    text NOT NULL,
    zone_code           text NOT NULL,
    overlay             text,
    reference_url       text,
    geom                geometry(MultiPolygon, 4326) NOT NULL,
    ingestion_run_id    bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (jurisdiction_geoid, source_record_id)
);
CREATE INDEX zoning_district_geom_gix ON property.zoning_district USING gist (geom);
"""

BUSINESS = """
CREATE TABLE business.category (
    category_key  text PRIMARY KEY,
    name          text NOT NULL,
    parent_key    text REFERENCES business.category,
    sort_order    integer NOT NULL
);

CREATE TABLE business.establishment (
    establishment_id  bigserial PRIMARY KEY,
    source_key        text NOT NULL REFERENCES meta.data_source (source_key),
    source_record_id  text NOT NULL,
    name              text,
    brand             text,
    brand_wikidata    text,
    category_key      text NOT NULL REFERENCES business.category,
    source_category   text NOT NULL,
    address           text,
    postcode          text,
    geom              geometry(Point, 4326) NOT NULL,
    ingestion_run_id  bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (source_key, source_record_id)
);
CREATE INDEX establishment_geom_gix ON business.establishment USING gist (geom);
CREATE INDEX establishment_category_ix ON business.establishment (category_key);
CREATE INDEX establishment_name_trgm ON business.establishment USING gin (name gin_trgm_ops);
"""

DEMO = """
-- aggregation: 'sum' variables are counts that can be added and apportioned across areas;
-- 'median' variables are published medians that are only valid for the geography they were
-- published for and are never apportioned.
CREATE TABLE demo.variable (
    variable_id    serial PRIMARY KEY,
    variable_key   text NOT NULL UNIQUE,
    label          text NOT NULL,
    unit           text NOT NULL CHECK (unit IN ('count', 'usd', 'years')),
    aggregation    text NOT NULL CHECK (aggregation IN ('sum', 'median')),
    dataset_id     integer NOT NULL REFERENCES meta.dataset,
    source_table   text NOT NULL,
    source_column  text NOT NULL,
    universe       text
);

CREATE TABLE demo.observation (
    geography_id     bigint NOT NULL REFERENCES geo.geography ON DELETE CASCADE,
    variable_id      integer NOT NULL REFERENCES demo.variable,
    vintage          text NOT NULL,
    estimate         double precision,
    moe              double precision,
    ingestion_run_id bigint NOT NULL REFERENCES meta.ingestion_run,
    PRIMARY KEY (geography_id, variable_id, vintage)
);
CREATE INDEX observation_variable_ix ON demo.observation (variable_id, vintage);
"""


def upgrade() -> None:
    for block in (META, GEO, PROPERTY, BUSINESS, DEMO):
        op.execute(block)


def downgrade() -> None:
    op.execute("DROP SCHEMA demo, business, property, geo, meta CASCADE")
