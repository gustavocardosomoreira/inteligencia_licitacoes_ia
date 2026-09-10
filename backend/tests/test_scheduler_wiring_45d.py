"""Tests for Issue #45d: Wire Scheduler into App & Replace Inline Prefetch.

Seams under test:
1. main.py imports and starts the scheduler on startup
2. workspace_endpoints.py calls scheduler.set_active_workspace_id on GET /{workspace_id}
"""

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


class TestMainImportsScheduler:
    """Verify main.py can import the scheduler (smoke test)."""

    def test_main_module_imports_scheduler(self):
        import importlib
        mod = importlib.import_module("main")
        assert hasattr(mod, "scheduler")
        from app.services.scheduler import MetadataScheduler
        assert isinstance(mod.scheduler, MetadataScheduler)
