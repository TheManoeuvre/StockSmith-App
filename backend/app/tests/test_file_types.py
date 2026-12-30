"""User-defined asset file types: which sections a product shows, and the guards that keep
files from being orphaned or hidden."""

import pytest
from fastapi import HTTPException

from app.models.asset import AssetType, ProductAsset
from app.models.product import Product
from app.routers import assets
from app.schemas.asset import FileTypeCreate, FileTypeUpdate, ProductFileTypeUpdate
from app.seed import ensure_seed_data


async def _product(session) -> int:
    await ensure_seed_data(session)
    product = Product(name="Widget")
    session.add(product)
    await session.commit()
    return product.id


async def _shown(session, product_id) -> list[str]:
    return [t.name for t in await assets.list_product_file_types(product_id, session) if t.shown]


async def _add_type(session, name):
    return await assets.find_or_create_file_type(FileTypeCreate(name=name), session)


async def test_products_start_with_images_and_assembly_guides(session):
    product_id = await _product(session)
    assert await _shown(session, product_id) == ["Images", "Assembly guides"]


async def test_a_new_type_is_added_per_product(session):
    product_id = await _product(session)
    patterns = await _add_type(session, " Patterns ")
    assert patterns.name == "Patterns"
    assert "Patterns" not in await _shown(session, product_id)

    await assets.set_product_file_type(product_id, patterns.id, ProductFileTypeUpdate(shown=True), session)
    assert "Patterns" in await _shown(session, product_id)


async def test_names_match_without_regard_to_case(session):
    await _product(session)
    first = await _add_type(session, "Recipes")
    assert (await _add_type(session, "recipes")).id == first.id


async def test_a_default_type_can_be_taken_off_one_product(session):
    product_id = await _product(session)
    other_id = await _product(session)
    guides = await _add_type(session, "Assembly guides")

    await assets.set_product_file_type(product_id, guides.id, ProductFileTypeUpdate(shown=False), session)

    assert await _shown(session, product_id) == ["Images"]
    assert await _shown(session, other_id) == ["Images", "Assembly guides"]


async def test_files_keep_their_section_and_their_type(session):
    product_id = await _product(session)
    patterns = await _add_type(session, "Patterns")
    session.add(
        ProductAsset(
            product_id=product_id,
            asset_type=AssetType.file,
            file_type_id=patterns.id,
            file_path="p/a.pdf",
            original_filename="a.pdf",
        )
    )
    await session.commit()

    assert "Patterns" in await _shown(session, product_id)
    with pytest.raises(HTTPException) as hide:
        await assets.set_product_file_type(product_id, patterns.id, ProductFileTypeUpdate(shown=False), session)
    assert hide.value.status_code == 409
    with pytest.raises(HTTPException) as delete:
        await assets.delete_file_type(patterns.id, session)
    assert delete.value.status_code == 409


async def test_images_is_fixed(session):
    await _product(session)
    images = (await assets.list_file_types(session))[0]
    assert images.is_images
    with pytest.raises(HTTPException):
        await assets.delete_file_type(images.id, session)
    with pytest.raises(HTTPException):
        await assets.update_file_type(images.id, FileTypeUpdate(name="Photos"), session)


async def test_rename_refuses_a_taken_name_and_unused_types_delete(session):
    await _product(session)
    patterns = await _add_type(session, "Patterns")
    with pytest.raises(HTTPException):
        await assets.update_file_type(patterns.id, FileTypeUpdate(name="assembly guides"), session)
    await assets.delete_file_type(patterns.id, session)
    assert "Patterns" not in [t.name for t in await assets.list_file_types(session)]
