"""add pick runs

Revision ID: b8e4f02d5a37
Revises: a7d3e91c4f26
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "b8e4f02d5a37"
down_revision = "a7d3e91c4f26"
branch_labels = None
depends_on = None


def _fk(name: str, table: str, ondelete: str, **kw) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), **kw)


def upgrade() -> None:
    op.create_table(
        "pick_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "pick_run_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("run_id", "pick_runs", "CASCADE", nullable=False),
        _fk("order_id", "orders", "CASCADE", nullable=False),
        sa.UniqueConstraint("run_id", "order_id", name="uq_pick_run_orders_run_order"),
    )
    op.create_index("ix_pick_run_orders_run_id", "pick_run_orders", ["run_id"])
    op.create_index("ix_pick_run_orders_order_id", "pick_run_orders", ["order_id"])
    op.create_table(
        "pick_run_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("run_id", "pick_runs", "CASCADE", nullable=False),
        _fk("material_id", "materials", "CASCADE", nullable=True),
        _fk("product_id", "products", "CASCADE", nullable=True),
        _fk("variant_id", "product_variants", "CASCADE", nullable=True),
        _fk("location_id", "locations", "SET NULL", nullable=True),
        sa.Column("qty", sa.Numeric(14, 4), nullable=False),
        sa.Column(
            "state",
            sa.Enum("to_pick", "picked", "not_found", "already", name="pick_line_state", native_enum=False),
            nullable=False,
        ),
        sa.Column("orders", sa.JSON(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        _fk("split_from_id", "pick_run_lines", "CASCADE", nullable=True),
    )
    op.create_index("ix_pick_run_lines_run_id", "pick_run_lines", ["run_id"])


def downgrade() -> None:
    op.drop_table("pick_run_lines")
    op.drop_table("pick_run_orders")
    op.drop_table("pick_runs")
