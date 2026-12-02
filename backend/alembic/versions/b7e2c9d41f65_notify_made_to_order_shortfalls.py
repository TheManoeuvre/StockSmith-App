"""notification_settings.notify_made_to_order_shortfalls

Made-to-order products carry no finished stock by design, so every order for one looked
"short on stock" to the order shortfall alerts. This opt-in flag lets the user choose to be
alerted for them anyway; it defaults to off.

Revision ID: b7e2c9d41f65
Revises: 08b68085a186
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b7e2c9d41f65'
down_revision: Union[str, Sequence[str], None] = '08b68085a186'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('notification_settings') as batch:
        batch.add_column(
            sa.Column('notify_made_to_order_shortfalls', sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table('notification_settings') as batch:
        batch.drop_column('notify_made_to_order_shortfalls')
