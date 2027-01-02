"""Opt-in cross-process AG-UI/trash check on an empty, disposable PostgreSQL DB."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
from pathlib import Path
import socket
import time

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

URL_ENV = "WORKSPACE_TRASH_POSTGRES_TEST_URL"


def _serve(url, directory, port):
    import uvicorn
    from app.api.agui_endpoints import create_product_agui_router
    from app.core.config import settings
    from app.db.session import get_db
    from app.services.maestro_agent import MaestroAgentService
    from app.services.maestro_agui_runtime import MaestroAguiRuntime
    from tests.test_maestro_agui_bridge import LocalRouter

    root = Path(directory)
    settings.AGY_STORAGE_DIR = str(root / "agy")
    settings.DEEP_ANALYSIS_ENABLED = False
    engine = create_engine(url)
    sessions = sessionmaker(bind=engine)
    model = LocalRouter()

    async def scripted(_messages, **_kwargs):
        (root / "started").touch()
        async with asyncio.timeout(25):
            while not (root / "release").exists():
                await asyncio.sleep(0.03)
        yield {"choices": [{"delta": {"role": "assistant", "tool_calls": [{
            "index": 0, "id": "choose-1", "type": "function",
            "function": {"name": "choose", "arguments": "{}"},
        }]}, "finish_reason": "tool_calls"}]}

    model.astream_raw = scripted
    runtime = MaestroAguiRuntime(service_factory=lambda **kw: MaestroAgentService(llm=model, **kw),
                                 app_data_dir=str(root / "home"))
    app = FastAPI()
    app.state.maestro_agui_runtime = runtime
    app.include_router(create_product_agui_router())

    def db_dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_dependency
    app.router.add_event_handler("shutdown", runtime.close)

    @app.get("/fixture/ready")
    def ready():
        return True

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        engine.dispose()


def _wait_for(predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    pytest.fail("Timed out waiting for the AG-UI test process")


def test_workspace_trash_blocks_active_and_parked_turn_across_processes(tmp_path, monkeypatch):
    raw = os.environ.get(URL_ENV)
    if not raw:
        pytest.skip(f"requires an empty disposable loopback database via {URL_ENV}")
    url = make_url(raw)
    if not (url.drivername == "postgresql+psycopg" and url.host == "127.0.0.1"
            and url.port and url.username == "issue135_test"
            and url.database == "issue135_test" and not url.query):
        pytest.fail("Refusing a database outside the disposable issue 135 contract")

    from app.core.config import settings
    from app.api.workspace_endpoints import router
    from app.db.session import get_db
    from app.db.workspace_models import Workspace, WorkspaceConversation
    from app.services.workspace_activity import acquire_workspace_activity
    from tests.test_maestro_agui_product import payload

    engine = create_engine(url)
    process = None
    try:
        with engine.connect() as connection:
            assert inspect(connection).get_table_names(schema="public") == [], "Database must be empty"
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        with monkeypatch.context() as patch:
            patch.setattr(settings, "DATABASE_URL", raw)
            command.upgrade(config, "head")
        monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(tmp_path / "agy"))
        sessions = sessionmaker(bind=engine)
        with sessions() as db:
            db.add(Workspace(id="w", descricao_necessidade="Teste", criterios_json="{}"))
            db.add(WorkspaceConversation(id="c", workspace_id="w", sdk_storage_path=str(tmp_path / "history")))
            db.commit()

        app = FastAPI()
        app.include_router(router)

        def db_dependency():
            with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = db_dependency
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = multiprocessing.get_context("spawn").Process(target=_serve, args=(raw, str(tmp_path), port))
        process.start()
        base = f"http://127.0.0.1:{port}"

        def ready():
            assert process.is_alive(), "AG-UI process exited"
            try:
                return httpx.get(base + "/fixture/ready", timeout=1).status_code == 200
            except httpx.TransportError:
                return False

        _wait_for(ready, timeout=60)
        request = payload()
        request["tools"] = [{"name": "choose", "description": "Choose",
                             "parameters": {"type": "object", "properties": {}}}]
        with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
            general = acquire_workspace_activity("w")
            try:
                blocked = client.delete("/api/workspace/w")
                assert blocked.status_code == 409
                assert "Maestro" not in blocked.json()["detail"]
            finally:
                general.close()
            for run in range(2):
                (tmp_path / "started").unlink(missing_ok=True)
                (tmp_path / "release").unlink(missing_ok=True)
                pending = pool.submit(httpx.post, base + "/api/workspace/w/conversations/c/agui/run",
                                      json=request, timeout=35)
                try:
                    _wait_for(lambda: (tmp_path / "started").exists())
                    blocked = client.delete("/api/workspace/w")
                    assert blocked.status_code == 409 and "Maestro" in blocked.json()["detail"]
                finally:
                    (tmp_path / "release").touch()
                response = pending.result(timeout=40)
                assert response.status_code == 200 and "TOOL_CALL" in response.text
                blocked = client.delete("/api/workspace/w")
                assert blocked.status_code == 409 and "Maestro" in blocked.json()["detail"]
                with sessions() as db:
                    assert db.get(Workspace, "w").deleted_at is None
                if run == 0:
                    assert httpx.post(base + "/api/workspace/w/conversations/c/agui/runs/u1/cancel").status_code == 200
                else:
                    process.terminate()
                    process.join(timeout=10)
                    assert not process.is_alive()
                request["runId"] = "u2"
                request["messages"][0]["id"] = "u2"
                request["forwardedProps"]["runConfig"]["client_message_id"] = "u2"
            assert client.delete("/api/workspace/w").status_code == 204
            assert client.get("/api/workspace/w").status_code == 404
    finally:
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=10)
        engine.dispose()
