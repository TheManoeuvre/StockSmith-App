"""add top_up_skips

Revision ID: b5d1f8a2c7e6
Revises: a3c7e9b1d5f2
Create Date: 2026-12-27 00:00:03.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b5d1f8a2c7e6'
down_revision: Union[str, Sequence[str], None] = 'a3c7e9b1d5f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'top_up_skips',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('material_id', sa.Integer(), sa.ForeignKey('materials.id', ondelete='CASCADE'), nullable=True),
        sa.Column('product_id', sa.Integer(), sa.ForeignKey('products.id', ondelete='CASCADE'), nullable=True),
        sa.Column('variant_id', sa.Integer(), sa.ForeignKey('product_variants.id', ondelete='CASCADE'), nullable=True),
        sa.Column('skipped_on', sa.Date(), nullable=False),
        sa.Column('remind', sa.Boolean(), nullable=False),
        sa.Column('qty', sa.Numeric(14, 4), nullable=False),
        sa.Column('source_was_low', sa.Boolean(), nullable=False),
    )
    op.create_index('ix_top_up_skips_location_id', 'top_up_skips', ['location_id'])
    op.create_index('ix_top_up_skips_material_id', 'top_up_skips', ['material_id'])
    op.create_index('ix_top_up_skips_product_id', 'top_up_skips', ['product_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('top_up_skips')
    op.execute("DELETE FROM notifications WHERE category = 'top_ups_due'")
    op.execute("DELETE FROM notification_type_settings WHERE alert_type = 'top_ups_due'")
