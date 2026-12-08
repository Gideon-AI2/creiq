"""Designated areas, community associations and county economy data.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE SCHEMA civic;
CREATE SCHEMA econ;

CREATE TABLE geo.designated_area (
    designated_area_id bigserial PRIMARY KEY,
    program            text NOT NULL,
    source_record_id   text NOT NULL,
    name               text NOT NULL,
    state_fips         char(2) NOT NULL,
    county_geoid       char(5),
    designated_on      date,
    expires_on         date,
    attributes         jsonb NOT NULL DEFAULT '{}'::jsonb,
    reference_url      text,
    geom               geometry(MultiPolygon, 4326) NOT NULL,
    ingestion_run_id   bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (program, source_record_id)
);
CREATE INDEX designated_area_geom_gix ON geo.designated_area USING gist (geom);
CREATE INDEX designated_area_program_ix ON geo.designated_area (program);

CREATE TABLE civic.community_association (
    community_association_id bigserial PRIMARY KEY,
    source_record_id         text NOT NULL UNIQUE,
    name                     text NOT NULL,
    address                  text,
    city                     text,
    state                    text,
    zip                      text,
    website                  text,
    council_districts        text[] NOT NULL DEFAULT '{}',
    community_category       text,
    community_subcategory    text,
    boundary_description     text,
    source_last_update       date,
    ingestion_run_id         bigint NOT NULL REFERENCES meta.ingestion_run
);
CREATE INDEX community_association_districts_gin
    ON civic.community_association USING gin (council_districts);
CREATE INDEX community_association_name_trgm
    ON civic.community_association USING gin (name gin_trgm_ops);

CREATE TABLE econ.qcew (
    area_fips                    char(5) NOT NULL,
    year                         integer NOT NULL,
    qtr                          integer NOT NULL CHECK (qtr BETWEEN 1 AND 4),
    own_code                     text NOT NULL,
    industry_code                text NOT NULL,
    agglvl_code                  text NOT NULL,
    size_code                    text NOT NULL,
    disclosure_code              text,
    establishments               integer,
    month1_emplvl                integer,
    month2_emplvl                integer,
    month3_emplvl                integer,
    total_qtrly_wages             bigint,
    avg_wkly_wage                integer,
    lq_month3_emplvl             numeric,
    oty_month3_emplvl_pct_chg    numeric,
    ingestion_run_id             bigint NOT NULL REFERENCES meta.ingestion_run,
    PRIMARY KEY (area_fips, year, qtr, own_code, industry_code, size_code)
);

CREATE TABLE econ.qcew_industry_title (
    industry_code    text PRIMARY KEY,
    title            text NOT NULL,
    ingestion_run_id bigint NOT NULL REFERENCES meta.ingestion_run
);

CREATE TABLE econ.laus (
    area_fips        char(5) NOT NULL,
    year             integer NOT NULL,
    month            integer NOT NULL CHECK (month BETWEEN 1 AND 12),
    measure          text NOT NULL CHECK (
        measure IN ('unemployment_rate', 'unemployment', 'employment', 'labor_force')
    ),
    value            numeric,
    preliminary      boolean NOT NULL,
    ingestion_run_id bigint NOT NULL REFERENCES meta.ingestion_run,
    PRIMARY KEY (area_fips, year, month, measure)
);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP SCHEMA econ, civic CASCADE; DROP TABLE geo.designated_area")
