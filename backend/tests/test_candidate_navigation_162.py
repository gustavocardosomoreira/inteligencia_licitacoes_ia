import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.db.session import Base
from app.db.session import get_db
from app.db.workspace_models import CandidateDiscoveryOccurrence, Workspace, WorkspaceCandidate
from app.api.workspace_endpoints import get_candidate_navigation_cases
from app.procurement import ExecutionClass, ProcurementAcquisition, ResourceKind, ResourceRef
from app.procurement.cache_store import SQLAlchemyProcurementCacheStore
from app.workspace_core import (
    AuthorizationDenied,
    CandidateNavigationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    WorkspaceCoreService,
)


def _session_factory(database_path=None):
    if database_path is None:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        # Concurrent sessions need separate connections to the same database.
        engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


class _NoFetchTransport:
    def __init__(self):
        self.calls = []

    def fetch(self, numero_controle_pncp, ref):
        self.calls.append((numero_controle_pncp, ref.key))
        raise AssertionError("stale utilizável não deve disparar fetch")


class _MetadataTransport:
    def __init__(self, request_session, payload):
        self._request_session = request_session
        self._payload = payload
        self.calls = []

    def fetch(self, numero_controle_pncp, ref):
        assert not self._request_session.in_transaction()
        self.calls.append((numero_controle_pncp, ref.kind))
        return dict(self._payload)


def test_prepare_base_uses_stale_parent_metadata_without_fetch_and_accepts_null_value():
    sessions = _session_factory()
    transport = _NoFetchTransport()
    procurement = ProcurementAcquisition(transport, ttl=timedelta(days=1))
    parent = "00394411000109-1-000041/2026"
    with sessions() as db:
        workspace = Workspace(id="ws-nav-stale", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title=f"Contratação {parent}",
            es_rank=1,
            valor_estimado=None,
            sigiloso=True,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="ata",
                source_entity_id=f"{parent}-000001",
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"ata"}',
                payload_json="{}",
            )
        )
        db.commit()
        old = datetime.now(timezone.utc) - timedelta(days=2)
        SQLAlchemyProcurementCacheStore.from_session(db).write_success(
            parent,
            ResourceRef(ResourceKind.METADATA),
            {
                "numeroControlePNCP": parent,
                "objetoCompra": "Aquisição de equipamentos",
                "valorTotalEstimado": None,
                "sigiloso": True,
            },
            attempted_at=old,
            fetched_at=old,
        )

        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
        )

    assert result["candidate_id"] == candidate.id
    assert result["ready"] is True
    assert result["base_state"] == "stale"
    assert result["candidate_summary"]["objeto"] == "Aquisição de equipamentos"
    assert result["candidate_summary"]["valor_estimado"] is None
    assert result["candidate_summary"]["sigiloso"] is True
    assert transport.calls == []


def test_prepare_base_for_ata_only_candidate_fetches_only_parent_metadata_without_open_transaction():
    sessions = _session_factory()
    parent = "00394411000109-1-000042/2026"
    with sessions() as db:
        workspace = Workspace(id="ws-nav-cold", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title=f"Contratação {parent}",
            es_rank=1,
            tem_resultado=False,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="ata",
                source_entity_id=f"{parent}-000001",
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"ata"}',
                payload_json='{"objeto":"somente a ata"}',
            )
        )
        db.commit()
        transport = _MetadataTransport(
            db,
            {
                "numeroControlePNCP": parent,
                "objetoCompra": "Metadado do pai",
                "valorTotalEstimado": None,
            },
        )
        procurement = ProcurementAcquisition(transport)
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )

        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
        )
        refreshed = db.get(WorkspaceCandidate, candidate.id)

    assert result["ready"] is True
    assert result["base_state"] == "fresh"
    assert result["candidate_summary"]["objeto"] == "Metadado do pai"
    assert transport.calls == [(parent, ResourceKind.METADATA)]
    assert "Metadado do pai" in (refreshed.metadata_json or "")


def test_prepare_base_accepts_confirmed_edital_discovery_without_remote_fetch():
    sessions = _session_factory()
    parent = "00394411000109-1-000043/2026"
    transport = _NoFetchTransport()
    procurement = ProcurementAcquisition(transport)
    with sessions() as db:
        workspace = Workspace(id="ws-nav-edital", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title="Edital confirmado",
            description="Objeto do edital",
            orgao_nome="Órgão confirmado",
            uf="RJ",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="edital",
                source_entity_id=parent,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json="{}",
            )
        )
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )

        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
        )

    assert result["ready"] is True
    assert result["base_state"] == "fresh"
    assert result["candidate_summary"]["title"] == "Edital confirmado"
    assert result["candidate_summary"]["objeto"] == "Objeto do edital"
    assert transport.calls == []


def test_prepare_base_returns_safe_empty_and_failed_states_without_exposing_transport_error():
    sessions = _session_factory()
    parent_empty = "00394411000109-1-000044/2026"
    parent_failed = "00394411000109-1-000045/2026"

    class StateTransport:
        def fetch(self, numero_controle_pncp, ref):
            assert ref.kind is ResourceKind.METADATA
            if numero_controle_pncp == parent_empty:
                return {}
            raise RuntimeError("secret provider detail: upstream host")

    procurement = ProcurementAcquisition(StateTransport())
    with sessions() as db:
        workspace = Workspace(id="ws-nav-states", descricao_necessidade="equipamentos", criterios_json="{}")
        empty_candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent_empty,
            title="Somente ata vazia",
            es_rank=1,
        )
        failed_candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent_failed,
            title="Somente ata falha",
            es_rank=2,
        )
        db.add_all([workspace, empty_candidate, failed_candidate])
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        context = ExecutionContext.http(workspace.id)

        empty = cases.prepare_base(db, context, workspace.id, empty_candidate.id)
        failed = cases.prepare_base(db, context, workspace.id, failed_candidate.id)

    assert empty["ready"] is False
    assert empty["base_state"] == "empty"
    assert empty["error"] == {"reason": "metadata_empty", "retryable": False}
    assert failed["ready"] is False
    assert failed["base_state"] == "failed"
    assert failed["error"] == {"reason": "pncp_metadata_failed", "retryable": True}
    assert "secret provider detail" not in str(failed)


def test_prepare_base_rejects_metadata_from_another_parent_as_safe_state():
    sessions = _session_factory()
    parent = "00394411000109-1-000046/2026"
    other_parent = "00394411000109-1-000999/2026"
    with sessions() as db:
        workspace = Workspace(id="ws-nav-identity", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title="Somente ata",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        old = datetime.now(timezone.utc) - timedelta(days=2)
        procurement = ProcurementAcquisition(_NoFetchTransport(), ttl=timedelta(days=1))
        SQLAlchemyProcurementCacheStore.from_session(db).write_success(
            parent,
            ResourceRef(ResourceKind.METADATA),
            {"numeroControlePNCP": other_parent, "objetoCompra": "Outro pai"},
            attempted_at=old,
            fetched_at=old,
        )
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )

        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
        )

    assert result["ready"] is False
    assert result["base_state"] == "failed"
    assert result["error"] == {"reason": "source_identity_mismatch", "retryable": False}


def test_prepare_base_rejects_metadata_without_validated_pncp_identity():
    sessions = _session_factory()
    parent = "00394411000109-1-000047/2026"
    with sessions() as db:
        workspace = Workspace(
            id="ws-nav-missing-identity",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title="Somente ata",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        old = datetime.now(timezone.utc) - timedelta(days=2)
        procurement = ProcurementAcquisition(_NoFetchTransport(), ttl=timedelta(days=1))
        SQLAlchemyProcurementCacheStore.from_session(db).write_success(
            parent,
            ResourceRef(ResourceKind.METADATA),
            {"objetoCompra": "Objeto sem identidade comprovada"},
            attempted_at=old,
            fetched_at=old,
        )
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )

        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace.id),
            workspace.id,
            candidate.id,
        )

    assert result["ready"] is False
    assert result["base_state"] == "failed"
    assert result["error"] == {"reason": "source_identity_mismatch", "retryable": False}


def test_prepare_base_http_exposes_canonical_navigation_envelope():
    sessions = _session_factory()
    transport = _NoFetchTransport()
    procurement = ProcurementAcquisition(transport)
    with sessions() as db:
        workspace = Workspace(id="ws-nav-http", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000047/2026",
            title="Edital HTTP",
            description="Objeto HTTP",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="edital",
                source_entity_id=candidate.numero_controle_pncp,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json="{}",
            )
        )
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_candidate_navigation_cases] = lambda: cases
        try:
            response = TestClient(app).post(
                f"/api/workspace/{workspace.id}/candidate/{candidate.id}/prepare-base"
            )
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["candidate_id"] == candidate.id
    assert response.json()["ready"] is True
    assert response.json()["candidate_summary"]["title"] == "Edital HTTP"


def test_prepare_base_maps_shared_metadata_wait_timeout_to_retryable_pending_state(tmp_path):
    sessions = _session_factory(tmp_path / "candidate-navigation.db")
    parent = "00394411000109-1-000048/2026"
    owner_started = threading.Event()
    release_owner = threading.Event()
    calls = []

    class BlockingTransport:
        def fetch(self, ncp, ref):
            calls.append((ncp, ref.kind))
            owner_started.set()
            assert release_owner.wait(timeout=3)
            return {"numeroControlePNCP": parent, "objetoCompra": "Owner"}

    acquisition = ProcurementAcquisition(
        BlockingTransport(),
        metadata_wait_timeout=0.05,
    )
    with sessions() as db:
        workspace = Workspace(
            id="ws-nav-timeout",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title="Somente ata",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        workspace_id = workspace.id
        candidate_id = candidate.id

    def run_owner():
        with sessions() as owner_db:
            acquisition.hydrate(
                owner_db,
                parent,
                [ResourceKind.METADATA],
                execution_class=ExecutionClass.BACKGROUND,
            )

    owner = threading.Thread(target=run_owner)
    owner.start()
    assert owner_started.wait(timeout=3)
    with sessions() as db:
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            acquisition,
        )
        result = cases.prepare_base(
            db,
            ExecutionContext.http(workspace_id),
            workspace_id,
            candidate_id,
        )

    assert result["ready"] is False
    assert result["base_state"] == "pending"
    assert result["error"] == {
        "reason": "shared_acquisition_timeout",
        "retryable": True,
    }
    assert calls == [(parent, ResourceKind.METADATA)]
    release_owner.set()
    owner.join(timeout=3)
    assert not owner.is_alive()


def test_prepare_base_waiter_holds_no_request_transaction_while_owner_runs(tmp_path):
    sessions = _session_factory(tmp_path / "candidate-navigation.db")
    parent = "00394411000109-1-000054/2026"
    owner_started = threading.Event()
    release_owner = threading.Event()
    calls = []

    class BlockingTransport:
        def fetch(self, ncp, ref):
            calls.append((ncp, ref.kind))
            owner_started.set()
            assert release_owner.wait(timeout=3)
            return {"numeroControlePNCP": parent, "objetoCompra": "Compartilhado"}

    acquisition = ProcurementAcquisition(
        BlockingTransport(),
        metadata_wait_timeout=2.0,
    )
    with sessions() as setup_db:
        workspace = Workspace(
            id="ws-nav-no-tx-wait",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            title="Somente ata",
            es_rank=1,
        )
        setup_db.add_all([workspace, candidate])
        setup_db.commit()
        workspace_id = workspace.id
        candidate_id = candidate.id

    def run_owner():
        with sessions() as owner_db:
            acquisition.hydrate(
                owner_db,
                parent,
                [ResourceKind.METADATA],
                execution_class=ExecutionClass.BACKGROUND,
            )

    owner = threading.Thread(target=run_owner)
    owner.start()
    assert owner_started.wait(timeout=3)

    request_db = sessions()
    transaction_released = threading.Event()

    def on_transaction_end(session, _transaction):
        if session is request_db and not session.in_transaction():
            transaction_released.set()

    event.listen(request_db, "after_transaction_end", on_transaction_end)
    cases = CandidateNavigationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        acquisition,
    )
    result_box = {}

    def run_waiter():
        result_box["result"] = cases.prepare_base(
            request_db,
            ExecutionContext.http(workspace_id),
            workspace_id,
            candidate_id,
        )

    waiter = threading.Thread(target=run_waiter)
    waiter.start()
    assert transaction_released.wait(timeout=3)
    assert waiter.is_alive()
    assert not request_db.in_transaction()
    assert calls == [(parent, ResourceKind.METADATA)]

    release_owner.set()
    owner.join(timeout=3)
    waiter.join(timeout=3)
    event.remove(request_db, "after_transaction_end", on_transaction_end)
    request_db.close()

    assert not owner.is_alive()
    assert not waiter.is_alive()
    assert result_box["result"]["ready"] is True
    assert result_box["result"]["candidate_summary"]["objeto"] == "Compartilhado"


def test_prepare_base_http_preserves_scope_errors_and_canonicalizes_alias_id():
    sessions = _session_factory()
    transport = _NoFetchTransport()
    procurement = ProcurementAcquisition(transport)
    with sessions() as db:
        own = Workspace(id="ws-nav-scope", descricao_necessidade="equipamentos", criterios_json="{}")
        foreign = Workspace(id="ws-nav-foreign", descricao_necessidade="equipamentos", criterios_json="{}")
        canonical = WorkspaceCandidate(
            workspace_id=own.id,
            numero_controle_pncp="00394411000109-1-000050/2026",
            title="Canônico",
            es_rank=1,
        )
        foreign_candidate = WorkspaceCandidate(
            workspace_id=foreign.id,
            numero_controle_pncp="00394411000109-1-000051/2026",
            title="Fora do workspace",
            es_rank=1,
        )
        db.add_all([own, foreign, canonical, foreign_candidate])
        db.flush()
        alias = WorkspaceCandidate(
            workspace_id=own.id,
            numero_controle_pncp=canonical.numero_controle_pncp,
            title="Alias histórico",
            merged_into_candidate_id=canonical.id,
        )
        db.add(alias)
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=own.id,
                candidate_id=canonical.id,
                source_type="edital",
                source_entity_id=canonical.numero_controle_pncp,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json="{}",
            )
        )
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_candidate_navigation_cases] = lambda: cases
        try:
            client = TestClient(app)
            alias_response = client.post(
                f"/api/workspace/{own.id}/candidate/{alias.id}/prepare-base"
            )
            foreign_response = client.post(
                f"/api/workspace/{own.id}/candidate/{foreign_candidate.id}/prepare-base"
            )
            invalid_response = client.post(
                f"/api/workspace/{own.id}/candidate/not-an-int/prepare-base"
            )
        finally:
            app.dependency_overrides.clear()

    assert alias_response.status_code == 200
    assert alias_response.json()["candidate_id"] == canonical.id
    assert foreign_response.status_code == 404
    assert invalid_response.status_code == 422


def test_prepare_base_http_maps_authorization_denial_to_403():
    sessions = _session_factory()

    class DenyPolicy:
        def authorize(self, *_args, **_kwargs):
            raise AuthorizationDenied("denied")

    with sessions() as db:
        workspace = Workspace(id="ws-nav-denied", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000052/2026",
            title="Negado",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            DenyPolicy(),
            ProcurementAcquisition(_NoFetchTransport()),
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_candidate_navigation_cases] = lambda: cases
        try:
            response = TestClient(app).post(
                f"/api/workspace/{workspace.id}/candidate/{candidate.id}/prepare-base"
            )
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 403


def test_prepare_base_http_returns_safe_200_envelope_for_pncp_failure():
    sessions = _session_factory()

    class FailingTransport:
        def fetch(self, _ncp, _ref):
            raise RuntimeError("private upstream detail")

    with sessions() as db:
        workspace = Workspace(id="ws-nav-http-failure", descricao_necessidade="equipamentos", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000053/2026",
            title="Somente ata",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        cases = CandidateNavigationCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            ProcurementAcquisition(FailingTransport()),
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_candidate_navigation_cases] = lambda: cases
        try:
            response = TestClient(app).post(
                f"/api/workspace/{workspace.id}/candidate/{candidate.id}/prepare-base"
            )
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["base_state"] == "failed"
    assert response.json()["error"] == {
        "reason": "pncp_metadata_failed",
        "retryable": True,
    }
    assert "private upstream detail" not in response.text
