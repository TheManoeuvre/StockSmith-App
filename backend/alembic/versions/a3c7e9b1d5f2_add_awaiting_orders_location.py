"""add locations.is_awaiting_orders

Revision ID: a3c7e9b1d5f2
Revises: f1b8d3a6c4e9
Create Date: 2026-12-27 00:00:02.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3c7e9b1d5f2'
down_revision: Union[str, Sequence[str], None] = 'f1b8d3a6c4e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('locations', sa.Column('is_awaiting_orders', sa.Boolean(), server_default='0', nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    # Not batch mode: rebuilding the table would lose its expression-based unique indexes.
    op.drop_column('locations', 'is_awaiting_orders')
