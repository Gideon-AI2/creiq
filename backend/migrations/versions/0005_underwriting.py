"""Persist validated underwriting deals.

Revision ID: 0005
Revises: 0004
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


UPGRADE = """
CREATE SCHEMA underwriting;
CREATE TABLE underwriting.deal (
    deal_id bigserial PRIMARY KEY,
    name text NOT NULL,
    parcel_id bigint REFERENCES property.parcel(parcel_id) ON DELETE SET NULL,
    inputs jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX underwriting_deal_updated_ix ON underwriting.deal (updated_at DESC, deal_id DESC);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP SCHEMA underwriting CASCADE")
