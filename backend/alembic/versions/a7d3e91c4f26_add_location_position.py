"""add location position (manual order)

Revision ID: a7d3e91c4f26
Revises: dc2f54ef67ee
Create Date: 2026-12-28

NULL means "not ordered by hand": those sort after the ordered ones, A-Z. Every existing location
starts NULL, so nothing changes until someone reorders.
"""

from alembic import op
import sqlalchemy as sa

revision = "a7d3e91c4f26"
down_revision = "dc2f54ef67ee"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("locations", sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("locations", "position")
