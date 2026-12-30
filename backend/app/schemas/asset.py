from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.asset import AssetType


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    variant_id: int | None
    asset_type: AssetType
    file_type_id: int | None
    file_path: str
    original_filename: str
    width_px: int | None
    height_px: int | None
    display_order: int
    created_at: datetime


class AssetUpdate(BaseModel):
    display_order: int | None = None


class FileTypeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    is_images: bool
    on_by_default: bool
    # Files held across all products; a type with any can't be deleted.
    usage_count: int = 0


class ProductFileTypeRead(FileTypeRead):
    # Whether this product's Assets tab has the section. usage_count is this product's files.
    shown: bool


class FileTypeCreate(BaseModel):
    name: str = Field(max_length=60)


class FileTypeUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    on_by_default: bool | None = None


class ProductFileTypeUpdate(BaseModel):
    shown: bool
