from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..deps import get_state
from ..state import AppState

router = APIRouter(prefix="/api", tags=["system"])


def _version() -> str:
    try:
        return version("ps3eye")
    except PackageNotFoundError:
        return "dev"


class Health(BaseModel):
    status: str
    version: str
    fake_cameras: bool
    camera_owner: str | None


@router.get("/health", response_model=Health)
def health(state: AppState = Depends(get_state)):
    return Health(status="ok", version=_version(), fake_cameras=state.fake, camera_owner=state.cameras.owner)
