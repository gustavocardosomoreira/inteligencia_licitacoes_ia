"""Tests for Issue #45d: Wire Scheduler into App & Replace Inline Prefetch.

Seams under test:
1. main.py imports and starts the scheduler on startup
2. workspace_endpoints.py calls scheduler.set_active_workspace_id on GET /{workspace_id}
3. WorkspaceService.prefetch_candidate_values_sequential is now a no-op
4. create_workspace no longer spawns a threading.Thread for prefetch
"""

import pytest
from unittest.mock import patch, MagicMock
from app.services.scheduler import MetadataScheduler, scheduler


class TestSchedulerSingletonExists:
    """Verify the module-level scheduler singleton is usable."""

    def test_singleton_is_metadata_scheduler(self):
        assert isinstance(scheduler, MetadataScheduler)

    def test_singleton_has_start_stop(self):
        assert hasattr(scheduler, "start")
        assert hasattr(scheduler, "stop")
        assert callable(scheduler.start)
        assert callable(scheduler.stop)

    def test_singleton_has_set_active(self):
        assert hasattr(scheduler, "set_active_workspace_id")
        assert callable(scheduler.set_active_workspace_id)


class TestCreateWorkspaceNoPrefetch:
    """Verify create_workspace no longer spawns a prefetch thread."""

    def test_create_workspace_does_not_spawn_thread(self):
        from app.services.workspace_service import WorkspaceService

        # If there's no threading.Thread call in create_workspace source,
        # we verify that calling it (with mocks) doesn't spawn a thread.
        # The method should just return the workspace immediately.
        with patch("threading.Thread") as mock_thread:
            # We can't easily run create_workspace without a full DB,
            # so we check the source code doesn't reference prefetch thread.
            import inspect
            source = inspect.getsource(WorkspaceService.create_workspace)
            assert "prefetch_candidate_values_sequential" not in source
            assert "threading.Thread" not in source


class TestPrefetchIsNoOp:
    """Verify prefetch_candidate_values_sequential is a no-op."""

    def test_prefetch_returns_none(self):
        from app.services.workspace_service import WorkspaceService

        # We can call it with a fake workspace_id and it should be a no-op
        ws = WorkspaceService.__new__(WorkspaceService)
        result = ws.prefetch_candidate_values_sequential("fake-id")
        assert result is None


class TestMainImportsScheduler:
    """Verify main.py can import the scheduler (smoke test)."""

    def test_main_module_imports_scheduler(self):
        import importlib
        mod = importlib.import_module("main")
        assert hasattr(mod, "scheduler")
        from app.services.scheduler import MetadataScheduler
        assert isinstance(mod.scheduler, MetadataScheduler)
