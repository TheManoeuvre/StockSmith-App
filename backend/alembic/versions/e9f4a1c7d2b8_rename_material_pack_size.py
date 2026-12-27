"""rename materials.typical_reorder_qty to pack_size

The column was always used as a pack size: purchase quantities step by it and order
suggestions round up to it. Values are kept.

Revision ID: e9f4a1c7d2b8
Revises: b7e2c9d41f65
Create Date: 2026-12-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e9f4a1c7d2b8'
down_revision: Union[str, Sequence[str], None] = 'b7e2c9d41f65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('materials') as batch:
        batch.alter_column('typical_reorder_qty', new_column_name='pack_size')


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('materials') as batch:
        batch.alter_column('pack_size', new_column_name='typical_reorder_qty')
