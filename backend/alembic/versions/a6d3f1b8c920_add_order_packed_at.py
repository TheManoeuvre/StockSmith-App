"""An order can be marked packed

Revision ID: a6d3f1b8c920
Revises: b4f1c8e2a9d6
Create Date: 2027-01-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a6d3f1b8c920"
down_revision: Union[str, Sequence[str], None] = "b4f1c8e2a9d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.add_column(sa.Column("packed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("packed_at")
