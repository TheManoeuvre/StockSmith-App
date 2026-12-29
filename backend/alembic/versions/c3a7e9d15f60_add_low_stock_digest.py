"""add weekly low stock digest settings

On by default, Friday 09:00, for existing installs as well as new ones. It sends nothing
when nothing is low.

Revision ID: c3a7e9d15f60
Revises: b8e4f02d5a37
Create Date: 2026-12-29 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3a7e9d15f60"
down_revision: Union[str, Sequence[str], None] = "b8e4f02d5a37"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "notification_settings",
        sa.Column("low_stock_digest_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "notification_settings",
        sa.Column("low_stock_digest_day_of_week", sa.Integer(), nullable=False, server_default="4"),
    )
    op.add_column(
        "notification_settings",
        sa.Column("low_stock_digest_hour_local", sa.Integer(), nullable=False, server_default="9"),
    )
    op.add_column(
        "notification_settings",
        sa.Column("low_stock_digest_last_fired_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE category = 'low_stock_digest'")
    for column in ("enabled", "day_of_week", "hour_local", "last_fired_at"):
        op.drop_column("notification_settings", f"low_stock_digest_{column}")
