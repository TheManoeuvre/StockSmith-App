from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.config import settings
from app.deps import require_auth, require_host
from app.services import network_access

# require_host on the whole router: a connected phone must not be able to change who can connect.
router = APIRouter(
    prefix="/network-access",
    tags=["network-access"],
    dependencies=[Depends(require_auth), Depends(require_host)],
)


class NetworkAccessRead(BaseModel):
    # False in the dev loop, where nothing at start-up reads the setting.
    can_change: bool
    enabled: bool
    # What the running process is doing; differs from `enabled` until a restart.
    active: bool
    port: int
    addresses: list[str]


class NetworkAccessUpdate(BaseModel):
    enabled: bool


class NewPassword(BaseModel):
    shared_password: str


def _read() -> NetworkAccessRead:
    return NetworkAccessRead(
        can_change=network_access.can_change(),
        enabled=network_access.is_enabled(),
        active=network_access.is_active(),
        port=settings.port,
        addresses=network_access.lan_addresses(),
    )


@router.get("", response_model=NetworkAccessRead)
async def get_network_access() -> NetworkAccessRead:
    return _read()


def _require_packaged() -> None:
    if not network_access.can_change():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Network access can only be changed in the installed desktop app.",
        )


@router.put("", response_model=NetworkAccessRead)
async def update_network_access(payload: NetworkAccessUpdate) -> NetworkAccessRead:
    _require_packaged()
    network_access.set_enabled(payload.enabled)
    return _read()


@router.post("/reset-password", response_model=NewPassword)
async def reset_password() -> NewPassword:
    """The caller must store the returned password: the old one stops working immediately."""
    _require_packaged()
    return NewPassword(shared_password=network_access.rotate_password())
