"""merge personalisation and location top-ups

Revision ID: dc2f54ef67ee
Revises: a1d5e8f30c27, b5d1f8a2c7e6
Create Date: 2026-12-27 22:38:15.309655

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'dc2f54ef67ee'
down_revision: Union[str, Sequence[str], None] = ('a1d5e8f30c27', 'b5d1f8a2c7e6')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
