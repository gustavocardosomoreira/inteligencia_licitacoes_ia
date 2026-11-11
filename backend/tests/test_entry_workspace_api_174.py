import json
from hashlib import sha256

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import workspace_endpoints
from app.api.execution_dependencies import get_authorization_policy
from app.workspace_core import AuthorizationDenied
from app.api.workspace_endpoints import get_initial_discovery_waker
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)
from main import app


@pytest.mark.parametrize("method, suffix, action", [
    ("GET", "initial-discovery", "workspace.read"),
    ("POST", "initial-discovery/retry", "workspace.candidates.discover"),
    ("GET", "entry-reference", "workspace.referential.read"),
    ("GET", "entry-sources/source-1", "workspace.referential.read"),
])
def test_entry_workspace_routes_enforce_server_context_policy_before_io(method, suffix, action):
    seen = []

    class Deny:
        def authorize(self, context, **scope):
            seen.append((context, scope))
            raise AuthorizationDenied("Denied by review test")

    def database():
        # The deny path must not perform DB queries or wake discovery.
        yield object()

    app.dependency_overrides[get_authorization_policy] = Deny
    app.dependency_overrides[get_db] = database
    try:
        response = TestClient(app).request(method, f"/api/workspace/scoped-workspace/{suffix}")
        assert response.status_code == 403
        context, scope = seen[0]
        assert context.workspace_id == "scoped-workspace"
        assert context.origin.value == "http"
        assert context.principal.authenticated is False
        assert scope["workspace_id"] == "scoped-workspace"
        assert scope["action"] == action
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_db, None)


class _RecordingDiscoveryWaker:
    def __init__(self):
        self.workspace_ids = []

    def wake(self, workspace_id):
        self.workspace_ids.append(workspace_id)
        return True


def test_initial_discovery_projection_exposes_real_pending_state():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        workspace = Workspace(
            descricao_necessidade="Água mineral",
            criterios_json=json.dumps({"objeto": "Água mineral"}),
            status="fetching",
            tipo_busca="ambos",
            modo_operacao="pesquisa_precos",
            active_referential_revision="rev-1",
        )
        db.add(workspace)
        db.flush()
        db.add(
            EntryConfirmationReceipt(
                preparation_id="r" * 32,
                idempotency_key_hash="5" * 64,
                token_hash="6" * 64,
                command_hash="7" * 64,
                snapshot_hash="8" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "ambos",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    try:
        response = TestClient(app).get(
            f"/api/workspace/{workspace_id}/initial-discovery"
        )
    finally:
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert response.json() == {
        "workspace_id": workspace_id,
        "status": "pending",
        "source": None,
        "term_index": 0,
        "page": 1,
        "consumed": {"editais": 0, "atas": 0},
        "error": None,
    }
    assert waker.workspace_ids == [workspace_id]


def test_initial_discovery_retry_reuses_workspace_and_revision(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        workspace = Workspace(
            descricao_necessidade="Água mineral",
            criterios_json=json.dumps({"objeto": "Água mineral"}),
            status="fetching",
            tipo_busca="ambos",
            modo_operacao="pesquisa_precos",
            active_referential_revision="rev-1",
        )
        db.add(workspace)
        db.flush()
        db.add(
            EntryConfirmationReceipt(
                preparation_id="t" * 32,
                idempotency_key_hash="a" * 64,
                token_hash="b" * 64,
                command_hash="c" * 64,
                snapshot_hash="d" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "ambos",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="failed",
                discovery_error="Falha pública anterior.",
            )
        )
        db.commit()
        workspace_id = workspace.id

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    try:
        response = TestClient(app).post(
            f"/api/workspace/{workspace_id}/initial-discovery/retry"
        )
    finally:
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["workspace_id"] == workspace_id
    assert response.json()["status"] == "pending"
    assert response.json()["error"] is None
    assert waker.workspace_ids == [workspace_id]
    with sessions() as db:
        assert db.query(Workspace).count() == 1
        receipt = db.query(EntryConfirmationReceipt).one()
        assert receipt.workspace_id == workspace_id
        assert receipt.referential_revision == "rev-1"
    engine.dispose()


@pytest.mark.parametrize("legacy_specification", [None, "Aço preto, 95 cm, capacidade 150 kg."])
def test_entry_reference_projection_and_source_download_are_manifest_scoped(
    tmp_path,
    monkeypatch,
    legacy_specification,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    storage_root = tmp_path / "entry-references"
    monkeypatch.setattr(
        workspace_endpoints,
        "ENTRY_REFERENCE_STORAGE_ROOT",
        storage_root,
        raising=False,
    )
    with sessions() as db:
        criteria = {
            "objeto": "Aquisição de água mineral.",
            "sinonimos_tecnicos": ["água galão 20l"],
            "entry_reference": {
                "schema_version": 1,
                "itens": [
                    {
                        "item_key": "agua-20l",
                        "numero": 1,
                        "descricao": "Água mineral 20 litros",
                        "unidade": "galão",
                        "quantidade": None,
                        "especificacao": legacy_specification,
                        "source_refs": ["source-1"],
                        "base_oficial": None,
                        "incluir_na_pesquisa": True,
                        "confirmacao_excepcional": False,
                    }
                ],
                "fonte_ids": ["source-1"],
                "intencao_inicial": None,
            },
        }
        workspace = Workspace(
            descricao_necessidade=criteria["objeto"],
            criterios_json=json.dumps(criteria, ensure_ascii=False),
            status="fetching",
            tipo_busca="ambos",
            modo_operacao="pesquisa_precos",
            active_referential_revision="rev-1",
        )
        db.add(workspace)
        db.flush()
        db.add(
            ResearchReferentialRevision(
                workspace_id=workspace.id,
                revision_id="rev-1",
                sequence=1,
                descricao_necessidade=criteria["objeto"],
                criterios_json=json.dumps(criteria, ensure_ascii=False),
                confirmed_by="test",
            )
        )
        relative_path = f"{workspace.id}/generated-source.pdf"
        source_path = storage_root / relative_path
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_bytes(b"final source bytes")
        manifest = [
            {
                "source_id": "source-1",
                "name": "referencia.pdf",
                "sha256": sha256(b"final source bytes").hexdigest(),
                "type": "pdf",
                "size_bytes": len(b"final source bytes"),
                "coverage": {"completa": False},
                "warning": "Cobertura parcial.",
                "relative_path": relative_path,
            }
        ]
        db.add(
            EntryConfirmationReceipt(
                preparation_id="s" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json=json.dumps(manifest),
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "ambos",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        projection = client.get(f"/api/workspace/{workspace_id}/entry-reference")
        source = client.get(f"/api/workspace/{workspace_id}/entry-sources/source-1")
        foreign = client.get(f"/api/workspace/{workspace_id}/entry-sources/foreign")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert projection.status_code == 200
    body = projection.json()
    assert body["workspace_id"] == workspace_id
    assert body["referential_revision"] == "rev-1"
    assert body["objeto"] == criteria["objeto"]
    assert body["entry_reference"] == criteria["entry_reference"]
    assert body["sources"] == manifest
    assert source.status_code == 200
    assert source.content == b"final source bytes"
    assert source.headers["content-disposition"].endswith('filename="referencia.pdf"')
    assert foreign.status_code == 404
