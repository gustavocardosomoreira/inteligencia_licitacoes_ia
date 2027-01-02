import os
import subprocess
import sys

import pytest

from app.services.workspace_activity import acquire_workspace_activity


def test_request_guard_releases_database_connection_before_stream(tmp_path, monkeypatch):
    from fastapi import Request
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.api.execution_dependencies import require_active_workspace
    from app.core.config import settings
    from app.db.workspace_models import Workspace

    monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(tmp_path / "agy"))
    engine = create_engine(f"sqlite:///{tmp_path / 'guard.db'}")
    Workspace.__table__.create(engine)
    with Session(engine) as db:
        db.execute(Workspace.__table__.insert().values(
            id="stream-workspace", descricao_necessidade="Teste", criterios_json="{}",
        ))
        db.commit()
        request = Request({"type": "http", "method": "GET", "headers": [], "path": "/api/workspace/stream-workspace",
                           "path_params": {"workspace_id": "stream-workspace"}})
        dependency = require_active_workspace(request, db)
        try:
            next(dependency)
            assert engine.pool.checkedout() == 0
            assert acquire_workspace_activity("stream-workspace", exclusive=True) is None
        finally:
            dependency.close()
    guard = acquire_workspace_activity("stream-workspace", exclusive=True)
    assert guard is not None
    guard.close()
    engine.dispose()


def test_activity_locks_across_process_and_release_on_death(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(tmp_path))
    environment = dict(os.environ, AGY_STORAGE_DIR=str(tmp_path), PYTHONUNBUFFERED="1")
    code = (
        "from app.services.workspace_activity import acquire_workspace_activity; "
        "import sys; g=acquire_workspace_activity(\"workspace\"); "
        "print(\"ready\" if g else \"busy\", flush=True); sys.stdin.read()"
    )
    process = subprocess.Popen([sys.executable, "-c", code], env=environment,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "ready"
        shared = acquire_workspace_activity("workspace")
        assert shared is not None
        assert acquire_workspace_activity("workspace", exclusive=True) is None
        shared.close()
        assert acquire_workspace_activity("workspace", exclusive=True) is None
    finally:
        process.kill()
        process.wait(timeout=10)
        process.stdin.close()
        process.stdout.close()
    exclusive = acquire_workspace_activity("workspace", exclusive=True)
    assert exclusive is not None
    try:
        assert acquire_workspace_activity("workspace") is None
    finally:
        exclusive.close()


@pytest.mark.asyncio
async def test_runtime_retains_lock_when_sdk_cleanup_fails(tmp_path, monkeypatch, caplog):
    from types import SimpleNamespace
    from app.core.config import settings
    from app.services.maestro_agui_runtime import MaestroAguiRuntime

    monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(tmp_path))
    guard = acquire_workspace_activity("failed-cleanup")
    assert guard is not None

    class Agent:
        async def close(self):
            raise RuntimeError("cleanup failed")

    class Provider:
        def stop(self):
            pass

    with pytest.raises(RuntimeError, match="cleanup failed"):
        await MaestroAguiRuntime()._dispose(SimpleNamespace(
            agent=Agent(), provider=Provider(), activity_guard=guard,
        ))
    assert acquire_workspace_activity("failed-cleanup", exclusive=True) is None
    assert "cleanup unconfirmed" in caplog.text
    # This test owns the simulated failed worker; release its lock explicitly.
    guard.close()
