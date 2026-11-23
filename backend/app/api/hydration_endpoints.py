from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.hydration_contract import HydrationLifecycle, HydrationWakeStatus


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


def get_hydration_coordinator():
    from app.hydration_gateway import get_hydration_controller

    return get_hydration_controller()


@router.post("/wake", response_model=HydrationWakeResponse)
def wake_hydration(
    request: HydrationWakeRequest,
    coordinator: Any = Depends(get_hydration_coordinator),
) -> HydrationWakeResponse:
    try:
        acknowledgement = coordinator.wake(
            reason=request.reason,
            active_workspace_id=request.active_workspace_id,
        )
    except Exception as exc:
        from app.hydration_gateway import HydrationDispatchUnavailable

        if isinstance(exc, HydrationDispatchUnavailable):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise
    return HydrationWakeResponse(
        acknowledgement=acknowledgement.status,
        lifecycle_state=acknowledgement.state,
        drain_session_id=acknowledgement.session_id,
    )


@router.get("/status", response_model=HydrationStatusResponse)
def hydration_status(
    coordinator: Any = Depends(get_hydration_coordinator),
) -> HydrationStatusResponse:
    snapshot = coordinator.snapshot()
    return HydrationStatusResponse(
        lifecycle_state=snapshot.state,
        drain_session_id=snapshot.session_id,
    )
