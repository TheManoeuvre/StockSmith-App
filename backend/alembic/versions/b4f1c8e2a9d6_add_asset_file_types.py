"""user-defined asset file types

Revision ID: b4f1c8e2a9d6
Revises: c3a7e9d15f60
Create Date: 2026-12-29

Replaces the fixed STEP / 3MF / GCODE asset types with rows the user manages. Every install gets
"Images" and "Assembly guides". An old type only becomes a row if files were stored under it, so
nothing uploaded is lost and an install that never used them isn't given three empty sections.
Files stay where they are on disk: each asset keeps its own path.
"""

from alembic import op
import sqlalchemy as sa

revision = "b4f1c8e2a9d6"
down_revision = "c3a7e9d15f60"
branch_labels = None
depends_on = None

# old asset_type value -> the file type its rows move to
_LEGACY = {"step": "STEP files", "threemf": "3MF files", "gcode": "GCODE files"}


def upgrade() -> None:
    types = op.create_table(
        "asset_file_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False, unique=True),
        sa.Column("is_images", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("on_by_default", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "product_file_types",
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "file_type_id",
            sa.Integer(),
            sa.ForeignKey("asset_file_types.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("shown", sa.Boolean(), nullable=False),
    )
    with op.batch_alter_table("product_assets") as batch:
        batch.add_column(sa.Column("file_type_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_product_assets_file_type_id",
            "asset_file_types",
            ["file_type_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    op.bulk_insert(
        types,
        [
            {"name": "Images", "is_images": True, "on_by_default": True},
            {"name": "Assembly guides", "is_images": False, "on_by_default": True},
        ],
    )

    bind = op.get_bind()
    for old, name in _LEGACY.items():
        params = {"old": old, "name": name}
        used = bind.execute(sa.text("SELECT 1 FROM product_assets WHERE asset_type = :old LIMIT 1"), params).first()
        if used is None:
            continue
        bind.execute(types.insert().values(name=name, is_images=False, on_by_default=False))
        # Recorded per product too, so the section survives its last file being removed.
        bind.execute(
            sa.text(
                "INSERT INTO product_file_types (product_id, file_type_id, shown) "
                "SELECT DISTINCT a.product_id, t.id, 1 FROM product_assets a, asset_file_types t "
                "WHERE a.asset_type = :old AND t.name = :name"
            ),
            params,
        )
        bind.execute(
            sa.text(
                "UPDATE product_assets SET asset_type = 'file', "
                "file_type_id = (SELECT id FROM asset_file_types WHERE name = :name) "
                "WHERE asset_type = :old"
            ),
            params,
        )


def downgrade() -> None:
    bind = op.get_bind()
    for old, name in _LEGACY.items():
        bind.execute(
            sa.text(
                "UPDATE product_assets SET asset_type = :old "
                "WHERE file_type_id = (SELECT id FROM asset_file_types WHERE name = :name)"
            ),
            {"old": old, "name": name},
        )
    # The old schema has nowhere to put any other type; their files stay on disk.
    bind.execute(sa.text("DELETE FROM product_assets WHERE asset_type = 'file'"))
    with op.batch_alter_table("product_assets") as batch:
        batch.drop_constraint("fk_product_assets_file_type_id", type_="foreignkey")
        batch.drop_column("file_type_id")
    op.drop_table("product_file_types")
    op.drop_table("asset_file_types")
