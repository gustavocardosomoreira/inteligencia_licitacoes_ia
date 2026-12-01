"""Composition seam between the API and embedded/external hydration runtimes."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Optional

from app.hydration_contract import (
    HydrationLifecycle,
    HydrationSnapshot,
    HydrationWakeAcknowledgement,
    HydrationWakeStatus,
)


logger = logging.getLogger(__name__)


class HydrationDispatchUnavailable(RuntimeError):
    pass


def external_hydrator_url() -> Optional[str]:
    value = os.environ.get("HYDRATION_RUNTIME_URL", "").strip().rstrip("/")
    return value or None


class ExternalHydrationController:
    def __init__(self, base_url: str, token: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._coordination = None

    def _coord(self):
        if self._coordination is None:
            from app.db.session import SessionLocal
            from app.runtime_coordination import coordination_for_session_factory

            coordination = coordination_for_session_factory(SessionLocal)
            if coordination is None:
                raise HydrationDispatchUnavailable(
                    "external hydration runtime requires PostgreSQL coordination"
                )
            self._coordination = coordination
        return self._coordination

    def _dispatch(
        self,
        generation: int,
        *,
        deadline_seconds: float = 5.0,
    ) -> HydrationWakeAcknowledgement:
        body = json.dumps({"generation": int(generation)}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        budget = max(0.1, float(deadline_seconds))
        deadline = time.monotonic() + budget
        per_attempt_cap = 2.0 if budget <= 5.0 else 10.0
        last_error: Optional[BaseException] = None
        for attempt in range(3):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            request = urllib.request.Request(
                f"{self.base_url}/wake",
                data=body,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=max(0.1, min(per_attempt_cap, remaining)),
                ) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus(payload["acknowledgement"]),
                    HydrationLifecycle(payload["lifecycle_state"]),
                    payload.get("drain_session_id"),
                )
            except (
                urllib.error.URLError,
                urllib.error.HTTPError,
                TimeoutError,
                OSError,
                ValueError,
                KeyError,
            ) as exc:
                last_error = exc
                if attempt < 2:
                    delay = min(0.25 * (2**attempt), max(0.0, deadline - time.monotonic()))
                    if delay > 0:
                        time.sleep(delay)
        raise HydrationDispatchUnavailable(
            f"minimal hydration runtime did not accept wake: {type(last_error).__name__}"
        ) from last_error

    def record_wake(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
        candidate_workspace_id: Optional[str] = None,
    ):
        return self._coord().request_hydration_wake(
            reason=reason,
            active_workspace_id=active_workspace_id,
            candidate_workspace_id=candidate_workspace_id,
        )

    def pending_candidate_generation(self, workspace_id: str) -> Optional[int]:
        coordination = self._coord()
        lookup = getattr(coordination, "pending_candidate_generation", None)
        if not callable(lookup):
            return None
        return lookup(workspace_id)

    def dispatch_generation(
        self,
        generation: int,
        *,
        deadline_seconds: float = 5.0,
    ) -> HydrationWakeAcknowledgement:
        return self._dispatch(generation, deadline_seconds=deadline_seconds)

    def wake(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
        candidate_workspace_id: Optional[str] = None,
    ) -> HydrationWakeAcknowledgement:
        snapshot = self.record_wake(
            reason=reason,
            active_workspace_id=active_workspace_id,
            candidate_workspace_id=candidate_workspace_id,
        )
        return self._dispatch(snapshot.requested_generation, deadline_seconds=5.0)

    def snapshot(self) -> HydrationSnapshot:
        snapshot = self._coord().hydration_snapshot()
        try:
            lifecycle = HydrationLifecycle(snapshot.lifecycle)
        except ValueError:
            lifecycle = HydrationLifecycle.IDLE_DEFERRED
        return HydrationSnapshot(lifecycle, snapshot.session_id)

    def focus_candidate(self, workspace_id: str, candidate_id: int) -> None:
        self._coord().set_hydration_focus(workspace_id, int(candidate_id))

    def clear_candidate_focus(self, workspace_id: str, candidate_id: int) -> bool:
        return self._coord().clear_hydration_focus(workspace_id, int(candidate_id))

    def stop(self) -> None:
        return None


_external_controller: Optional[ExternalHydrationController] = None
_candidate_dispatch_lock = threading.Lock()
_candidate_dispatch_thread: Optional[threading.Thread] = None
_candidate_dispatch_generation = 0


def get_hydration_controller():
    global _external_controller
    url = external_hydrator_url()
    if url:
        if _external_controller is None or _external_controller.base_url != url:
            _external_controller = ExternalHydrationController(
                url,
                os.environ.get("HYDRATION_RUNTIME_TOKEN", "").strip(),
            )
        return _external_controller
    from app.services.scheduler import scheduler

    return scheduler


def _run_candidate_dispatch(controller: ExternalHydrationController) -> None:
    global _candidate_dispatch_thread
    while True:
        with _candidate_dispatch_lock:
            generation = _candidate_dispatch_generation
        try:
            controller.dispatch_generation(generation, deadline_seconds=30.0)
        except HydrationDispatchUnavailable:
            logger.warning(
                "minimal hydration runtime did not accept candidate wake; "
                "durable generation %s remains pending",
                generation,
                exc_info=True,
            )
        with _candidate_dispatch_lock:
            if _candidate_dispatch_generation <= generation:
                _candidate_dispatch_thread = None
                return


def _schedule_candidate_dispatch(
    controller: ExternalHydrationController,
    generation: int,
) -> None:
    global _candidate_dispatch_generation, _candidate_dispatch_thread
    with _candidate_dispatch_lock:
        _candidate_dispatch_generation = max(_candidate_dispatch_generation, int(generation))
        if _candidate_dispatch_thread is not None and _candidate_dispatch_thread.is_alive():
            return
        worker = threading.Thread(
            target=_run_candidate_dispatch,
            args=(controller,),
            daemon=True,
            name="hydration-wake-dispatch",
        )
        _candidate_dispatch_thread = worker
        worker.start()


def wake_after_candidate_commit(workspace_id: str) -> None:
    controller = get_hydration_controller()
    if isinstance(controller, ExternalHydrationController):
        generation = controller.pending_candidate_generation(workspace_id)
        if generation is None:
            snapshot = controller.record_wake(
                reason="candidate_committed",
                candidate_workspace_id=workspace_id,
            )
            generation = snapshot.requested_generation
        _schedule_candidate_dispatch(controller, generation)
        return
    controller.wake(
        reason="candidate_committed",
        candidate_workspace_id=workspace_id,
    )


def record_candidate_commit_wake(db, workspace_id: str) -> bool:
    """Persist candidate hydration intent in the same PostgreSQL transaction."""
    bind = db.get_bind()
    if getattr(getattr(bind, "dialect", None), "name", None) != "postgresql":
        return False
    from app.runtime_coordination import PostgresRuntimeCoordination

    coordinator = PostgresRuntimeCoordination.from_session(db)
    coordinator.record_hydration_wake(
        db,
        reason="candidate_committed",
        candidate_workspace_id=workspace_id,
    )
    return True
