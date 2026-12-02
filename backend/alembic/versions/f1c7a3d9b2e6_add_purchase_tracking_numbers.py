"""Tracking numbers on purchase orders, and which one a delivery arrived under

A supplier that splits an order across parcels sends a tracking number for each, and until
now there was nowhere to keep them. purchase_tracking_numbers holds them (many per order),
and material_purchase_receipts.tracking_number_id lets a recorded delivery say which parcel
it was. Whether a parcel has arrived is derived from that link, not stored.

Nullable and SET NULL on the receipt side: existing deliveries stay untracked, and nothing
done to a tracking number can ever remove stock history.

Revision ID: f1c7a3d9b2e6
Revises: e5b1c8d2a904
Create Date: 2026-12-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f1c7a3d9b2e6"
down_revision: Union[str, Sequence[str], None] = "e5b1c8d2a904"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "purchase_tracking_numbers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purchase_id", sa.Integer(), sa.ForeignKey("purchases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tracking_number", sa.String(), nullable=False),
        sa.Column("carrier", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("purchase_id", "tracking_number", name="uq_purchase_tracking_numbers_purchase_number"),
    )
    op.create_index("ix_purchase_tracking_numbers_purchase", "purchase_tracking_numbers", ["purchase_id"])
    with op.batch_alter_table("material_purchase_receipts") as batch:
        batch.add_column(sa.Column("tracking_number_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_material_purchase_receipts_tracking_number",
            "purchase_tracking_numbers",
            ["tracking_number_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("material_purchase_receipts") as batch:
        batch.drop_constraint("fk_material_purchase_receipts_tracking_number", type_="foreignkey")
        batch.drop_column("tracking_number_id")
    op.drop_table("purchase_tracking_numbers")
