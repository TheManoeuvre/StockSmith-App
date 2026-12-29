from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db, require_auth
from app.schemas.pick_run import PickReadinessRead, PickRequest, PickRunCreate, PickRunRead, PickRunSummary
from app.services import pick_runs

router = APIRouter(prefix="/pick-runs", tags=["picking"], dependencies=[Depends(require_auth)])


@router.get("", response_model=list[PickRunSummary])
async def list_open_runs(session: AsyncSession = Depends(get_db)) -> list[dict]:
    return await pick_runs.open_runs(session)


@router.get("/ready", response_model=PickReadinessRead)
async def ready_orders(session: AsyncSession = Depends(get_db)) -> PickReadinessRead:
    result = await pick_runs.readiness(session)
    return PickReadinessRead(ready=result.ready, excluded=result.excluded)


@router.post("", response_model=PickRunRead, status_code=status.HTTP_201_CREATED)
async def create_run(payload: PickRunCreate, session: AsyncSession = Depends(get_db)) -> dict:
    run = await pick_runs.create(session, payload.order_ids)
    return await pick_runs.read(session, run.id)


@router.get("/{run_id}", response_model=PickRunRead)
async def get_run(run_id: int, session: AsyncSession = Depends(get_db)) -> dict:
    return await pick_runs.read(session, run_id)


@router.post("/{run_id}/lines/{line_id}/pick", response_model=PickRunRead)
async def pick_line(
    run_id: int, line_id: int, payload: PickRequest, session: AsyncSession = Depends(get_db)
) -> dict:
    await pick_runs.pick(session, run_id, line_id, payload.found)
    return await pick_runs.read(session, run_id)


@router.post("/{run_id}/lines/{line_id}/unpick", response_model=PickRunRead)
async def unpick_line(run_id: int, line_id: int, session: AsyncSession = Depends(get_db)) -> dict:
    await pick_runs.unpick(session, run_id, line_id)
    return await pick_runs.read(session, run_id)


@router.post("/{run_id}/pick-all", response_model=PickRunRead)
async def pick_all(run_id: int, session: AsyncSession = Depends(get_db)) -> dict:
    problems = await pick_runs.pick_all(session, run_id)
    return {**await pick_runs.read(session, run_id), "problems": problems}


@router.post("/{run_id}/finish", response_model=PickRunRead)
async def finish_run(run_id: int, session: AsyncSession = Depends(get_db)) -> dict:
    await pick_runs.finish(session, run_id)
    return await pick_runs.read(session, run_id)
