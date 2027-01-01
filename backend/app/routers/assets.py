from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db, require_auth
from app.models.asset import AssetFileType, AssetType, ProductAsset, ProductFileType
from app.models.product import Product
from app.schemas.asset import (
    AssetRead,
    AssetUpdate,
    FileTypeCreate,
    FileTypeRead,
    FileTypeUpdate,
    ProductFileTypeRead,
    ProductFileTypeUpdate,
)
from app.services.file_storage import (
    delete_asset_file,
    file_type_subfolder,
    image_dimensions,
    resolve_asset_path,
    save_upload,
    thumbnail_path_for,
)
from app.services.url_import import fetch_image_bytes


class ImportUrlRequest(BaseModel):
    url: str


router = APIRouter(tags=["assets"], dependencies=[Depends(require_auth)])


async def _file_counts(session: AsyncSession, product_id: int | None = None) -> dict[int, int]:
    """Files per type id, across every product or just one. Images are the listing_image assets,
    which don't carry a type id; the main image belongs to the Details tab and isn't counted."""
    query = (
        select(ProductAsset.asset_type, ProductAsset.file_type_id, func.count())
        .where(ProductAsset.asset_type != AssetType.main_image)
        .group_by(ProductAsset.asset_type, ProductAsset.file_type_id)
    )
    if product_id is not None:
        query = query.where(ProductAsset.product_id == product_id)
    images_id = (
        await session.execute(select(AssetFileType.id).where(AssetFileType.is_images))
    ).scalar_one_or_none()
    return {
        (images_id if asset_type == AssetType.listing_image else type_id): count
        for asset_type, type_id, count in await session.execute(query)
    }


async def _file_types(session: AsyncSession) -> list[AssetFileType]:
    """Images first, then the user's own A-Z."""
    query = select(AssetFileType).order_by(AssetFileType.is_images.desc(), func.lower(AssetFileType.name))
    return list((await session.execute(query)).scalars())


async def _find_file_type(session: AsyncSession, name: str) -> AssetFileType | None:
    query = select(AssetFileType).where(func.lower(AssetFileType.name) == name.lower()).limit(1)
    return (await session.execute(query)).scalars().first()


async def _get_file_type(session: AsyncSession, file_type_id: int) -> AssetFileType:
    file_type = await session.get(AssetFileType, file_type_id)
    if file_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="File type not found.")
    return file_type


def _cleaned_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Name cannot be empty.")
    return cleaned


def _read(file_type: AssetFileType, counts: dict[int, int]) -> FileTypeRead:
    read = FileTypeRead.model_validate(file_type)
    read.usage_count = counts.get(file_type.id, 0)
    return read


@router.get("/file-types", response_model=list[FileTypeRead])
async def list_file_types(session: AsyncSession = Depends(get_db)) -> list[FileTypeRead]:
    counts = await _file_counts(session)
    return [_read(row, counts) for row in await _file_types(session)]


@router.post("/file-types/find-or-create", response_model=FileTypeRead)
async def find_or_create_file_type(payload: FileTypeCreate, session: AsyncSession = Depends(get_db)) -> FileTypeRead:
    name = _cleaned_name(payload.name)
    file_type = await _find_file_type(session, name)
    if file_type is None:
        file_type = AssetFileType(name=name)
        session.add(file_type)
        await session.commit()
        await session.refresh(file_type)
    return _read(file_type, await _file_counts(session))


@router.patch("/file-types/{file_type_id}", response_model=FileTypeRead)
async def update_file_type(
    file_type_id: int, payload: FileTypeUpdate, session: AsyncSession = Depends(get_db)
) -> FileTypeRead:
    file_type = await _get_file_type(session, file_type_id)
    if payload.name is not None and (name := _cleaned_name(payload.name)) != file_type.name:
        if file_type.is_images:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="Images is built in and can't be renamed.")
        clash = await _find_file_type(session, name)
        if clash is not None and clash.id != file_type.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f'Another file type is already called "{name}".')
        file_type.name = name
    if payload.on_by_default is not None:
        file_type.on_by_default = payload.on_by_default
    await session.commit()
    await session.refresh(file_type)
    return _read(file_type, await _file_counts(session))


@router.delete("/file-types/{file_type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file_type(file_type_id: int, session: AsyncSession = Depends(get_db)) -> None:
    file_type = await _get_file_type(session, file_type_id)
    if file_type.is_images:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Images is built in and can't be deleted.")
    used = (await _file_counts(session)).get(file_type.id, 0)
    if used:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f'"{file_type.name}" still holds {used} file{"" if used == 1 else "s"}. Remove them first.',
        )
    await session.delete(file_type)
    await session.commit()


async def _product_file_types(session: AsyncSession, product_id: int) -> list[ProductFileTypeRead]:
    chosen = {
        row.file_type_id: row.shown
        for row in (
            await session.execute(select(ProductFileType).where(ProductFileType.product_id == product_id))
        ).scalars()
    }
    counts = await _file_counts(session, product_id)
    return [
        ProductFileTypeRead(
            **_read(row, counts).model_dump(),
            # A section holding files is always shown, so nothing can be hidden from view.
            shown=counts.get(row.id, 0) > 0 or chosen.get(row.id, row.on_by_default),
        )
        for row in await _file_types(session)
    ]


@router.get("/products/{product_id}/file-types", response_model=list[ProductFileTypeRead])
async def list_product_file_types(
    product_id: int, session: AsyncSession = Depends(get_db)
) -> list[ProductFileTypeRead]:
    if await session.get(Product, product_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    return await _product_file_types(session, product_id)


@router.put("/products/{product_id}/file-types/{file_type_id}", response_model=list[ProductFileTypeRead])
async def set_product_file_type(
    product_id: int,
    file_type_id: int,
    payload: ProductFileTypeUpdate,
    session: AsyncSession = Depends(get_db),
) -> list[ProductFileTypeRead]:
    if await session.get(Product, product_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    file_type = await _get_file_type(session, file_type_id)
    if not payload.shown and (await _file_counts(session, product_id)).get(file_type.id, 0):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f'Remove the files in "{file_type.name}" first.')
    row = await session.get(ProductFileType, (product_id, file_type_id))
    if row is None:
        session.add(ProductFileType(product_id=product_id, file_type_id=file_type_id, shown=payload.shown))
    else:
        row.shown = payload.shown
    await session.commit()
    return await _product_file_types(session, product_id)


@router.get("/products/{product_id}/assets", response_model=list[AssetRead])
async def list_assets(product_id: int, session: AsyncSession = Depends(get_db)) -> list[ProductAsset]:
    result = await session.execute(
        select(ProductAsset).where(ProductAsset.product_id == product_id).order_by(ProductAsset.display_order)
    )
    return list(result.scalars())


@router.post("/products/{product_id}/assets", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
async def upload_asset(
    product_id: int,
    request: Request,
    asset_type: AssetType,
    original_filename: str,
    variant_id: int | None = None,
    display_order: int = 0,
    file_type_id: int | None = None,
    session: AsyncSession = Depends(get_db),
) -> ProductAsset:
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    subfolder = None
    if asset_type == AssetType.file:
        file_type = await session.get(AssetFileType, file_type_id) if file_type_id else None
        if file_type is None or file_type.is_images:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Choose which file type this is.")
        subfolder = file_type_subfolder(file_type.id, file_type.name)
    else:
        file_type_id = None

    data = await request.body()
    relative_path, filename_used = save_upload(
        product_id, product.name, asset_type, original_filename, data, subfolder
    )
    dimensions = image_dimensions(data)

    asset = ProductAsset(
        product_id=product_id,
        variant_id=variant_id,
        asset_type=asset_type,
        file_type_id=file_type_id,
        file_path=relative_path,
        original_filename=filename_used,
        width_px=dimensions[0] if dimensions else None,
        height_px=dimensions[1] if dimensions else None,
        display_order=display_order,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return asset


@router.post("/products/{product_id}/assets/import-url", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
async def import_asset_from_url(
    product_id: int,
    payload: ImportUrlRequest,
    asset_type: AssetType,
    variant_id: int | None = None,
    display_order: int = 0,
    session: AsyncSession = Depends(get_db),
) -> ProductAsset:
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    if asset_type == AssetType.file:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Only images can be imported from a link.")

    data, filename = await fetch_image_bytes(payload.url)
    relative_path, filename_used = save_upload(product_id, product.name, asset_type, filename, data)
    dimensions = image_dimensions(data)

    asset = ProductAsset(
        product_id=product_id,
        variant_id=variant_id,
        asset_type=asset_type,
        file_path=relative_path,
        original_filename=filename_used,
        width_px=dimensions[0] if dimensions else None,
        height_px=dimensions[1] if dimensions else None,
        display_order=display_order,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return asset


@router.patch("/assets/{asset_id}", response_model=AssetRead)
async def update_asset(asset_id: int, payload: AssetUpdate, session: AsyncSession = Depends(get_db)) -> ProductAsset:
    asset = await session.get(ProductAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(asset, field, value)
    await session.commit()
    await session.refresh(asset)
    return asset


@router.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset(asset_id: int, session: AsyncSession = Depends(get_db)) -> None:
    asset = await session.get(ProductAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    delete_asset_file(asset.file_path)
    await session.delete(asset)
    await session.commit()


@router.get("/assets/{asset_id}/download")
async def download_asset(asset_id: int, session: AsyncSession = Depends(get_db)) -> FileResponse:
    asset = await session.get(ProductAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    path = resolve_asset_path(asset.file_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset file missing on disk")
    return FileResponse(path, filename=asset.original_filename)


@router.get("/assets/{asset_id}/thumbnail")
async def download_asset_thumbnail(asset_id: int, session: AsyncSession = Depends(get_db)) -> FileResponse:
    asset = await session.get(ProductAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    path = resolve_asset_path(thumbnail_path_for(asset.file_path).as_posix())
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail missing on disk")
    return FileResponse(path, filename=f"thumb-{asset.original_filename}")
