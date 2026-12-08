"""Per-parcel deed transfers and building permits.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Both tables key to property.parcel on (jurisdiction_geoid, source_parcel_id) without a foreign
# key: the sources keep history for parcels that have since been retired or re-platted.
# grantee/grantor are names of parties to a deed (public record, may be individuals) and are not
# served by the API.
UPGRADE = """
CREATE TABLE property.parcel_sale (
    parcel_sale_id      bigserial PRIMARY KEY,
    jurisdiction_geoid  char(5) NOT NULL,
    source_record_id    text NOT NULL,
    source_parcel_id    text NOT NULL,
    sale_number         integer,
    deed_date           date,
    price               double precision,
    conveyance_type     text,
    is_arms_length      boolean,
    grantee             text,
    grantor             text,
    deed_liber          text,
    deed_folio          text,
    ingestion_run_id    bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (jurisdiction_geoid, source_record_id)
);
CREATE INDEX parcel_sale_parcel_ix ON property.parcel_sale (jurisdiction_geoid, source_parcel_id, deed_date);
CREATE INDEX parcel_sale_date_ix ON property.parcel_sale (deed_date);
CREATE INDEX parcel_sale_deed_ix ON property.parcel_sale (deed_liber, deed_folio, deed_date);

CREATE TABLE property.permit (
    permit_id           bigserial PRIMARY KEY,
    jurisdiction_geoid  char(5) NOT NULL,
    source_record_id    text NOT NULL,
    source_parcel_id    text NOT NULL,
    case_number         text,
    case_type           text,
    permit_type         text,
    description         text,
    declared_cost       double precision,
    issued_date         date,
    expiration_date     date,
    existing_use        text,
    proposed_use        text,
    reference_url       text,
    ingestion_run_id    bigint NOT NULL REFERENCES meta.ingestion_run,
    UNIQUE (jurisdiction_geoid, source_record_id)
);
CREATE INDEX permit_parcel_ix ON property.permit (jurisdiction_geoid, source_parcel_id, issued_date);
CREATE INDEX permit_issued_ix ON property.permit (issued_date);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE property.permit, property.parcel_sale")
