"""replace products.made_to_order with a personalisation setting

"Made to order" becomes personalisation = "required". Order lines gain `personalised`
(true where the marketplace sent buyer text) and `custom_qty`, the allocated-but-unshipped
units that were built or personalised for that line and so can never be sold to anyone else.

Revision ID: a1d5e8f30c27
Revises: b7e2c9d41f65
Create Date: 2026-12-27 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1d5e8f30c27"
down_revision: Union[str, Sequence[str], None] = "b7e2c9d41f65"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "products", sa.Column("personalisation", sa.String(length=8), server_default="none", nullable=False)
    )
    products = sa.table("products", sa.column("made_to_order", sa.Boolean()), sa.column("personalisation", sa.String()))
    op.execute(products.update().where(products.c.made_to_order == sa.true()).values(personalisation="required"))
    with op.batch_alter_table("products") as batch:
        batch.drop_column("made_to_order")

    op.add_column("order_lines", sa.Column("personalised", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("order_lines", sa.Column("custom_qty", sa.Integer(), server_default="0", nullable=False))
    lines = sa.table("order_lines", sa.column("personalised", sa.Boolean()), sa.column("variation_text", sa.String()))
    op.execute(lines.update().where(lines.c.variation_text.is_not(None)).values(personalised=sa.true()))


def downgrade() -> None:
    op.add_column("products", sa.Column("made_to_order", sa.Boolean(), server_default=sa.false(), nullable=False))
    products = sa.table("products", sa.column("made_to_order", sa.Boolean()), sa.column("personalisation", sa.String()))
    op.execute(products.update().where(products.c.personalisation == "required").values(made_to_order=sa.true()))
    with op.batch_alter_table("products") as batch:
        batch.drop_column("personalisation")
    with op.batch_alter_table("order_lines") as batch:
        batch.drop_column("custom_qty")
        batch.drop_column("personalised")
