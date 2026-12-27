from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db, require_auth
from app.models.build import Build
from app.models.order import OrderLine
from app.schemas.build import BuildCreate, BuildRead
from app.services import order_line_build
from app.services.builds import create_build

router = APIRouter(prefix="/builds", tags=["builds"], dependencies=[Depends(require_auth)])


@router.post("", response_model=BuildRead, status_code=status.HTTP_201_CREATED)
async def record_build(payload: BuildCreate, session: AsyncSession = Depends(get_db)) -> Build:
    if payload.order_line_id is not None:
        line = await session.get(OrderLine, payload.order_line_id)
        if line is None or (line.product_id, line.variant_id) != (payload.product_id, payload.variant_id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That order line is for a different item")
        build = await order_line_build.build_and_allocate(
            session,
            line,
            payload.qty_built,
            payload.qty_failed,
            payload.notes,
            failed_consumption=payload.failed_consumption,
            substitutions=payload.substitutions,
            failed_units=payload.failed_units,
        )
        if build is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Must record at least one built or failed unit")
        return build
    return await create_build(
        session,
        payload.product_id,
        payload.variant_id,
        payload.qty_built,
        payload.notes,
        qty_failed=payload.qty_failed,
        failed_consumption=payload.failed_consumption,
        failed_units=payload.failed_units,
        substitutions=payload.substitutions,
    )
