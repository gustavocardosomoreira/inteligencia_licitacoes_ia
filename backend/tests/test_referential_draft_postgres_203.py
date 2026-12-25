"""Opt-in PostgreSQL verification of formal draft concurrency and ownership.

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
from sqlalchemy import create_engine, delete, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.session import get_db
from app.db.workspace_models import ResearchReferentialDraft, Workspace
from tests.test_referential_drafts_203 import _make_app, _seed_confirmed_workspace


URL_ENV = "REFERENTIAL_DRAFT_POSTGRES_TEST_URL"
DRAFT_HEAD = "f188a3b7c8d9"
CONFIRMATION_HEAD = "f189a4b8c9d0"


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


def _proposal(description, draft=None):
    return {
        "base_revision": "rev-1",
        "draft_version": draft["version"] if draft else None,
        **({"draft_id": draft["draft_id"]} if draft else {}),
        "descricao_necessidade": description,
        "criterios": {"objeto": description},
    }


def _stage(client, root, description):
    response = client.put(root + "/referential-draft", json=_proposal(description))
    assert response.status_code == 200, response.text
    return response.json()["draft"]


def _get(client, root):
    response = client.get(root + "/referential-draft")
    assert response.status_code == 200, response.text
    return response.json()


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


def test_postgres_concurrent_formal_draft_creations_preserve_winner(pg_sessions):
    root = _workspace(pg_sessions, "pg-create")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        assert _get(client, root) == {"draft": None}
        descriptions = ["Água sem gás", "Água com gás"]
        winner, saved, conflict = _race(pg_sessions, [
            ("PUT", root + "/referential-draft", _proposal(description))
            for description in descriptions
        ])
        assert conflict == {"detail": {"code": "draft_exists"}}
        assert saved["draft"]["version"] == 1
        assert saved["draft"]["base_revision"] == "rev-1"
        assert saved["draft"]["descricao_necessidade"] == descriptions[winner]
        assert saved["draft"]["criterios"] == {"objeto": descriptions[winner]}
        assert _get(client, root) == saved
        assert _history(client, root) == before


def test_postgres_concurrent_formal_draft_updates_preserve_winner(pg_sessions):
    root = _workspace(pg_sessions, "pg-update")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        draft = _stage(client, root, "Água em galões")
        descriptions = ["Água em galões de 20 litros", "Água em garrafas"]
        winner, saved, conflict = _race(pg_sessions, [
            ("PUT", root + "/referential-draft", _proposal(description, draft))
            for description in descriptions
        ])
        assert conflict == {"detail": {"code": "draft_changed"}}
        assert saved["draft"] == {
            **draft, "version": 2,
            "descricao_necessidade": descriptions[winner],
            "criterios": {"objeto": descriptions[winner]},
        }
        assert _get(client, root) == saved
        assert _history(client, root) == before


def test_postgres_concurrent_formal_draft_update_and_discard_are_exclusive(pg_sessions):
    root = _workspace(pg_sessions, "pg-discard")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        draft = _stage(client, root, "Água em galões")
        description = "Água em galões de 20 litros"
        winner, saved, conflict = _race(pg_sessions, [
            ("PUT", root + "/referential-draft", _proposal(description, draft)),
            ("POST", root + "/referential-draft/discard", {
                "base_revision": draft["base_revision"],
                "draft_id": draft["draft_id"],
                "draft_version": draft["version"],
            }),
        ])
        assert conflict == {"detail": {"code": "draft_changed"}}
        if winner == 0:
            assert saved["draft"] == {
                **draft, "version": 2, "descricao_necessidade": description,
                "criterios": {"objeto": description},
            }
        else:
            assert saved == {"draft": None}
        assert _get(client, root) == saved
        assert _history(client, root) == before


def test_postgres_workspace_deletion_cascades_only_owned_draft(pg_sessions):
    removed = _workspace(pg_sessions, "pg-cascade-remove")
    retained = _workspace(pg_sessions, "pg-cascade-retain")
    with TestClient(_make_app(pg_sessions)) as client:
        _stage(client, removed, "Água sem gás")
        retained_draft = _stage(client, retained, "Água com gás")
        retained_history = _history(client, retained)
        # Exercise the migrated FK, not SQLAlchemy's relationship cascade.
        with pg_sessions() as db:
            result = db.execute(delete(Workspace).where(Workspace.id == "pg-cascade-remove"))
            assert result.rowcount == 1
            db.commit()
        with pg_sessions() as db:
            assert db.get(ResearchReferentialDraft, "pg-cascade-remove") is None
            assert db.execute(select(ResearchReferentialDraft.draft_id).where(
                ResearchReferentialDraft.workspace_id == "pg-cascade-retain"
            )).scalar_one() == retained_draft["draft_id"]
        assert client.get(removed + "/referential-draft").status_code == 404
        assert _get(client, retained) == {"draft": retained_draft}
        assert _history(client, retained) == retained_history


def _confirmation(draft, command_id):
    return {"base_revision": draft["base_revision"], "draft_id": draft["draft_id"],
            "draft_version": draft["version"], "command_id": command_id}


def test_postgres_concurrent_confirmation_replays_same_command(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-replay")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        draft = _stage(client, root, "Água sem gás")
        operation = ("POST", root + "/referential-draft/confirm", _confirmation(draft, "same"))
        responses = _concurrent_requests(pg_sessions, [operation, operation])
        for response in responses:
            assert response.status_code == 200, response.text
            assert response.json() == {"revision_id": "rev-2", "changed": True, "draft": None}
        history = _history(client, root)
        assert history[:1] == before and len(history) == 2
        assert history[1]["descricao_necessidade"] == "Água sem gás"
        assert _get(client, root) == {"draft": None}
        assert client.post(operation[1], json=operation[2]).json() == responses[0].json()


def test_postgres_distinct_confirmation_commands_cannot_create_two_revisions(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-distinct")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        draft = _stage(client, root, "Água com gás")
        path = root + "/referential-draft/confirm"
        commands = [_confirmation(draft, command) for command in ("first", "second")]
        winner, saved, rejected = _race(pg_sessions, [("POST", path, body) for body in commands])
        assert saved == {"revision_id": "rev-2", "changed": True, "draft": None}
        assert rejected == {"detail": {"code": "base_revision_changed"}}
        history = _history(client, root)
        assert history[:1] == before and len(history) == 2
        assert _get(client, root) == {"draft": None}
        replay = client.post(path, json=commands[winner])
        assert replay.status_code == 200 and replay.json() == saved
        losing_retry = client.post(path, json=commands[1 - winner])
        assert losing_retry.status_code == 409 and losing_retry.json() == rejected


def test_postgres_confirmation_and_draft_update_are_exclusive(pg_sessions):
    root = _workspace(pg_sessions, "pg-confirm-update")
    with TestClient(_make_app(pg_sessions)) as client:
        before = _history(client, root)
        draft = _stage(client, root, "Água sem gás")
        path = root + "/referential-draft"
        updated_description = "Água em galões"
        command = _confirmation(draft, "confirm-versus-update")
        winner, saved, rejected = _race(pg_sessions, [
            ("POST", path + "/confirm", command),
            ("PUT", path, _proposal(updated_description, draft)),
        ])
        if winner == 0:
            assert saved == {"revision_id": "rev-2", "changed": True, "draft": None}
            assert rejected == {"detail": {"code": "base_revision_changed"}}
            history = _history(client, root)
            assert history[:1] == before and len(history) == 2
            assert history[1]["descricao_necessidade"] == "Água sem gás"
            assert _get(client, root) == {"draft": None}
        else:
            assert rejected == {"detail": {"code": "draft_changed"}}
            assert saved["draft"]["version"] == 2
            assert saved["draft"]["descricao_necessidade"] == updated_description
            assert _get(client, root) == saved
            assert _history(client, root) == before
