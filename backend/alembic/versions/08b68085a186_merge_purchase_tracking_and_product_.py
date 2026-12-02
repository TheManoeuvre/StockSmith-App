"""merge purchase tracking and product default location

Revision ID: 08b68085a186
Revises: f1c7a3d9b2e6, f7a2c9d14e60
Create Date: 2026-12-02 21:39:27.785074

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '08b68085a186'
down_revision: Union[str, Sequence[str], None] = ('f1c7a3d9b2e6', 'f7a2c9d14e60')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
