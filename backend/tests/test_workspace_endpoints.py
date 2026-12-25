import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.session import get_db, Base
from app.api.workspace_endpoints import (
    get_candidate_decision_service,
    get_candidate_dossier_cases,
    get_document_download_service,
    get_document_export_artifact_client,
    get_document_export_service,
    get_workspace_context_service,
    get_workspace_core,
)
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.candidate_dossier import CandidateDossierCases, ProjectionBudgetExceeded
from app.domain.models import ContratacaoPNCP
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.workspace_context_service import WorkspaceContextService
from app.services.workspace_document_download import WorkspaceDocumentDownloadService
from app.services.workspace_document_export import WorkspaceDocumentExportService
from app.procurement import (
    HydrationResult,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
    get_procurement_acquisition,
)
from app.api.workspace_endpoints import WorkspaceChatRequest, workspace_chat_stream
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.services.turn_activity import TurnActivityService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.services.turn_control import turn_execution_registry
from app.workspace_core import (
    ConversationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceLifecycleCases,
    WorkspaceCoreService,
)
from tests.conversation_fakes import AllowConversationDeletionRetention
from datetime import datetime, timedelta, timezone

from sqlalchemy.pool import StaticPool

@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    yield session
    session.close()

@pytest.fixture
def mock_ingestion():
    mock = MagicMock()
    mock.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-01-01",
            modalidade_id=1,
            uf="SP"
        )
    ]
    mock.buscar_pagina_contratacoes.return_value = {
        "items": list(mock.buscar_lista_contratacoes.return_value),
        "item_positions": [1],
        "page": 1,
        "page_size": 10,
        "raw_count": 1,
        "total": 1,
        "has_more": False,
    }
    mock_meta = MagicMock()
    mock_meta.model_dump.return_value = {"objeto": "Aquisição de Água"}
    mock_meta.itens = []
    mock_meta.valorTotalEstimado = 50000.0
    mock_meta.valorTotalHomologado = None
    mock_meta.sigiloso = False
    mock.buscar_metadados_com_cache.return_value = mock_meta
    mock.obter_metadados_completos.return_value = {"objeto": "Aquisição de Água"}
    return mock

@pytest.fixture
def client(db_session, mock_ingestion):
    class MockProcurement:
        def hydrate(self, _db, ncp, resources, **_kwargs):
            results = {}
            meta = None
            for resource in resources:
                ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
                data = None
                if ref.kind == ResourceKind.METADATA:
                    meta = mock_ingestion.buscar_metadados_com_cache(ncp)
                    data = meta.model_dump() if meta else None
                    if isinstance(data, dict):
                        data = {k: v for k, v in data.items() if k not in {"itens", "items"}}
                elif ref.kind == ResourceKind.ITEMS:
                    meta = meta or mock_ingestion.buscar_metadados_com_cache(ncp)
                    data = list(getattr(meta, "itens", []) or []) if meta else []
                elif ref.kind == ResourceKind.CONTRATACAO_FILES:
                    data = mock_ingestion.buscar_arquivos_com_cache(ncp)
                state = ResourceState.EMPTY if data in (None, [], {}) else ResourceState.FRESH
                results[ref.key] = ResourceResult(
                    ref=ref,
                    state=state,
                    data=data,
                    fetched_at=datetime.now(timezone.utc),
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=results)

    procurement = MockProcurement()
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        ingestion_service=mock_ingestion,
        decision_service=decisions,
    )
    context_service = WorkspaceContextService(
        decision_service=decisions,
        procurement_acquisition=procurement,
    )
    dossier_cases = CandidateDossierCases(
        procurement_acquisition=procurement,
        decision_service=decisions,
    )
    download_service = WorkspaceDocumentDownloadService(
        workspace_core=core,
        procurement_acquisition=procurement,
    )
    export_service = WorkspaceDocumentExportService(enqueue=lambda _job_id: None)

    def override_get_db():
        yield db_session

    from main import app
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_candidate_decision_service] = lambda: decisions
    app.dependency_overrides[get_workspace_core] = lambda: core
    app.dependency_overrides[get_procurement_acquisition] = lambda: procurement
    app.dependency_overrides[get_workspace_context_service] = lambda: context_service
    app.dependency_overrides[get_candidate_dossier_cases] = lambda: dossier_cases
    app.dependency_overrides[get_document_download_service] = lambda: download_service
    app.dependency_overrides[get_document_export_service] = lambda: export_service
    
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()


def _public_conversation(client, workspace_id):
    response = client.get(f"/api/workspace/{workspace_id}/conversations")
    assert response.status_code == 200
    return response.json()[0]["id"]


def test_candidate_detail_projection_budget_failure_is_not_reported_as_not_found(client):
    class _BudgetFailureDossier:
        def candidate_details(self, *_args, **_kwargs):
            raise ProjectionBudgetExceeded("candidate detail budget exhausted")

    from main import app

    app.dependency_overrides[get_candidate_dossier_cases] = lambda: _BudgetFailureDossier()
    response = client.get("/api/workspace/ws-budget/candidate/41")

    assert response.status_code == 500
    assert "budget exhausted" in response.json()["detail"]

def test_create_and_get_workspace_endpoints(client):
    # Create workspace
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    response = client.post("/api/workspace", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    ws_id = data["id"]
    assert data["descricao_necessidade"] == "Água mineral"
    private_fields = {"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"}
    assert not private_fields.intersection(data)

    # Get workspace details
    get_res = client.get(f"/api/workspace/{ws_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == ws_id
    assert not private_fields.intersection(get_res.json())

    # Get workspace candidates
    cands_res = client.get(f"/api/workspace/{ws_id}/candidates")
    assert cands_res.status_code == 200
    cands = cands_res.json()
    assert len(cands) == 1
    assert cands[0]["numero_controle_pncp"] == "00000000000191-1-000001/2026"

def test_retired_candidate_flag_endpoint_is_not_exposed(client):
    response = client.post(
        "/api/workspace/any-workspace/flag",
        json={"candidate_id": 1},
    )
    assert response.status_code == 404


def test_legacy_workspace_triage_controls_are_retired(client):
    create_res = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {
            "objeto": "água mineral",
            "criterio_completo": "Fornecimento de água mineral",
        },
        "max_pncp_results": 10,
    })
    ws_id = create_res.json()["id"]

    responses = [
        client.patch(f"/api/workspace/{ws_id}/auto-triage", json={"enabled": True}),
        client.patch(f"/api/workspace/{ws_id}/llm-batch", json={"enabled": True, "batch_size": 5}),
        client.post(f"/api/workspace/{ws_id}/evaluate-batch", json={"limit": 10}),
    ]
    rerank_response = client.post(f"/api/workspace/{ws_id}/rerank")

    assert {response.status_code for response in responses} == {410}
    assert all(response.json()["detail"] == "Triagem automática legada aposentada" for response in responses)
    assert rerank_response.status_code == 410
    assert rerank_response.json()["detail"] == "Reranking legado aposentado"


def test_update_criteria_endpoint_requires_formal_draft_after_confirmation(client):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    patch_res = client.patch(f"/api/workspace/{ws_id}/criteria", json={
        "criterios": {"objeto": "água potável"}
    })
    assert patch_res.status_code == 409
    assert patch_res.json() == {"detail": {"code": "formal_draft_required"}}


def test_create_selected_document_export_is_durable_and_deduplicates_ids(client):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]
    cand_id = client.get(f"/api/workspace/{ws_id}/candidates").json()[0]["id"]

    response = client.post(
        f"/api/workspace/{ws_id}/document-exports",
        json={"scope": "selected", "candidate_ids": [cand_id, cand_id]},
    )

    assert response.status_code == 202
    data = response.json()
    assert data["scope"] == "selected"
    assert data["status"] == "queued"
    assert data["candidate_total"] == 1
    assert data["reused"] is False

    status = client.get(f"/api/workspace/{ws_id}/document-exports/{data['id']}")
    assert status.status_code == 200
    assert status.json()["id"] == data["id"]


def test_analyzed_document_export_uses_completed_analysis_only(client, db_session):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }
    ws_id = client.post("/api/workspace", json=payload).json()["id"]
    candidate = db_session.query(WorkspaceCandidate).filter_by(workspace_id=ws_id).one()
    state = db_session.query(CandidateDecisionState).filter_by(
        workspace_id=ws_id,
        candidate_id=candidate.id,
    ).first()
    if state is None:
        state = CandidateDecisionState(workspace_id=ws_id, candidate_id=candidate.id)
        db_session.add(state)
    state.analysis_lifecycle = "completed"
    db_session.commit()

    response = client.post(
        f"/api/workspace/{ws_id}/document-exports",
        json={"scope": "analyzed", "candidate_ids": []},
    )

    assert response.status_code == 202
    assert response.json()["candidate_total"] == 1


def test_document_export_endpoint_reports_candidate_limit(client):
    ws_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]

    response = client.post(
        f"/api/workspace/{ws_id}/document-exports",
        json={"scope": "selected", "candidate_ids": list(range(1, 52))},
    )

    assert response.status_code == 413
    assert "50" in response.json()["detail"]


def test_document_export_factory_uses_configured_candidate_limit(db_session, monkeypatch):
    from app.core.config import settings

    workspace = Workspace(
        id="workspace-configured-export-limit",
        descricao_necessidade="Equipamentos",
        criterios_json="{}",
    )
    candidates = [
        WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=f"configured-limit-{index}",
            title=f"Candidato {index}",
        )
        for index in (1, 2)
    ]
    db_session.add_all([workspace, *candidates])
    db_session.commit()
    monkeypatch.setattr(settings, "DOWNLOAD_EXPORT_MAX_CANDIDATES", 1)

    service = get_document_export_service()
    with pytest.raises(Exception) as exc_info:
        service.resolve_candidate_ids(
            db_session,
            workspace.id,
            "selected",
            [candidate.id for candidate in candidates],
        )
    assert "1" in str(exc_info.value)


def test_document_export_download_proxies_worker_artifact(client, db_session):
    ws_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]
    cand_id = client.get(f"/api/workspace/{ws_id}/candidates").json()[0]["id"]
    created = client.post(
        f"/api/workspace/{ws_id}/document-exports",
        json={"scope": "selected", "candidate_ids": [cand_id]},
    ).json()
    job = db_session.get(WorkspaceDocumentExport, created["id"])
    job.status = "completed"
    job.artifact_key = f"{job.id}.zip"
    job.filename = "selecionadas.zip"
    db_session.commit()
    expected_job_id = job.id

    class _WorkerResponse:
        headers = {"Content-Length": "7"}

    class _Artifacts:
        def open(self, job_id):
            assert job_id == expected_job_id
            assert db_session.in_transaction() is False
            return _WorkerResponse()

        def iter_content(self, _response):
            yield b"zipdata"

    from main import app
    app.dependency_overrides[get_document_export_artifact_client] = lambda: _Artifacts()

    response = client.get(f"/api/workspace/{ws_id}/document-exports/{expected_job_id}/download")

    assert response.status_code == 200
    assert response.content == b"zipdata"
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-length"] == "7"
    assert "selecionadas.zip" in response.headers["content-disposition"]


def test_download_candidate_files_zip_endpoint(client, mock_ingestion):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    cands_res = client.get(f"/api/workspace/{ws_id}/candidates")
    cand_id = cands_res.json()[0]["id"]

    # Mock candidate file listing and download
    mock_file = MagicMock()
    mock_file.model_dump.return_value = {"id": 1, "titulo": "Edital.pdf", "url": "http://example.com/edital.pdf"}
    mock_ingestion.buscar_arquivos_com_cache.return_value = [mock_file.model_dump()]
    with patch("app.services.workspace_document_download.ProcurementDocumentService.materialize", return_value="/tmp/fake_edital.pdf"), \
         patch("os.path.exists", return_value=True), \
         patch("zipfile.ZipFile.write"):
        dl_res = client.get(f"/api/workspace/{ws_id}/candidate/{cand_id}/download-files")
        assert dl_res.status_code == 200
        assert dl_res.headers["content-type"] == "application/zip"






def test_get_workspace_activity_returns_only_safe_ordered_projection(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]
    activity = TurnActivityService(db_session)
    turn_id = activity.start_turn(workspace_id, conversation_id=_public_conversation(client, workspace_id))
    activity.record_event(
        workspace_id,
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "buscar_pncp", "arguments": {"api_key": "secret"}},
        ),
    )
    activity.finish_turn(workspace_id, turn_id)

    response = client.get(f"/api/workspace/{workspace_id}/activity?turn_id={turn_id}&conversation_id={_public_conversation(client, workspace_id)}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["turn_id"] == turn_id
    assert payload["turns"][0]["id"] == turn_id
    assert payload["turns"][0]["outcome_status"] == "completed"
    assert payload["turns"][0]["started_at"] is not None
    assert payload["turns"][0]["completed_at"] is not None
    assert [item["sequence"] for item in payload["activity"]] == [0]
    assert payload["activity"][0]["id"]
    assert "step_id" not in payload["activity"][0]
    assert payload["activity"][0]["metadata"] == {"tool_name": "buscar_pncp"}
    assert "workspace_id" not in payload
    assert all("workspace_id" not in item for item in payload["turns"])
    assert all("workspace_id" not in item for item in payload["activity"])
    assert all("trajectory_id" not in item for item in payload["turns"])
    assert all("trajectory_id" not in item for item in payload["activity"])
    assert "secret" not in response.text
    assert "arguments" not in response.text


def test_workspace_activity_cursor_pages_turns_and_activity_without_duplicates(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Histórico longo",
        "criterios": {"objeto": "histórico"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Histórico longo"},
    ).json()["id"]
    service = TurnActivityService(db_session)

    for index in range(5):
        turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
        service.record_event(
            workspace_id,
            turn_id,
            AgentEvent(AgentEventType.TOOL_CALL, {"tool_name": f"tool_{index}"}),
            conversation_id=conversation_id,
        )
        service.finish_turn(workspace_id, turn_id, conversation_id=conversation_id)

    expected_turn_ids = [row.id for row in db_session.query(WorkspaceTurn)
        .filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
        .order_by(WorkspaceTurn.started_at.asc(), WorkspaceTurn.id.asc()).all()]
    expected_activity_ids = [row.id for row in db_session.query(WorkspaceTurnActivity)
        .filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
        .order_by(
            WorkspaceTurnActivity.created_at.asc(),
            WorkspaceTurnActivity.sequence.asc(),
            WorkspaceTurnActivity.id.asc(),
        ).all()]

    turns = []
    activities = []
    cursors = set()
    params = {"conversation_id": conversation_id, "limit": 2}
    while True:
        response = client.get(f"/api/workspace/{workspace_id}/activity", params=params)
        assert response.status_code == 200
        page = response.json()
        turns.extend(row["id"] for row in page["turns"])
        activities.extend(row["id"] for row in page["activity"])
        if not page["has_more"]:
            assert page["next_cursor"] is None
            break
        cursor = page["next_cursor"]
        assert isinstance(cursor, str) and cursor
        assert workspace_id not in cursor
        assert cursor not in cursors
        cursors.add(cursor)
        params["cursor"] = cursor

    assert turns == expected_turn_ids
    assert activities == expected_activity_ids
    assert len(turns) == len(set(turns))
    assert len(activities) == len(set(activities))
    assert len(cursors) == 2


def test_workspace_activity_cursor_pages_one_turn_by_sequence_and_binds_turn_filter(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Histórico de um turno",
        "criterios": {"objeto": "histórico"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Turno longo"},
    ).json()["id"]
    service = TurnActivityService(db_session)
    turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
    for index in range(5):
        service.record_event(
            workspace_id,
            turn_id,
            AgentEvent(AgentEventType.TOOL_CALL, {"tool_name": f"tool_{index}"}),
            conversation_id=conversation_id,
        )
    service.finish_turn(workspace_id, turn_id, conversation_id=conversation_id)

    other_turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
    service.record_event(
        workspace_id,
        other_turn_id,
        AgentEvent(AgentEventType.MESSAGE, {"text": "Outro turno"}),
        conversation_id=conversation_id,
    )
    service.finish_turn(workspace_id, other_turn_id, conversation_id=conversation_id)

    expected_ids = [row.id for row in db_session.query(WorkspaceTurnActivity)
        .filter_by(workspace_id=workspace_id, turn_id=turn_id)
        .order_by(WorkspaceTurnActivity.sequence.asc(), WorkspaceTurnActivity.id.asc()).all()]
    activity_ids = []
    params = {"turn_id": turn_id, "conversation_id": conversation_id, "limit": 2}
    page_number = 0
    while True:
        response = client.get(f"/api/workspace/{workspace_id}/activity", params=params)
        assert response.status_code == 200
        page = response.json()
        activity_ids.extend(item["id"] for item in page["activity"])
        if page_number == 0:
            assert [item["id"] for item in page["turns"]] == [turn_id]
        else:
            assert page["turns"] == []
        if not page["has_more"]:
            assert page["next_cursor"] is None
            break
        params["cursor"] = page["next_cursor"]
        page_number += 1

    assert activity_ids == expected_ids
    assert len(activity_ids) == len(set(activity_ids))
    assert page_number == 2

    rejected = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={
            "turn_id": other_turn_id,
            "conversation_id": conversation_id,
            "limit": 2,
            "cursor": params["cursor"],
        },
    )
    assert rejected.status_code == 400


def test_workspace_activity_cursor_keeps_advancing_turns_after_activity_is_exhausted(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Turnos sem atividade",
        "criterios": {"objeto": "histórico"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Histórico misto"},
    ).json()["id"]
    service = TurnActivityService(db_session)
    for index in range(5):
        turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
        if index < 2:
            service.record_event(
                workspace_id,
                turn_id,
                AgentEvent(AgentEventType.MESSAGE, {"text": f"Resposta {index}"}),
                conversation_id=conversation_id,
            )
        service.finish_turn(workspace_id, turn_id, conversation_id=conversation_id)

    expected_turn_ids = [row.id for row in db_session.query(WorkspaceTurn)
        .filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
        .order_by(WorkspaceTurn.started_at.asc(), WorkspaceTurn.id.asc()).all()]
    expected_activity_ids = [row.id for row in db_session.query(WorkspaceTurnActivity)
        .filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
        .order_by(
            WorkspaceTurnActivity.created_at.asc(),
            WorkspaceTurnActivity.sequence.asc(),
            WorkspaceTurnActivity.id.asc(),
        ).all()]
    turn_ids = []
    activity_ids = []
    params = {"conversation_id": conversation_id, "limit": 1}
    while True:
        response = client.get(f"/api/workspace/{workspace_id}/activity", params=params)
        assert response.status_code == 200
        page = response.json()
        turn_ids.extend(item["id"] for item in page["turns"])
        activity_ids.extend(item["id"] for item in page["activity"])
        if not page["has_more"]:
            assert page["next_cursor"] is None
            break
        params["cursor"] = page["next_cursor"]

    assert turn_ids == expected_turn_ids
    assert activity_ids == expected_activity_ids


def test_workspace_activity_rejects_cursor_from_another_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Cursor vinculado",
        "criterios": {"objeto": "cursor"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversations = [client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": f"Conversa {index}"},
    ).json()["id"] for index in range(2)]
    service = TurnActivityService(db_session)
    for conversation_id in conversations:
        for _ in range(2):
            turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
            service.record_event(
                workspace_id,
                turn_id,
                AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta"}),
                conversation_id=conversation_id,
            )
            service.finish_turn(workspace_id, turn_id, conversation_id=conversation_id)

    first_page = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversations[0], "limit": 1},
    ).json()
    assert first_page["has_more"] is True

    response = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversations[1], "limit": 1, "cursor": first_page["next_cursor"]},
    )

    assert response.status_code == 400


def test_workspace_activity_projects_safe_conversation_rows(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Atividade legada",
        "criterios": {"objeto": "atividade"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Conversa legada"},
    ).json()["id"]
    service = TurnActivityService(db_session)
    turn_id = service.start_turn(workspace_id, conversation_id=conversation_id)
    row = service.record_event(
        workspace_id,
        turn_id,
        AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta legada"}),
        conversation_id=conversation_id,
    )
    # Historical storage is read through today's serializer, not an old API.
    row.event_type = "reasoning"
    row.step_id = "raw-sdk-step-legacy"
    row.summary = "PRIVATE legacy thought"
    row.metadata_json = json.dumps({"arguments": {"api_key": "PRIVATE"}})
    db_session.commit()

    response = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversation_id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload["activity"]] == [row.id]
    assert payload["activity"][0]["conversation_id"] == conversation_id
    assert payload["activity"][0]["event_type"] == "reasoning"
    assert payload["activity"][0]["status"] == "updated"
    assert payload["activity"][0]["summary"] == "O agente atualizou o raciocínio."
    assert payload["activity"][0]["sequence"] == 0
    assert payload["activity"][0]["metadata"] == {}
    assert "step_id" not in payload["activity"][0]
    assert "PRIVATE" not in response.text and "raw-sdk-step-legacy" not in response.text


def test_workspace_activity_rejects_invalid_cursor_without_returning_a_partial_page(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Cursor inválido",
        "criterios": {"objeto": "cursor inválido"},
        "max_pncp_results": 10,
    }).json()["id"]

    response = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": _public_conversation(client, workspace_id), "cursor": "cursor-corrompido"},
    )

    assert response.status_code == 400


def test_workspace_chat_not_found(client):
    fake_id = "non-existent-ws-id"
    get_res = client.get(f"/api/workspace/{fake_id}/chat")
    assert get_res.status_code == 404

    get_res = client.get(f"/api/workspace/{fake_id}/conversations/missing/chat")
    assert get_res.status_code == 404














@pytest.mark.parametrize("outcome", ["completed", "stopped", "failed", "exception"])
def test_chat_stream_owns_durable_root_response(client, outcome):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Manutenção de elevadores",
        "criterios": {"objeto": "elevadores"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "rascunho substituído"})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Evidência", "delta": False})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": " preservada."})
        child = {
            "trajectory_id": "child-trajectory", "trajectory_kind": "child",
            "parent_trajectory_id": "root-trajectory",
        }
        yield AgentEvent(AgentEventType.MESSAGE, {**child, "text": "Texto interno do filho."})
        yield AgentEvent(AgentEventType.PIPELINE_STEP, {
            **child, "step": "agent_run", "status": "completed",
        })
        yield AgentEvent(AgentEventType.ERROR, {**child, "mensagem": "Limitação do filho"})
        if outcome == "exception":
            raise RuntimeError("Falha do transporte do provider")
        if outcome == "failed":
            yield AgentEvent(AgentEventType.ERROR, {"mensagem": "Fonte indisponível"})
        else:
            yield AgentEvent(AgentEventType.PIPELINE_STEP, {
                "step": "agent_run", "status": outcome,
            })

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        endpoint = f"/api/workspace/{workspace_id}/chat/stream"
        try:
            response = client.post(endpoint, json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})
        except (RuntimeError, ExceptionGroup):
            assert outcome == "exception"
        else:
            assert response.status_code == 200
            if outcome == "failed":
                assert "event: error" in response.text

    history = client.get(f"/api/workspace/{workspace_id}/conversations/{_public_conversation(client, workspace_id)}/chat").json()["messages"]
    assert [(row["role"], row["content"]) for row in history] == [
        ("user", "Pesquise"),
        ("assistant", "Evidência preservada."),
    ]
    turns = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": _public_conversation(client, workspace_id)}).json()["turns"]
    root = next(turn for turn in turns if not turn.get("parent_turn_id"))
    assert root["outcome_status"] == ("failed" if outcome == "exception" else outcome)


def test_workspace_chat_stream_projects_agy_events_as_sse(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Conversa SSE"},
    ).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(
            AgentEventType.MESSAGE,
            {"text": "Encontrei opções.", "delta": False},
        )
        yield AgentEvent(
            AgentEventType.MESSAGE,
            {"text": " adicionais", "delta": True},
        )
        yield AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "completed"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"client_message_id": "root-client-message", "message": "Pesquise", "conversation_id": conversation_id},
        )

    assert response.status_code == 200
    assert 'event: message' in response.text
    assert '"text": "Encontrei opções."' in response.text
    assert '"delta": false' in response.text
    assert '"text": " adicionais"' in response.text
    assert '"delta": true' in response.text
    assert 'event: pipeline_step' in response.text
    assert '"status": "completed"' in response.text
    scoped_activity = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversation_id},
    ).json()
    assert scoped_activity["turns"]
    assert scoped_activity["activity"]
    assert {item["conversation_id"] for item in scoped_activity["activity"]} == {
        conversation_id
    }


def test_workspace_chat_stream_uses_authenticated_e2e_agent_boundary(client, monkeypatch):
    monkeypatch.setenv("E2E_TEST_MODE", "true")
    monkeypatch.setenv("E2E_TEST_TOKEN", "test-secret")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "development")
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Workspace E2E",
        "criterios": {"objeto": "teste e2e"},
        "max_pncp_results": 10,
    }).json()["id"]

    response = client.post(
        f"/api/workspace/{workspace_id}/chat/stream",
        headers={
            "X-E2E-Token": "test-secret",
            "X-E2E-Scenario": "simple",
        },
        json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "olá"},
    )

    assert response.status_code == 200
    assert response.text.count('"text": "Resposta E2E única."') == 1
    assert '"step": "agent_run"' in response.text
    assert '"status": "completed"' in response.text


def test_e2e_workspace_cleanup_removes_residual_conversation_lease(
    client,
    db_session,
    monkeypatch,
):
    monkeypatch.setenv("E2E_TEST_MODE", "true")
    monkeypatch.setenv("E2E_TEST_TOKEN", "test-secret")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "development")
    headers = {"X-E2E-Token": "test-secret"}

    created = client.post(
        "/api/e2e/workspaces",
        headers=headers,
        json={"name": "Workspace E2E cleanup"},
    )
    assert created.status_code == 201
    workspace_id = created.json()["workspace_id"]
    conversation_id = created.json()["conversation_id"]
    db_session.add(
        WorkspaceConversationLease(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            lease_token="residual-e2e-lease",
            acquired_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
    )
    db_session.commit()

    deleted = client.delete(f"/api/e2e/workspaces/{workspace_id}", headers=headers)

    assert deleted.status_code == 204
    assert (
        db_session.query(WorkspaceConversationLease)
        .filter_by(workspace_id=workspace_id)
        .one_or_none()
        is None
    )


@pytest.mark.parametrize("resume", [False, True], ids=["normal", "resume"])
def test_workspace_chat_stream_projects_app_owned_child_trajectory_ids(client, resume):
    from types import SimpleNamespace
    from app.investigation.models import InvestigationTrajectoryMode
    from app.services.maestro_agent import WorkspaceAgentRuntime
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def provider_events():
        yield AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "coordenação",
                "trajectory_id": "sdk-main",
                "trajectory_kind": "main",
            },
        )
        yield AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "análise filha",
                "trajectory_id": "sdk-child",
                "trajectory_kind": "child",
                "parent_trajectory_id": "sdk-main",
            },
        )

    class ContinuationDouble:
        def can_resume(self, provider_ref):
            return provider_ref == "private-resume-ref"

        async def resume(self, **_kwargs):
            async for event in provider_events():
                yield event

    async def agy_stream(context, *, db, execution_context=None):
        if resume:
            context.metadata["investigation_trajectory_plan"] = SimpleNamespace(
                mode=InvestigationTrajectoryMode.RESUME,
                provider_trajectory_ref="private-resume-ref",
            )
            runtime = WorkspaceAgentRuntime(object(), trajectory_continuation_adapter=ContinuationDouble())
            async for event in runtime.stream_run(context):
                yield event
        else:
            async for event in provider_events():
                yield event

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})

    assert response.status_code == 200
    assert "sdk-main" not in response.text
    assert "sdk-child" not in response.text
    assert '"trajectory_kind": "child"' in response.text
    assert '"parent_turn_id":' in response.text
    assert '"trajectory_attribution": "verified"' in response.text
    frames = [json.loads(frame.split("data: ", 1)[1])
              for frame in response.text.replace("\r\n", "\n").split("\n\n")
              if frame.startswith("event: message\n")]
    root, child = frames
    assert child["turn_id"] == root["turn_id"] == root["activity"]["turn_id"]
    assert child["activity"]["turn_id"] != root["turn_id"]
    assert child["activity"]["parent_turn_id"] == root["turn_id"]
    assert child["activity"]["subagent_id"] == child["trajectory_id"]
    assert child["activity"]["trajectory_attribution"] == "verified"
    assert child["activity"]["trajectory_kind"] == "child"
    assert child["activity"]["event_type"] == child["activity"]["type"] == "message"
    assert child["activity"]["status"] == "updated"
    assert child["activity"]["summary"] == "Resposta atualizada."
    assert child["activity"]["sequence"] == 0
    assert "private-resume-ref" not in response.text
    history = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": _public_conversation(client, workspace_id)}).json()["activity"]
    by_id = {item["id"]: item for item in history}
    for frame in frames:
        assert frame["activity"] == by_id[frame["activity_id"]]


@pytest.mark.parametrize("outcome", ["stopped", "failed", "exception"])
def test_workspace_chat_stream_preserves_useful_partial_answer_on_noncompleted_run(client, outcome):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Rascunho"})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Dois preços verificados", "delta": False})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "; falta o terceiro."})
        if outcome == "exception":
            raise RuntimeError("runtime unavailable")
        if outcome == "failed":
            yield AgentEvent(AgentEventType.ERROR, {"mensagem": "Documento indisponível."})
        else:
            yield AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "stopped"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        if outcome == "exception":
            with pytest.raises(RuntimeError, match="runtime unavailable"):
                client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})
        else:
            response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})
            assert response.status_code == 200
            if outcome == "failed":
                assert "event: error" in response.text

    history = client.get(f"/api/workspace/{workspace_id}/conversations/{_public_conversation(client, workspace_id)}/chat").json()["messages"]
    assert [(row["role"], row["content"]) for row in history] == [
        ("user", "Pesquise"),
        ("assistant", "Dois preços verificados; falta o terceiro."),
    ]
    turns = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": _public_conversation(client, workspace_id)}).json()["turns"]
    assert turns[0]["outcome_status"] == ("failed" if outcome == "exception" else outcome)
    assert history[-1]["turn_id"] == turns[0]["id"]


def test_workspace_chat_stream_does_not_infer_child_from_unrelated_sdk_id(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(
            AgentEventType.MESSAGE,
            {"text": "unknown", "trajectory_id": "sdk-unknown"},
        )

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})

    assert response.status_code == 200
    assert '"trajectory_kind": "child"' not in response.text
    assert '"trajectory_attribution": "unverified"' in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "stopped", "failed"])
async def test_workspace_chat_stream_closing_client_iterator_keeps_turn_running_until_runtime_finishes(
    db_session,
    outcome,
):
    workspace = Workspace(
        id="ws-stream-disconnect",
        descricao_necessidade="Aquisição de Camisetas",
        criterios_json=json.dumps({"objeto": "camisetas"}),
        status="ready",
    )
    conversation = WorkspaceConversation(
        id="conversation-stream-disconnect",
        workspace_id=workspace.id,
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()
    decisions = CandidateDecisionService()
    service = WorkspaceCoreService(ingestion_service=MagicMock(), decision_service=decisions)
    policy = PermitAllAuthorizationPolicy()
    execution_context = ExecutionContext.http(workspace.id)
    workspace_cases = WorkspaceLifecycleCases(
        service,
        policy,
        ReferentialRevisionService(decisions),
    )
    conversation_cases = ConversationCases(
        service,
        policy,
        AllowConversationDeletionRetention(),
    )
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": f"/api/workspace/{workspace.id}/chat/stream",
            "headers": [],
            "query_string": b"",
            "path_params": {"workspace_id": workspace.id},
        }
    )
    finish_runtime = asyncio.Event()
    runtime_closed = asyncio.Event()

    async def agy_stream(_context, *, db, execution_context=None):
        try:
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "primeiro "})
            await finish_runtime.wait()
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "evento"})
            if outcome == "failed":
                yield AgentEvent(AgentEventType.ERROR, {"mensagem": "Documento indisponível."})
            else:
                yield AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {"step": "agent_run", "status": outcome},
                )
        finally:
            runtime_closed.set()

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = await workspace_chat_stream(
            workspace.id,
            WorkspaceChatRequest(
                message="Pesquise",
                conversation_id=conversation.id,
                client_message_id="disconnect-message",
            ),
            request=request,
            db=db_session,
            context_service=WorkspaceContextService(decision_service=decisions),
            workspace_cases=workspace_cases,
            conversation_cases=conversation_cases,
            execution_context=execution_context,
            authorization_policy=policy,
        )
        iterator = response.body_iterator
        first = await anext(iterator)
        assert first["event"] == "message"
        await iterator.aclose()

        assert not runtime_closed.is_set()
        db_session.expire_all()
        turn = db_session.query(WorkspaceTurn).one()
        assert turn.outcome_status == "running"
        assert turn.completed_at is None
        assert turn.execution_ready_at is None
        assert db_session.query(WorkspaceConversationLease).one_or_none() is not None
        lease_row = db_session.query(WorkspaceConversationLease).one_or_none()
        assert lease_row is not None
        assert lease_row.lease_token == turn.id
        assert turn_execution_registry.get(turn.id) is not None

        finish_runtime.set()
        await asyncio.wait_for(runtime_closed.wait(), timeout=1)
        for _ in range(50):
            db_session.expire_all()
            turn = db_session.query(WorkspaceTurn).one()
            lease_row = db_session.query(WorkspaceConversationLease).one_or_none()
            if turn.completed_at is not None and lease_row is None:
                break
            await asyncio.sleep(0.01)

    assert turn.outcome_status == outcome
    assert turn.completed_at is not None
    assert turn.execution_ready_at is not None
    assert lease_row is None
    assert turn_execution_registry.get(turn.id) is None
    assistant_messages = (
        db_session.query(WorkspaceChat)
        .filter_by(
            workspace_id=workspace.id,
            conversation_id=conversation.id,
            turn_id=turn.id,
            role="assistant",
        )
        .all()
    )
    assert len(assistant_messages) == 1
    assert assistant_messages[0].content == "primeiro evento"


@pytest.mark.parametrize(
    ("endpoint_suffix", "payload"),
    [
        ("/chat", {"message": "Pesquise"}),
        ("/agent-task", {"instruction": "Pesquise"}),
    ],
)
def test_removed_non_streaming_routes_cannot_start_a_parallel_agent(
    client,
    endpoint_suffix,
    payload,
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        response = client.post(f"/api/workspace/{workspace_id}{endpoint_suffix}", json=payload)
        assert response.status_code == 404
        agent_service.assert_not_called()


def test_workspace_chat_stream_redacts_thoughts_and_tool_payloads(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.THOUGHT, {
            "text": "segredo interno", "trajectory_id": "sdk-main-checkpoint", "trajectory_kind": "main",
        })
        yield AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "buscar_pncp", "call_id": "provider-signature", "arguments": {"api_key": "secret"}},
        )
        yield AgentEvent(AgentEventType.TOOL_RESULT, {"tool_name": "buscar_pncp", "call_id": "provider-signature", "result": {"secret": "secret"}})
        yield AgentEvent(AgentEventType.CHECKPOINT, {
            "checkpoint_id": "public-input", "pergunta": "Qual escopo?",
            "opcoes": [{"id": "full", "label": "Completo", "secret": "secret"}],
            "interaction": {"private": "secret"},
            "trajectory_id": "sdk-child-checkpoint", "trajectory_kind": "child",
            "parent_trajectory_id": "sdk-main-checkpoint",
        })

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"},
        )

    assert response.status_code == 200
    assert "segredo interno" not in response.text
    assert "provider-signature" not in response.text
    assert "api_key" not in response.text
    assert '"secret"' not in response.text
    frames = [json.loads(frame.split("data: ", 1)[1])
              for frame in response.text.replace("\r\n", "\n").split("\n\n")
              if frame.startswith(("event: thought\n", "event: tool_call\n", "event: tool_result\n"))]
    thought, started, completed = frames
    # Reasoning is now classified in the public envelope, while its private
    # text stays absent by default. Assert content safety, not the old shape.
    assert "text" not in thought
    assert thought["activity"]["event_type"] == "reasoning"
    assert thought["activity"]["summary"] == "O agente atualizou o raciocínio."
    assert thought["activity"]["metadata"] == {"trajectory_attribution": "verified"}
    assert [frame["activity"]["status"] for frame in (started, completed)] == ["started", "completed"]
    assert started["activity"]["id"] == completed["activity"]["id"]
    assert started["activity"]["sequence"] == completed["activity"]["sequence"] == 1
    assert all("step_id" not in frame["activity"] for frame in frames)
    history = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": _public_conversation(client, workspace_id)}).json()["activity"]
    assert next(item for item in history if item["id"] == completed["activity_id"]) == completed["activity"]
    checkpoint = next(json.loads(frame.split("data: ", 1)[1])
                      for frame in response.text.replace("\r\n", "\n").split("\n\n")
                      if frame.startswith("event: checkpoint\n"))
    assert checkpoint["pergunta"] == checkpoint["activity"]["summary"] == "Qual escopo?"
    assert checkpoint["checkpoint_id"] == "public-input"
    assert checkpoint["opcoes"] == [{"id": "full", "label": "Completo"}]
    assert checkpoint["activity"]["metadata"] == {
        "checkpoint_id": "public-input", "options": [{"id": "full", "label": "Completo"}],
        "trajectory_attribution": "verified",
    }
    assert checkpoint["activity"]["status"] == "awaiting_input"
    assert checkpoint["activity"]["parent_turn_id"] == checkpoint["turn_id"]
    assert "sdk-child-checkpoint" not in response.text
    assert next(item for item in history if item["id"] == checkpoint["activity_id"]) == checkpoint["activity"]


def test_workspace_chat_stream_exposes_bounded_provider_reasoning_only_when_requested(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Reasoning detalhado"},
    ).json()["id"]
    provider_reasoning = "Comparando critérios visíveis do provedor."

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.THOUGHT, {"text": provider_reasoning})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta final", "delta": True})
        yield AgentEvent(
            AgentEventType.PIPELINE_STEP,
            {"step": "agent_run", "status": "completed"},
        )

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"client_message_id": "root-client-message",
                "message": "Pesquise",
                "conversation_id": conversation_id,
                "show_reasoning": True,
            },
        )

    assert response.status_code == 200
    thought_frame = next(
        frame for frame in response.text.split("\r\n\r\n")
        if frame.startswith("event: thought")
    )
    assert provider_reasoning in thought_frame
    assert '"summary": "O agente atualizou o raciocínio."' in thought_frame

    activity = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversation_id},
    ).json()["activity"]
    reasoning_rows = [item for item in activity if item["event_type"] == "reasoning"]
    assert len(reasoning_rows) == 1
    assert reasoning_rows[0]["summary"] == "O agente atualizou o raciocínio."
    assert provider_reasoning not in json.dumps(reasoning_rows, ensure_ascii=False)


@pytest.mark.parametrize("with_step_ids", [True, False])
def test_workspace_chat_stream_preserves_thinking_steps_around_a_tool(client, with_step_ids):
    from types import SimpleNamespace
    from google.antigravity import types as agy_types
    from app.services.maestro_agent import WorkspaceAgentRuntime

    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Pesquisa de elevador",
        "criterios": {"objeto": "elevador"},
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Atividade ordenada"},
    ).json()["id"]
    steps = [
        SimpleNamespace(type=agy_types.StepType.THINKING, trajectory_id="sdk-main",
                        step_index=1 if with_step_ids else None, thinking_delta="Texto A"),
        SimpleNamespace(type=agy_types.StepType.THINKING, trajectory_id="sdk-main",
                        step_index=1 if with_step_ids else None, thinking_delta=" completo"),
        SimpleNamespace(type=agy_types.StepType.TOOL_CALL, trajectory_id="sdk-main",
                        step_index=2, tool_calls=[agy_types.ToolCall(
                            name="listar_candidatos", id="private-call", args={"secret": "PRIVATE"},
                        )]),
        SimpleNamespace(type=agy_types.StepType.THINKING, trajectory_id="sdk-main",
                        step_index=3 if with_step_ids else None, thinking_delta="Texto B"),
    ]

    async def agy_stream(_context, *, db, execution_context=None):
        for step in steps:
            for event in WorkspaceAgentRuntime._events_for_step(step):
                yield event
        yield AgentEvent(AgentEventType.THOUGHT, {
            "trajectory_id": "sdk-main", "text": "Texto B completo", "delta": False,
            **({"step_id": "agy:sdk-main:3"} if with_step_ids else {}),
        })
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta final"})
        yield AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "completed"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"client_message_id": "root-client-message",
            "message": "Pesquise", "conversation_id": conversation_id, "show_reasoning": True,
        })

    assert response.status_code == 200
    frames = [json.loads(frame.split("data: ", 1)[1])
              for frame in response.text.replace("\r\n", "\n").split("\n\n")
              if frame.startswith(("event: thought\n", "event: tool_call\n"))]
    assert [frame.get("text") for frame in frames] == [
        "Texto A", " completo", None, "Texto B", "Texto B completo",
    ]
    assert frames[4]["delta"] is False
    assert frames[3]["activity_id"] == frames[4]["activity_id"]
    assert frames[0]["activity_id"] == frames[1]["activity_id"]
    assert frames[0]["activity_id"] != frames[3]["activity_id"]
    assert all("step_id" not in frame for frame in frames)
    assert "agy:sdk-main:" not in response.text
    assert frames[0]["sequence"] < frames[2]["sequence"] < frames[3]["sequence"]
    assert "PRIVATE" not in response.text and "private-call" not in response.text

    assert [(frame["activity"]["event_type"], frame["activity"]["status"],
             frame["activity"]["summary"], frame["activity"]["sequence"])
            for frame in frames] == [
        ("reasoning", "progress", "O agente atualizou o raciocínio.", 0),
        ("reasoning", "progress", "O agente atualizou o raciocínio.", 0),
        ("tool", "started", "listar_candidatos em execução.", 1),
        ("reasoning", "progress", "O agente atualizou o raciocínio.", 2),
        ("reasoning", "progress", "O agente atualizou o raciocínio.", 2),
    ]

    activity = client.get(f"/api/workspace/{workspace_id}/activity", params={
        "conversation_id": conversation_id,
    }).json()["activity"]
    segments = [item for item in activity if item["event_type"] in {"reasoning", "tool"}]
    assert [item["event_type"] for item in segments] == ["reasoning", "tool", "reasoning"]
    assert [item["id"] for item in segments] == [frames[index]["activity_id"] for index in (0, 2, 3)]
    by_id = {item["id"]: item for item in activity}
    for frame in frames:
        assert frame["activity"] == by_id[frame["activity_id"]]
    assert all("step_id" not in item for item in activity)
    assert "agy:sdk-main:" not in json.dumps(activity)
    assert "Texto A" not in json.dumps(activity) and "Texto B" not in json.dumps(activity)
    history = client.get(f"/api/workspace/{workspace_id}/conversations/{conversation_id}/chat").json()
    assert history["messages"][-1]["content"] == "Resposta final"
    assert "reasoning" not in history["messages"][-1]


def test_workspace_chat_stream_persists_reasoning_once_while_streaming_every_delta(
    client, monkeypatch
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Reasoning fragmentado"},
    ).json()["id"]
    fragments = [f"fragmento-{index}" for index in range(8)]
    persisted_thoughts = 0
    original_record_event = TurnActivityService.record_event

    def counting_record_event(self, workspace_id, turn_id, event, **kwargs):
        nonlocal persisted_thoughts
        if event.event_type is AgentEventType.THOUGHT:
            persisted_thoughts += 1
        return original_record_event(self, workspace_id, turn_id, event, **kwargs)

    monkeypatch.setattr(TurnActivityService, "record_event", counting_record_event)

    async def agy_stream(_context, *, db, execution_context=None):
        for fragment in fragments:
            yield AgentEvent(
                AgentEventType.THOUGHT,
                {
                    "text": fragment,
                    "trajectory_id": "sdk-main-reasoning-burst",
                    "trajectory_kind": "main",
                },
            )
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Resposta final", "delta": True})
        yield AgentEvent(
            AgentEventType.PIPELINE_STEP,
            {"step": "agent_run", "status": "completed"},
        )

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"client_message_id": "root-client-message",
                "message": "Pesquise",
                "conversation_id": conversation_id,
                "show_reasoning": True,
            },
        )

    assert response.status_code == 200
    assert response.text.count("event: thought") == len(fragments)
    assert all(fragment in response.text for fragment in fragments)
    assert persisted_thoughts == 1

    activity = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversation_id},
    ).json()["activity"]
    reasoning_rows = [item for item in activity if item["event_type"] == "reasoning"]
    assert len(reasoning_rows) == 1
    assert reasoning_rows[0]["summary"] == "O agente atualizou o raciocínio."
    assert not any(fragment in json.dumps(reasoning_rows, ensure_ascii=False) for fragment in fragments)




def test_workspace_chat_stream_rejects_a_concurrent_default_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_initial_conversation(db_session, workspace_id)
    db_session.commit()
    db_session.add(WorkspaceConversationLease(
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        lease_token="other-turn",
        acquired_at=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    ))
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/chat/stream",
        json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Esta mensagem é concorrente."},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Já existe um turno ativo nesta conversa."}


def test_workspace_chat_does_not_reclaim_terminal_turn_lease_before_release(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_initial_conversation(db_session, workspace_id)
    terminal_turn = WorkspaceTurn(
        id="terminal-turn-awaiting-lease-release",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="completed",
    )
    db_session.add_all([
        terminal_turn,
        WorkspaceConversationLease(
            workspace_id=workspace_id,
            conversation_id=conversation.id,
            lease_token=terminal_turn.id,
            acquired_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        ),
    ])
    db_session.commit()

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Sucessor concluído"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Continue no turno sucessor."},
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Já existe um turno ativo nesta conversa."}


def test_workspace_chat_allows_a_different_conversation_while_first_is_active(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    second = client.post(
        f"/api/workspace/{workspace_id}/conversations",
        json={"title": "Conversa B"},
    ).json()
    first = (
        db_session.query(WorkspaceConversation)
        .filter_by(workspace_id=workspace_id)
        .order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc())
        .first()
    )
    service = WorkspaceCoreService()
    assert service.acquire_conversation_lease(
        db_session, workspace_id, "turn-a-lease", first.id
    )
    turn_a = TurnActivityService(db_session).start_turn(
        workspace_id, conversation_id=first.id
    )

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "B concluída"})

    try:
        with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
            agent_service.return_value.stream_run = agy_stream
            response = client.post(
                f"/api/workspace/{workspace_id}/chat/stream",
                json={"client_message_id": "root-client-message", "message": "Execute B", "conversation_id": second["id"]},
            )

        assert response.status_code == 200
        assert '"text": "B concluída"' in response.text
        assert db_session.query(WorkspaceTurn).filter_by(
            workspace_id=workspace_id,
            conversation_id=first.id,
            id=turn_a,
        ).one().outcome_status == "running"
    finally:
        TurnActivityService(db_session).finish_turn(
            workspace_id,
            turn_a,
            status="stopped",
            conversation_id=first.id,
        )
        service.release_conversation_lease(
            db_session,
            workspace_id,
            "turn-a-lease",
            conversation_id=first.id,
        )


def test_workspace_chat_releases_its_lease_after_completion(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "ok"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"},
        )

    assert response.status_code == 200
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace_id
    ).one_or_none() is None
    turn = db_session.query(WorkspaceTurn).filter_by(workspace_id=workspace_id).one()
    assert turn.execution_ready_at is not None




def test_stream_provider_exception_is_finalized_as_failed_and_releases_readiness(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        raise RuntimeError("provider stream failed")
        yield None

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        with pytest.raises(RuntimeError, match="provider stream failed"):
            client.post(
                f"/api/workspace/{workspace_id}/chat/stream",
                json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"},
            )

    turn = db_session.query(WorkspaceTurn).filter_by(workspace_id=workspace_id).one()
    assert turn.outcome_status == "failed"
    assert turn.execution_ready_at is not None
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace_id
    ).one_or_none() is None


def test_workspace_chat_surfaces_missing_sdk_state_and_releases_lease(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation_id = _public_conversation(client, workspace_id)
    db_session.query(WorkspaceConversation).filter_by(id=conversation_id).one().sdk_conversation_id = "f" * 32
    db_session.commit()

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.ERROR, {"mensagem": "Sessão AGY não encontrada."})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Retome"},
        )

    assert response.status_code == 200
    assert "event: error" in response.text
    assert "A execução encontrou um erro." in response.text
    assert "Sessão AGY não encontrada." not in response.text
    assert (
        db_session.query(WorkspaceTurn)
        .filter_by(workspace_id=workspace_id)
        .one()
        .outcome_status
        == "failed"
    )
    assert db_session.query(WorkspaceTurn).filter_by(
        workspace_id=workspace_id
    ).one().execution_ready_at is not None
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace_id
    ).one_or_none() is None






def test_workspace_chat_stream_rejects_an_invalid_saved_agent_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    db_session.query(WorkspaceConversation).filter_by(id=_public_conversation(client, workspace_id)).one().sdk_conversation_id = "legacy-id"
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/chat/stream",
        json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A conversa salva do agente é inválida e não pode ser retomada."
    }


def test_turn_cancel_endpoint_invokes_live_control(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/conversations")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn_id = TurnActivityService(db_session).start_turn(
        workspace_id, conversation_id=conversation.id
    )
    control = turn_execution_registry.register(workspace_id, turn_id)

    response = client.post(f"/api/workspace/{workspace_id}/turns/{turn_id}/cancel")

    assert response.status_code == 202
    assert response.json() == {
        "turn_id": turn_id,
        "status": "cancel_requested",
        "ready_for_next_run": False,
    }
    assert control.cancel_requested is True
    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "running"
    assert turn.execution_ready_at is None
    turn_execution_registry.unregister(turn_id)


@pytest.mark.asyncio
async def test_stream_readiness_waits_for_consumer_finalization_and_lease_release(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_initial_conversation(db_session, workspace_id)
    db_session.commit()
    cases = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        AllowConversationDeletionRetention(),
    )
    context = ExecutionContext.system(workspace_id, subject="readiness-test")
    sessions = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    lease = acquire_workspace_lease(
        cases, context, db_session, workspace_id, conversation.id
    )
    with sessions() as activity_db:
        TurnActivityService(activity_db).start_turn(
            workspace_id,
            conversation_id=conversation.id,
            turn_id=lease.token,
        )

    cleanup_started = asyncio.Event()
    allow_cleanup = asyncio.Event()

    async def source():
        try:
            yield {"event": "message", "data": "partial"}
        finally:
            with sessions() as activity_db:
                TurnActivityService(activity_db).finish_turn(
                    workspace_id,
                    lease.token,
                    status="stopped",
                    conversation_id=conversation.id,
                )
            cleanup_started.set()
            await allow_cleanup.wait()
            lease.mark_consumer_finalized("stopped")

    stream = leased_event_stream(lease, source())
    assert await asyncio.wait_for(anext(stream), timeout=1) == {
        "event": "message",
        "data": "partial",
    }
    readiness_task = asyncio.create_task(anext(stream))
    await asyncio.wait_for(cleanup_started.wait(), timeout=1)
    with sessions() as activity_db:
        turn = activity_db.query(WorkspaceTurn).filter_by(id=lease.token).one()
        assert turn.outcome_status == "stopped"
        assert turn.execution_ready_at is None
        assert activity_db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            conversation_id=conversation.id,
            lease_token=lease.token,
        ).one_or_none() is not None
    with sessions() as competing_db:
        assert not WorkspaceCoreService().acquire_conversation_lease(
            competing_db, workspace_id, "competing-owner", conversation.id
        )
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(asyncio.shield(readiness_task), timeout=0.01)
    assert not readiness_task.done()

    allow_cleanup.set()
    readiness_event = await asyncio.wait_for(readiness_task, timeout=1)
    assert readiness_event["event"] == "execution_readiness"
    readiness_payload = json.loads(readiness_event["data"])
    assert readiness_payload == {
        "turn_id": lease.token,
        "outcome_status": "stopped",
        "consumer_finalized": True,
        "consumer_cleanup_succeeded": True,
        "ready_for_next_run": True,
        "lease_lost": False,
        "reason": None,
    }
    with sessions() as activity_db:
        turn = activity_db.query(WorkspaceTurn).filter_by(id=lease.token).one()
        assert turn.execution_ready_at is not None
        assert activity_db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            conversation_id=conversation.id,
        ).one_or_none() is None
    activity_response = client.get(
        f"/api/workspace/{workspace_id}/activity?turn_id={lease.token}&conversation_id={conversation.id}"
    )
    assert activity_response.status_code == 200
    public_turn = activity_response.json()["turns"][0]
    assert public_turn["ready_for_next_run"] is True
    assert public_turn["execution_ready_at"] is not None
    with sessions() as successor_db:
        assert WorkspaceCoreService().acquire_conversation_lease(
            successor_db, workspace_id, "successor-owner", conversation.id
        )
        successor_turn = TurnActivityService(successor_db).start_turn(
            workspace_id,
            conversation_id=conversation.id,
            turn_id="successor-owner",
        )
        TurnActivityService(successor_db).finish_turn(
            workspace_id,
            successor_turn,
            status="stopped",
            conversation_id=conversation.id,
        )
        assert WorkspaceCoreService().release_conversation_lease(
            successor_db,
            workspace_id,
            "successor-owner",
            conversation.id,
            confirm_readiness=True,
        )
    await stream.aclose()


def test_turn_input_endpoint_explains_process_restart_limitation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/conversations")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn = WorkspaceTurn(
        id="turn-awaiting-restart",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="awaiting_input",
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(turn)
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/turns/{turn.id}/input",
        json={"checkpoint_id": "input-checkpoint", "answer": "continuar"},
    )

    assert response.status_code == 409
    assert "reinício" in response.json()["detail"]


def test_turn_input_endpoint_answers_the_live_generic_interaction(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/conversations")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn = WorkspaceTurn(
        id="turn-live-input",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="awaiting_input",
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(turn)
    db_session.commit()
    control = turn_execution_registry.register(workspace_id, turn.id)
    control.answer = AsyncMock(return_value=True)

    response = client.post(
        f"/api/workspace/{workspace_id}/turns/{turn.id}/input",
        json={"checkpoint_id": "input-live", "answer": "continuar"},
    )

    assert response.status_code == 200
    assert response.json() == {"turn_id": turn.id, "status": "accepted"}
    control.answer.assert_awaited_once_with(
        "input-live",
        "continuar",
        selected_option_ids=None,
        freeform_response=None,
    )
    turn_execution_registry.unregister(turn.id)


def test_legacy_turn_steering_endpoint_is_retired_without_queue_or_turn_side_effects(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/conversations")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn_id = TurnActivityService(db_session).start_turn(
        workspace_id, conversation_id=conversation.id
    )
    db_session.add(WorkspaceConversationLease(
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        lease_token=turn_id,
        acquired_at=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    ))
    db_session.commit()
    response = client.post(
        f"/api/workspace/{workspace_id}/turns/{turn_id}/steering",
        json={
            "message": "Priorize prazo de entrega.",
            "client_message_id": "steer-live-http",
        },
    )

    assert response.status_code == 404
    assert db_session.query(WorkspaceTurn).filter_by(
        workspace_id=workspace_id,
        conversation_id=conversation.id,
    ).count() == 1
    leases = db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace_id,
        conversation_id=conversation.id,
    ).all()
    assert len(leases) == 1
    assert leases[0].lease_token == turn_id

def test_workspace_get_omits_stored_reasoning_preserving_child_activity(client, db_session):
    """A pre-server-owned assistant row is still readable alongside child activity."""
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Atividade legada",
        "criterios": {"objeto": "atividade"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {
            "text": "Resposta legada", "trajectory_id": "sdk-main", "trajectory_kind": "main",
        })
        yield AgentEvent(AgentEventType.THOUGHT, {
            "text": "Raciocínio da filha", "trajectory_id": "sdk-child",
            "trajectory_kind": "child", "parent_trajectory_id": "sdk-main",
        })
        yield AgentEvent(AgentEventType.THOUGHT, {
            "text": "Raciocínio da raiz", "trajectory_id": "sdk-main", "trajectory_kind": "main",
        })

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"conversation_id": _public_conversation(client, workspace_id), "client_message_id": "root-client-message", "message": "Pesquise"})
    assert response.status_code == 200
    # Historical writer (before f6ff3a1) saved both turn_id and reasoning on WorkspaceChat.
    # Model that retained row in the test database; today's writer does not save thoughts.
    row = db_session.query(WorkspaceChat).filter_by(workspace_id=workspace_id, role="assistant").one()
    row.reasoning = "Comparei os critérios."
    db_session.commit()
    chat = client.get(f"/api/workspace/{workspace_id}/conversations/{_public_conversation(client, workspace_id)}/chat").json()
    timeline = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": _public_conversation(client, workspace_id)}).json()
    assistant = next(message for message in chat["messages"] if message["role"] == "assistant")
    child, root = [item for item in timeline["activity"] if item["event_type"] == "reasoning"]
    assert "reasoning" not in assistant
    assert child["trajectory_kind"] == "child"
    assert child["trajectory_attribution"] == "verified"
    assert child["parent_turn_id"] == root["turn_id"] == assistant["turn_id"]
    assert child["turn_id"] != root["turn_id"]
    assert child["summary"] == root["summary"] == "O agente atualizou o raciocínio."
    assert "step_id" not in child and "step_id" not in root


def test_public_conversation_contract_requires_real_ids(client):
    workspace_id = client.post("/api/workspace", json={"descricao_necessidade": "Objeto", "criterios": {"objeto": "objeto"}, "max_pncp_results": 10}).json()["id"]
    base = f"/api/workspace/{workspace_id}"
    conversation_id = _public_conversation(client, workspace_id)
    assert conversation_id != "default"
    assert client.get(f"{base}/activity").status_code == 422
    assert client.get(f"{base}/activity", params={"conversation_id": "default"}).status_code == 404
    assert client.get(f"{base}/conversations/default/chat").status_code == 404
    assert client.post(f"{base}/chat/stream", json={"message": "x", "conversation_id": conversation_id}).status_code == 422
    assert client.post(f"{base}/chat/stream", json={"message": "x", "client_message_id": "x"}).status_code == 422
    assert client.post(f"{base}/chat/stream", json={"message": "x", "client_message_id": "x", "conversation_id": "default"}).status_code == 404
    assert client.get(f"{base}/chat").status_code == 404
    assert client.post(f"{base}/chat", json={}).status_code == 404
    assert client.post(f"{base}/agent-task", json={}).status_code == 404
    assert client.put(f"{base}/conversations/{conversation_id}/chat", json={}).status_code == 405
    history = client.get(f"{base}/conversations/{conversation_id}/chat").json()
    assert history == {"conversation_id": conversation_id, "messages": []}
