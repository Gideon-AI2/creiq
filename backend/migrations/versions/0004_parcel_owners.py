"""Add Baltimore parcel owner fields.

Revision ID: 0004
Revises: 0003
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE property.parcel
    ADD COLUMN owner_name text,
    ADD COLUMN owner_entity_name text,
    ADD COLUMN owner_type text,
    ADD COLUMN owner_mailing_address text;
CREATE INDEX parcel_owner_type_ix ON property.parcel (owner_type);
"""

DOWNGRADE = """
DROP INDEX property.parcel_owner_type_ix;
ALTER TABLE property.parcel
    DROP COLUMN owner_mailing_address,
    DROP COLUMN owner_type,
    DROP COLUMN owner_entity_name,
    DROP COLUMN owner_name;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
