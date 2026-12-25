"""Shared Workspace fixtures and ephemeral editing contract (#203)."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.workspace_endpoints import router
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)


def _make_app(sessions):
    app = FastAPI()
    app.include_router(router)

    def db_dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_dependency
    return app


def _seed_confirmed_workspace(db, workspace_id, description, serialized):
    db.add(Workspace(
        id=workspace_id,
        descricao_necessidade=description,
        criterios_json=serialized,
        active_referential_revision="rev-1",
        modo_operacao="pesquisa_precos",
    ))
    db.flush()
    db.add(ResearchReferentialRevision(
        workspace_id=workspace_id,
        revision_id="rev-1",
        sequence=1,
        descricao_necessidade=description,
        criterios_json=serialized,
        confirmed_by="fixture",
    ))


def _seed_entry_receipt(db, workspace_id):
    db.add(EntryConfirmationReceipt(
        preparation_id="p" * 32,
        idempotency_key_hash="1" * 64,
        token_hash="2" * 64,
        command_hash="3" * 64,
        snapshot_hash="4" * 64,
        workspace_id=workspace_id,
        referential_revision="rev-1",
        source_manifest_json="[]",
        discovery_plan_json=json.dumps({
            "schema_version": 1,
            "termos_busca": ["água mineral"],
            "tipo_busca": "ambos",
            "somente_vigentes": False,
            "max_hits_por_fonte": 200,
        }),
        discovery_status="pending",
    ))


def test_edit_context_is_read_only_and_old_draft_routes_are_absent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'edit.db'}")
    sessions = sessionmaker(bind=engine)
    root = "/api/workspace/ws-edit"
    original = "Água mineral"
    criteria = {"objeto": original}
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, "ws-edit", original, json.dumps(criteria))
            db.commit()
        with TestClient(_make_app(sessions)) as client:
            before = client.get(root + "/referential-revisions").json()
            expected = {"base_revision": "rev-1", "descricao_necessidade": original,
                        "criterios": criteria, "projection_conflict": False}
            assert client.get(root + "/referential-edit").json() == expected
            for method, suffix in [("GET", ""), ("PUT", ""), ("POST", "/discard"), ("POST", "/confirm")]:
                assert client.request(method, root + "/referential-draft" + suffix).status_code == 404
            assert client.get(root + "/referential-revisions").json() == before
        with TestClient(_make_app(sessions)) as client:
            assert client.get(root + "/referential-edit").json() == expected
    finally:
        engine.dispose()


def test_ephemeral_edit_routes_respect_workspace_authorization(tmp_path):
    from app.api.execution_dependencies import get_authorization_policy
    from app.workspace_core import AuthorizationDenied

    engine = create_engine(f"sqlite:///{tmp_path / 'edit-authorization.db'}")
    sessions = sessionmaker(bind=engine)
    root = "/api/workspace/ws-edit"
    original = "Água mineral"
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, "ws-edit", original, json.dumps({"objeto": original}))
            db.commit()
        app = _make_app(sessions)

        class ReadOnlyPolicy:
            allow_read = True

            def authorize(self, context, *, action, workspace_id=None, **scope):
                assert workspace_id == context.workspace_id == "ws-edit"
                assert action in {"workspace.referential.read", "workspace.referential.confirm"}
                if action == "workspace.referential.read" and self.allow_read:
                    return
                raise AuthorizationDenied("Referential access denied by test policy")

        policy = ReadOnlyPolicy()
        app.dependency_overrides[get_authorization_policy] = lambda: policy
        with TestClient(app) as client:
            assert client.get(root + "/referential-edit").status_code == 200
            response = client.post(root + "/referential-revisions/confirm", json={
                "base_revision": "rev-1", "command_id": "not-authorized",
                "descricao_necessidade": "Água sem gás", "criterios": {"objeto": "Água sem gás"},
            })
            assert response.status_code == 403, response.text
            assert client.get(root + "/referential-edit").json()["descricao_necessidade"] == original
            policy.allow_read = False
            assert client.get(root + "/referential-edit").status_code == 403
    finally:
        engine.dispose()
