"""Opt-in PostgreSQL verification of direct confirmation concurrency and ownership.

Run only against the empty, disposable loopback database created for D1.
Ordinary test runs do not require a PostgreSQL server.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from threading import Barrier, Lock

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, delete, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.session import get_db
from app.db.workspace_models import ReferentialConfirmationReceipt, Workspace
from tests.test_referential_drafts_203 import _make_app, _seed_confirmed_workspace


URL_ENV = "REFERENTIAL_DRAFT_POSTGRES_TEST_URL"
DRAFT_HEAD = "f188a3b7c8d9"
CONFIRMATION_HEAD = "f191c6d0e1f2"


@pytest.fixture(scope="module")
def pg_sessions():
    raw_url = os.environ.get(URL_ENV)
    if not raw_url:
        pytest.skip(f"requires disposable loopback PostgreSQL via {URL_ENV}")
    url = make_url(raw_url)
    if not (
        url.drivername == "postgresql+psycopg"
        and url.host == "127.0.0.1"
        and url.port
        and url.username == "issue204_d1_test"
        and re.fullmatch(r"issue204_d1_[0-9a-f]{12}", url.database or "")
        and re.fullmatch(r"[0-9a-f]{32}", url.password or "")
        and not url.query
    ):
        pytest.fail("Refusing a database outside the disposable D1 contract")

    engine = create_engine(
        url,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=20000 -c lock_timeout=15000",
        },
        isolation_level="READ COMMITTED",
    )
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT current_database()")).scalar_one() == url.database
            assert connection.execute(text("SELECT current_user")).scalar_one() == url.username
            assert inspect(connection).get_table_names(schema="public") == [], (
                "Refusing migrations against a nonempty database"
            )
        backend = Path(__file__).resolve().parents[1]
        config = Config()
        config.set_main_option("script_location", str(backend / "alembic").replace("%", "%%"))
        # Alembic env.py reads settings, not just its Config. Only this fixture
        # temporarily changes that setting; the application engine stays SQLite.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(settings, "DATABASE_URL", raw_url)
            command.upgrade(config, "f187f2a6b7c8")
            command.upgrade(config, DRAFT_HEAD)
            command.upgrade(config, "f190b5c9d0e1")
            command.upgrade(config, CONFIRMATION_HEAD)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == CONFIRMATION_HEAD
        yield sessionmaker(bind=engine)
    finally:
        engine.dispose()


def _workspace(sessions, workspace_id):
    description = "Aquisição de água mineral"
    with sessions() as db:
        _seed_confirmed_workspace(db, workspace_id, description, json.dumps({"objeto": description}))
        db.commit()
    return "/api/workspace/" + workspace_id


def _proposal(description, command_id):
    return {"base_revision": "rev-1", "command_id": command_id,
            "descricao_necessidade": description, "criterios": {"objeto": description}}


def _history(client, root):
    response = client.get(root + "/referential-revisions")
    assert response.status_code == 200, response.text
    return response.json()


def _concurrent_requests(sessions, operations):
    """Start two actual DB transactions before releasing either HTTP operation."""
    app = _make_app(sessions)
    barrier = Barrier(2, timeout=15)
    pids = []
    guard = Lock()

    def synchronized_db():
        with sessions() as db:
            pid = db.execute(text("SELECT pg_backend_pid()")).scalar_one()
            with guard:
                pids.append(pid)
            barrier.wait()
            yield db

    app.dependency_overrides[get_db] = synchronized_db

    def request(operation):
        method, path, body = operation
        with TestClient(app) as client:
            return client.request(method, path, json=body)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(request, operation) for operation in operations]
        responses = [future.result(timeout=45) for future in futures]
    assert len(pids) == 2 and len(set(pids)) == 2
    return responses


def _race(sessions, operations):
    responses = _concurrent_requests(sessions, operations)
    assert sorted(response.status_code for response in responses) == [200, 409], [
        (response.status_code, response.text) for response in responses
    ]
    winner = next(i for i, response in enumerate(responses) if response.status_code == 200)
    return winner, responses[winner].json(), responses[1 - winner].json()


def test_postgres_concurrent_confirmation_replays_same_command(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-replay")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        operation = ("POST", root + "/referential-revisions/confirm", _proposal("Água sem gás", "same"))
        responses = _concurrent_requests(pg_sessions, [operation, operation])
        for response in responses:
            assert response.status_code == 200, response.text
            assert response.json() == {"revision_id": "rev-2", "changed": True}
        history = _history(client, root)
        assert history[:1] == before and len(history) == 2
        assert history[1]["descricao_necessidade"] == "Água sem gás"
        assert client.post(operation[1], json=operation[2]).json() == responses[0].json()


def test_postgres_distinct_confirmation_commands_cannot_create_two_revisions(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-distinct")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        path = root + "/referential-revisions/confirm"
        commands = [_proposal(description, command) for description, command in
                    [("Água com gás", "first"), ("Água sem gás", "second")]]
        winner, saved, rejected = _race(pg_sessions, [("POST", path, body) for body in commands])
        assert saved == {"revision_id": "rev-2", "changed": True}
        assert rejected == {"detail": {"code": "base_revision_changed"}}
        history = _history(client, root)
        assert history[:1] == before and len(history) == 2
        assert history[1]["descricao_necessidade"] == commands[winner]["descricao_necessidade"]
        replay = client.post(path, json=commands[winner])
        assert replay.status_code == 200 and replay.json() == saved
        losing_retry = client.post(path, json=commands[1 - winner])
        assert losing_retry.status_code == 409 and losing_retry.json() == rejected


def test_postgres_same_command_with_different_content_is_conflict(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-conflicting-content")
    with TestClient(_make_app(pg_sessions)) as client:
        path = root + "/referential-revisions/confirm"
        commands = [_proposal(description, "same") for description in ("Água com gás", "Água sem gás")]
        winner, saved, rejected = _race(pg_sessions, [("POST", path, body) for body in commands])
        assert saved == {"revision_id": "rev-2", "changed": True}
        assert rejected == {"detail": {"code": "command_conflict"}}
        assert _history(client, root)[-1]["descricao_necessidade"] == commands[winner]["descricao_necessidade"]


def test_postgres_workspace_deletion_cascades_only_owned_receipts(pg_sessions):
    removed = _workspace(pg_sessions, "pg-cascade-remove")
    retained = _workspace(pg_sessions, "pg-cascade-retain")
    with TestClient(_make_app(pg_sessions)) as client:
        proposal = _proposal("Água sem gás", "same")
        for root in (removed, retained):
            assert client.post(root + "/referential-revisions/confirm", json=proposal).status_code == 200
        retained_history = _history(client, retained)
        with pg_sessions() as db:
            result = db.execute(delete(Workspace).where(Workspace.id == "pg-cascade-remove"))
            assert result.rowcount == 1
            db.commit()
        with pg_sessions() as db:
            assert db.get(ReferentialConfirmationReceipt, ("pg-cascade-remove", "same")) is None
            assert db.get(ReferentialConfirmationReceipt, ("pg-cascade-retain", "same")) is not None
        assert client.get(removed + "/referential-edit").status_code == 404
        assert _history(client, retained) == retained_history
        assert client.post(retained + "/referential-revisions/confirm", json=proposal).json() == {
            "revision_id": "rev-2", "changed": True,
        }
