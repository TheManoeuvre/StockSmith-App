import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, portable_enum


class AssetType(str, enum.Enum):
    main_image = "main_image"
    listing_image = "listing_image"
    # Any user-defined kind of file; which one is `ProductAsset.file_type_id`.
    file = "file"


class AssetFileType(Base):
    """A section on a product's Assets tab: "Images", "Assembly guides", "Patterns"…

    The one `is_images` row is built in. Its files are the `listing_image` assets, which the
    marketplace code reads, so it can't be renamed or deleted and no asset points at it. Every
    other row is the user's own and owns its assets through `file_type_id`.
    """

    __tablename__ = "asset_file_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    is_images: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    # Whether a product shows this section without having chosen it.
    on_by_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductFileType(Base):
    """One product's departure from `on_by_default`: a section added to it, or taken off it."""

    __tablename__ = "product_file_types"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    file_type_id: Mapped[int] = mapped_column(
        ForeignKey("asset_file_types.id", ondelete="CASCADE"), primary_key=True
    )
    shown: Mapped[bool] = mapped_column(Boolean, nullable=False)


class ProductAsset(Base):
    __tablename__ = "product_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=True
    )
    asset_type: Mapped[AssetType] = mapped_column(portable_enum(AssetType, name="asset_type"), nullable=False)
    # Set exactly when asset_type is `file`.
    file_type_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset_file_types.id", ondelete="RESTRICT"), nullable=True
    )
    file_path: Mapped[str] = mapped_column(String, nullable=False)
    original_filename: Mapped[str] = mapped_column(String, nullable=False)
    # Pixel dimensions for image asset types, read at upload/import time. Null for CAD/gcode
    # files and for image rows created before this was tracked (see
    # scripts/backfill_asset_dimensions.py).
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
