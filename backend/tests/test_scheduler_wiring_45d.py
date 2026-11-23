"""Scheduler application wiring, updated by issue #170."""

import importlib
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.services.scheduler import (
    HydrationCoordinator,
    scheduler,
    wake_after_candidate_commit,
)


def test_singleton_exposes_event_driven_coordinator_seam():
    assert isinstance(scheduler, HydrationCoordinator)
    assert callable(scheduler.wake)
    assert callable(scheduler.snapshot)
    assert callable(scheduler.stop)


def test_startup_wakes_scheduler_and_rechecks_pending_discovery(monkeypatch):
    mod = importlib.import_module("main")
    from app.services.turn_activity import TurnActivityService

    monkeypatch.setenv("E2E_TEST_MODE", "0")
    monkeypatch.setattr(mod, "validate_agy_storage_configuration", lambda: None)
    monkeypatch.setattr(mod, "inicializar_banco", lambda: None)
    monkeypatch.setattr(
        TurnActivityService,
        "reconcile_orphaned_turns",
        lambda _self: 0,
    )
    wake_pending = Mock(return_value=0)
    monkeypatch.setattr(mod.initial_discovery_waker, "wake_pending", wake_pending)
    scheduler.wake.reset_mock()

    mod.startup_event()

    scheduler.wake.assert_called_once_with(reason="startup")
    wake_pending.assert_called_once_with()


def test_opening_workspace_wakes_and_sets_active_priority():
    from app.api.workspace_endpoints import get_workspace

    class Cases:
        def get(self, db, context, workspace_id):
            return {"id": workspace_id}

    scheduler.wake.reset_mock()

    result = get_workspace(
        "ws-opened",
        db=object(),
        context=object(),
        cases=Cases(),
    )

    assert result == {"id": "ws-opened"}
    scheduler.wake.assert_called_once_with(
        reason="workspace_opened",
        active_workspace_id="ws-opened",
    )


def test_missing_workspace_does_not_change_active_priority():
    from app.api.workspace_endpoints import get_workspace

    class Cases:
        def get(self, db, context, workspace_id):
            return None

    scheduler.wake.reset_mock()

    with pytest.raises(HTTPException) as exc_info:
        get_workspace(
            "ws-missing",
            db=object(),
            context=object(),
            cases=Cases(),
        )

    assert exc_info.value.status_code == 404
    scheduler.wake.assert_not_called()


def test_candidate_commit_hook_uses_same_wake_operation():
    scheduler.wake.reset_mock()

    wake_after_candidate_commit("ws-committed")

    scheduler.wake.assert_called_once_with(
        reason="candidate_committed",
        candidate_workspace_id="ws-committed",
    )
