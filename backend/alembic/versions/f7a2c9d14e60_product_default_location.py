"""A default location for a product's variants

Revision ID: f7a2c9d14e60
Revises: e5b1c8d2a904
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7a2c9d14e60"
down_revision: Union[str, Sequence[str], None] = "e5b1c8d2a904"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("default_location_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_products_default_location", "locations", ["default_location_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("fk_products_default_location", type_="foreignkey")
        batch.drop_column("default_location_id")
