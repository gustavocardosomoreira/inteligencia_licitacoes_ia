from __future__ import annotations

import threading
from types import SimpleNamespace

from app.hydration_contract import (
    HydrationLifecycle,
    HydrationWakeAcknowledgement,
    HydrationWakeStatus,
)
from app import hydration_gateway


class FakeCoordination:
    def __init__(self):
        self.calls = []
        self.generation = 0

    def request_hydration_wake(self, **kwargs):
        self.calls.append(kwargs)
        self.generation += 1
        return SimpleNamespace(requested_generation=self.generation)


def test_external_public_wake_records_durable_signal_before_five_second_dispatch(monkeypatch):
    controller = hydration_gateway.ExternalHydrationController("http://hydrator")
    coordination = FakeCoordination()
    controller._coordination = coordination
    dispatches = []

    def fake_dispatch(generation, *, deadline_seconds=5.0):
        dispatches.append((generation, deadline_seconds))
        return HydrationWakeAcknowledgement(
            HydrationWakeStatus.STARTED,
            HydrationLifecycle.DRAINING,
            "session",
        )

    monkeypatch.setattr(controller, "_dispatch", fake_dispatch)

    result = controller.wake(reason="frontend", active_workspace_id="ws-1")

    assert result.status == HydrationWakeStatus.STARTED
    assert coordination.calls == [
        {
            "reason": "frontend",
            "active_workspace_id": "ws-1",
            "candidate_workspace_id": None,
        }
    ]
    assert dispatches == [(1, 5.0)]


def test_candidate_commit_records_synchronously_and_dispatches_outside_request(monkeypatch):
    controller = hydration_gateway.ExternalHydrationController("http://hydrator")
    coordination = FakeCoordination()
    controller._coordination = coordination
    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    dispatches = []

    def fake_dispatch(generation, *, deadline_seconds=5.0):
        dispatches.append((generation, deadline_seconds))
        entered.set()
        assert release.wait(timeout=3)
        finished.set()
        return HydrationWakeAcknowledgement(
            HydrationWakeStatus.STARTED,
            HydrationLifecycle.DRAINING,
            "session",
        )

    monkeypatch.setattr(controller, "dispatch_generation", fake_dispatch)
    monkeypatch.setattr(hydration_gateway, "get_hydration_controller", lambda: controller)
    monkeypatch.setattr(hydration_gateway, "_candidate_dispatch_generation", 0)
    monkeypatch.setattr(hydration_gateway, "_candidate_dispatch_thread", None)

    hydration_gateway.wake_after_candidate_commit("ws-commit")

    assert coordination.calls == [
        {
            "reason": "candidate_committed",
            "active_workspace_id": None,
            "candidate_workspace_id": "ws-commit",
        }
    ]
    assert entered.wait(timeout=1)
    assert not finished.is_set()
    assert dispatches == [(1, 30.0)]

    release.set()
    thread = hydration_gateway._candidate_dispatch_thread
    if thread is not None:
        thread.join(timeout=3)
    assert finished.is_set()


def test_candidate_commit_dispatch_coalesces_new_generation_while_worker_is_active(monkeypatch):
    controller = hydration_gateway.ExternalHydrationController("http://hydrator")
    coordination = FakeCoordination()
    controller._coordination = coordination
    first_entered = threading.Event()
    release_first = threading.Event()
    second_finished = threading.Event()
    dispatches = []

    def fake_dispatch(generation, *, deadline_seconds=5.0):
        dispatches.append((generation, deadline_seconds))
        if generation == 1:
            first_entered.set()
            assert release_first.wait(timeout=3)
        elif generation == 2:
            second_finished.set()
        return HydrationWakeAcknowledgement(
            HydrationWakeStatus.STARTED,
            HydrationLifecycle.DRAINING,
            "session",
        )

    monkeypatch.setattr(controller, "dispatch_generation", fake_dispatch)
    monkeypatch.setattr(hydration_gateway, "get_hydration_controller", lambda: controller)
    monkeypatch.setattr(hydration_gateway, "_candidate_dispatch_generation", 0)
    monkeypatch.setattr(hydration_gateway, "_candidate_dispatch_thread", None)

    hydration_gateway.wake_after_candidate_commit("ws-1")
    assert first_entered.wait(timeout=1)
    first_thread = hydration_gateway._candidate_dispatch_thread
    hydration_gateway.wake_after_candidate_commit("ws-2")
    assert hydration_gateway._candidate_dispatch_thread is first_thread
    release_first.set()
    assert second_finished.wait(timeout=3)
    if first_thread is not None:
        first_thread.join(timeout=3)

    assert dispatches == [(1, 30.0), (2, 30.0)]

