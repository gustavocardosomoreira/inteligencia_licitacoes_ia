from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.services.scheduler import (
    HydrationCoordinator,
    HydrationLifecycle,
    HydrationWakeStatus,
    scheduler,
)


router = APIRouter(prefix="/api/hydration", tags=["Hydration"])


class HydrationWakeRequest(BaseModel):
    reason: str = Field(default="frontend", min_length=1, max_length=64)
    active_workspace_id: Optional[str] = Field(default=None, max_length=128)


class HydrationWakeResponse(BaseModel):
    acknowledgement: HydrationWakeStatus
    lifecycle_state: HydrationLifecycle
    drain_session_id: Optional[str]


class HydrationStatusResponse(BaseModel):
    lifecycle_state: HydrationLifecycle
    drain_session_id: Optional[str]


def get_hydration_coordinator() -> HydrationCoordinator:
    return scheduler


@router.post("/wake", response_model=HydrationWakeResponse)
def wake_hydration(
    request: HydrationWakeRequest,
    coordinator: HydrationCoordinator = Depends(get_hydration_coordinator),
) -> HydrationWakeResponse:
    acknowledgement = coordinator.wake(
        reason=request.reason,
        active_workspace_id=request.active_workspace_id,
    )
    return HydrationWakeResponse(
        acknowledgement=acknowledgement.status,
        lifecycle_state=acknowledgement.state,
        drain_session_id=acknowledgement.session_id,
    )


@router.get("/status", response_model=HydrationStatusResponse)
def hydration_status(
    coordinator: HydrationCoordinator = Depends(get_hydration_coordinator),
) -> HydrationStatusResponse:
    snapshot = coordinator.snapshot()
    return HydrationStatusResponse(
        lifecycle_state=snapshot.state,
        drain_session_id=snapshot.session_id,
    )
