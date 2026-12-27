"""add location limits and materials.can_split

Revision ID: f1b8d3a6c4e9
Revises: e9f4a1c7d2b8
Create Date: 2026-12-27 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1b8d3a6c4e9'
down_revision: Union[str, Sequence[str], None] = 'e9f4a1c7d2b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('materials', sa.Column('can_split', sa.Boolean(), server_default='1', nullable=False))
    op.create_table(
        'stock_limits',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('material_id', sa.Integer(), sa.ForeignKey('materials.id', ondelete='CASCADE'), nullable=True),
        sa.Column('product_id', sa.Integer(), sa.ForeignKey('products.id', ondelete='CASCADE'), nullable=True),
        sa.Column('variant_id', sa.Integer(), sa.ForeignKey('product_variants.id', ondelete='CASCADE'), nullable=True),
        sa.Column('max_qty', sa.Numeric(14, 4), nullable=False),
        sa.Column('top_up_at', sa.Numeric(14, 4), nullable=True),
        sa.Column(
            'source_location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True
        ),
        sa.CheckConstraint('max_qty > 0', name='ck_stock_limits_max_positive'),
        sa.CheckConstraint(
            '(material_id IS NOT NULL AND product_id IS NULL AND variant_id IS NULL)'
            ' OR (material_id IS NULL AND product_id IS NOT NULL)',
            name='ck_stock_limits_one_owner',
        ),
        sa.UniqueConstraint('location_id', 'material_id', name='uq_stock_limits_location_material'),
        sa.UniqueConstraint('location_id', 'product_id', 'variant_id', name='uq_stock_limits_location_variant'),
    )
    op.create_index('ix_stock_limits_location_id', 'stock_limits', ['location_id'])
    op.create_index('ix_stock_limits_material_id', 'stock_limits', ['material_id'])
    op.create_index('ix_stock_limits_product_id', 'stock_limits', ['product_id'])
    op.create_index(
        'uq_stock_limits_location_product',
        'stock_limits',
        ['location_id', 'product_id'],
        unique=True,
        sqlite_where=sa.text('variant_id IS NULL AND product_id IS NOT NULL'),
        postgresql_where=sa.text('variant_id IS NULL AND product_id IS NOT NULL'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('stock_limits')
    with op.batch_alter_table('materials') as batch:
        batch.drop_column('can_split')
