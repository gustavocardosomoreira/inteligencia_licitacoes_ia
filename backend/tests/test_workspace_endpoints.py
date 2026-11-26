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
    get_workspace_context_service,
    get_workspace_core,
)
from app.candidate_dossier import CandidateDossierCases, ProjectionBudgetExceeded
from app.domain.models import ContratacaoPNCP
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.workspace_context_service import WorkspaceContextService
from app.services.workspace_document_download import WorkspaceDocumentDownloadService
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
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
    WorkspaceTurnActivity,
    WorkspaceTurnSteering,
)
from app.investigation.persistence import WorkspaceInvestigation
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
    
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()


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

    # Get workspace details
    get_res = client.get(f"/api/workspace/{ws_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == ws_id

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


def test_update_criteria_endpoint(client):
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
    assert patch_res.status_code == 200
    assert "água potável" in patch_res.json()["criterios_json"]


def test_download_all_files_zip_endpoint(client, mock_ingestion):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    # Mock candidate file listing and download
    mock_file = MagicMock()
    mock_file.model_dump.return_value = {"id": 1, "titulo": "Edital.pdf", "url": "http://example.com/edital.pdf"}
    mock_ingestion.buscar_arquivos_com_cache.return_value = [mock_file.model_dump()]
    with patch("app.services.workspace_document_download.ProcurementDocumentService.materialize", return_value="/tmp/fake_edital.pdf"), \
         patch("os.path.exists", return_value=True), \
         patch("zipfile.ZipFile.write"):
        dl_res = client.get(f"/api/workspace/{ws_id}/download-all-files")
        assert dl_res.status_code == 200
        assert dl_res.headers["content-type"] == "application/zip"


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


@pytest.mark.parametrize("named_route", [False, True])
def test_browser_snapshot_cannot_create_an_answer_for_a_running_turn(client, db_session, named_route):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().get_conversation(db_session, workspace_id)
    turn_id = TurnActivityService(db_session).start_turn(workspace_id, conversation_id=conversation.id)
    chat_url = f"/api/workspace/{workspace_id}/chat"
    if named_route:
        chat_url = f"/api/workspace/{workspace_id}/conversations/{conversation.id}/chat"
    response = client.put(chat_url, json={
        "sdk_conversation_id": "a" * 32,
        "messages": [
            {"role": "user", "content": "Pesquise", "turn_id": turn_id},
            {"role": "assistant", "content": "Erro: network disconnected", "turn_id": turn_id},
        ],
    })
    assert response.status_code == 200
    history = client.get(chat_url).json()
    assert history["sdk_conversation_id"] == "a" * 32
    assert [(row["role"], row["content"]) for row in history["messages"]] == [("user", "Pesquise")]
    turns = client.get(f"/api/workspace/{workspace_id}/activity", params={"conversation_id": conversation.id}).json()["turns"]
    assert turns[0]["outcome_status"] == "running"
    assert turns[0]["completed_at"] is None


def test_get_and_put_workspace_chat_endpoints(client, db_session):
    # 1. Create workspace
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    assert create_res.status_code == 200
    ws_id = create_res.json()["id"]

    # Set up a durable turn; only the backend can publish its assistant row.
    conversation = WorkspaceCoreService().get_conversation(db_session, ws_id)
    TurnActivityService(db_session).start_turn(
        ws_id, conversation_id=conversation.id, turn_id="turn-assistant-1"
    )

    # 2. GET empty chat
    get_res = client.get(f"/api/workspace/{ws_id}/chat")
    assert get_res.status_code == 200
    chat_data = get_res.json()
    assert chat_data["sdk_conversation_id"] is None
    assert chat_data["messages"] == []

    # 3. PUT save chat history and sdk_conversation_id
    put_payload = {
        "sdk_conversation_id": "a" * 32,
        "messages": [
            {"role": "user", "content": "Olá, qual a necessidade?"},
            {
                "role": "assistant",
                "content": "A necessidade é Água mineral.",
                "reasoning": "Comparei a pergunta com o contexto do workspace.",
                "turn_id": "turn-assistant-1",
            }
        ]
    }
    put_res = client.put(f"/api/workspace/{ws_id}/chat", json=put_payload)
    assert put_res.status_code == 200
    put_data = put_res.json()
    assert put_data["sdk_conversation_id"] == "a" * 32
    assert len(put_data["messages"]) == 1
    WorkspaceCoreService().upsert_workspace_assistant_turn_message(
        db_session, ws_id, conversation.id, "turn-assistant-1", "A necessidade é Água mineral."
    )

    # 4. GET saved chat history
    get_res2 = client.get(f"/api/workspace/{ws_id}/chat")
    assert get_res2.status_code == 200
    chat_data2 = get_res2.json()
    assert chat_data2["sdk_conversation_id"] == "a" * 32
    assert len(chat_data2["messages"]) == 2
    assert chat_data2["messages"][0]["role"] == "user"
    assert chat_data2["messages"][0]["content"] == "Olá, qual a necessidade?"
    assert chat_data2["messages"][1]["role"] == "assistant"
    assert chat_data2["messages"][1]["reasoning"] is None
    assert chat_data2["messages"][1]["turn_id"] == "turn-assistant-1"
    assert chat_data2["messages"][0]["reasoning"] is None

    # 5. PUT replace browser-owned chat history while preserving the durable
    # assistant projection already associated with a real server turn.
    put_payload_replace = {
        "sdk_conversation_id": "b" * 32,
        "messages": [
            {"role": "user", "content": "Mensagem nova única"},
            {"role": "assistant", "content": "Erro: network disconnected", "turn_id": "turn-assistant-1"},
        ]
    }
    put_res2 = client.put(f"/api/workspace/{ws_id}/chat", json=put_payload_replace)
    assert put_res2.status_code == 200
    
    get_res3 = client.get(f"/api/workspace/{ws_id}/chat")
    assert get_res3.status_code == 200
    chat_data3 = get_res3.json()
    assert chat_data3["sdk_conversation_id"] == "b" * 32
    assert len(chat_data3["messages"]) == 2
    assert chat_data3["messages"][0]["role"] == "assistant"
    assert chat_data3["messages"][0]["content"] == "A necessidade é Água mineral."
    assert chat_data3["messages"][0]["turn_id"] == "turn-assistant-1"
    assert chat_data3["messages"][1]["role"] == "user"
    assert chat_data3["messages"][1]["content"] == "Mensagem nova única"


def test_get_workspace_activity_returns_only_safe_ordered_projection(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10,
    }).json()["id"]
    activity = TurnActivityService(db_session)
    turn_id = activity.start_turn(workspace_id, conversation_id="a" * 32)
    activity.record_event(
        workspace_id,
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "buscar_pncp", "arguments": {"api_key": "secret"}},
        ),
    )
    activity.finish_turn(workspace_id, turn_id)

    response = client.get(f"/api/workspace/{workspace_id}/activity?turn_id={turn_id}")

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


def test_workspace_activity_includes_legacy_rows_scoped_through_their_turn(client, db_session):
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
    row.conversation_id = None
    db_session.commit()

    response = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"conversation_id": conversation_id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload["activity"]] == [row.id]
    assert payload["activity"][0]["conversation_id"] == conversation_id


def test_workspace_activity_rejects_invalid_cursor_without_returning_a_partial_page(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Cursor inválido",
        "criterios": {"objeto": "cursor inválido"},
        "max_pncp_results": 10,
    }).json()["id"]

    response = client.get(
        f"/api/workspace/{workspace_id}/activity",
        params={"cursor": "cursor-corrompido"},
    )

    assert response.status_code == 400


def test_workspace_chat_not_found(client):
    fake_id = "non-existent-ws-id"
    get_res = client.get(f"/api/workspace/{fake_id}/chat")
    assert get_res.status_code == 404

    put_res = client.put(f"/api/workspace/{fake_id}/chat", json={"messages": []})
    assert put_res.status_code == 404


@pytest.mark.skip(reason="Superseded by the AGY runtime contract tests below.")
def test_post_workspace_chat_metadata_query(client):
    # 1. Create workspace
    create_res = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10
    })
    assert create_res.status_code == 200
    ws_id = create_res.json()["id"]

    # 2. Mock RouterLLM to return stats-aware answer
    with patch("app.llm.router.RouterLLM.invoke") as mock_invoke:
        mock_response = MagicMock()
        mock_response.content = "Foram encontrados 1 candidatos no workspace 'Aquisição de Camisetas'."
        mock_invoke.return_value = mock_response

        chat_res = client.post(f"/api/workspace/{ws_id}/chat", json={
            "message": "Quantos editais você achou?"
        })
        assert chat_res.status_code == 200
        data = chat_res.json()
        assert "response" in data
        assert "candidatos" in data["response"]


@pytest.mark.skip(reason="Superseded by the AGY runtime contract tests below.")
def test_workspace_chat_stream_forwards_native_provider_deltas(client):
    create_res = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    })
    workspace_id = create_res.json()["id"]

    class StreamingRouter:
        def invoke(self, _messages):
            raise AssertionError("The streaming route must not buffer with invoke().")

        async def astream_tokens(self, _messages):
            yield "Olá"
            yield " mundo"

    with patch("app.llm.router.RouterLLM", return_value=StreamingRouter()):
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"message": "Diga olá"},
        )

    assert response.status_code == 200
    assert '"content": "Olá", "delta": true' in response.text
    assert '"content": " mundo", "delta": true' in response.text
    assert '"content": "Olá mundo", "delta": false, "complete": true' in response.text


@pytest.mark.skip(reason="Superseded by the AGY runtime contract tests below.")
def test_workspace_chat_stream_forwards_reasoning_without_making_it_a_message(client):
    create_res = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    })
    workspace_id = create_res.json()["id"]

    class StreamingRouter:
        async def astream_events(self, _messages):
            yield {"type": "reasoning", "content": "Comparando os critérios."}
            yield {"type": "text", "content": "Encontrei opções."}

    with patch("app.llm.router.RouterLLM", return_value=StreamingRouter()):
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"message": "Pesquise camisetas"},
        )

    assert 'event: thought' in response.text
    assert '"content": "Comparando os critérios."' in response.text
    assert '"content": "Encontrei opções.", "delta": true' in response.text


@pytest.mark.skip(reason="Superseded by the AGY runtime contract tests below.")
@pytest.mark.asyncio
async def test_workspace_chat_stream_emits_a_delta_before_completion():
    first_delta_ready = asyncio.Event()
    allow_completion = asyncio.Event()
    workspace = MagicMock(descricao_necessidade="Aquisição de Camisetas")
    service = MagicMock()
    service.get_workspace.return_value = workspace
    service.get_workspace_stats.return_value = {}

    class StreamingRouter:
        async def astream_tokens(self, _messages):
            first_delta_ready.set()
            yield "Olá"
            await allow_completion.wait()
            yield " mundo"

    def frame_text(frame):
        if isinstance(frame, dict):
            return frame["data"]
        return frame.decode() if isinstance(frame, bytes) else frame

    with patch("app.llm.router.RouterLLM", return_value=StreamingRouter()):
        response = await workspace_chat_stream(
            "workspace-id",
            WorkspaceChatRequest(message="Diga olá"),
            db=MagicMock(),
            service=service,
        )
        iterator = response.body_iterator
        frames = []
        while '"content": "Olá"' not in "".join(frames):
            frames.append(frame_text(await anext(iterator)))

        assert first_delta_ready.is_set()
        assert not any(json.loads(frame).get("complete") for frame in frames)

        allow_completion.set()
        async for frame in iterator:
            frames.append(frame_text(frame))

    assert '"content": " mundo", "delta": true' in "".join(frames)
    assert '"complete": true' in "".join(frames)


@pytest.mark.skip(reason="Superseded by the AGY runtime contract tests below.")
@pytest.mark.asyncio
async def test_workspace_chat_stream_reports_an_empty_provider_response():
    workspace = MagicMock(descricao_necessidade="Aquisição de Camisetas")
    service = MagicMock()
    service.get_workspace.return_value = workspace
    service.get_workspace_stats.return_value = {}

    class EmptyStreamingRouter:
        async def astream_tokens(self, _messages):
            if False:
                yield "unreachable"

    with patch("app.llm.router.RouterLLM", return_value=EmptyStreamingRouter()):
        response = await workspace_chat_stream(
            "workspace-id",
            WorkspaceChatRequest(message="Oi"),
            db=MagicMock(),
            service=service,
        )
        events = [event async for event in response.body_iterator]

    assert any(event["event"] == "error" for event in events)
    assert not any(
        event["event"] == "message" and json.loads(event["data"]).get("complete")
        for event in events
    )


def test_workspace_chat_collects_agy_message_events(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "Encontrei "})
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "opções."})
        yield AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "agent_run", "status": "completed"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat", json={"message": "Pesquise"})

    assert response.status_code == 200
    assert response.json() == {"response": "Encontrei opções."}


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("outcome", ["completed", "stopped", "failed", "exception"])
def test_chat_routes_own_durable_root_response(client, streaming, outcome):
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
        endpoint = f"/api/workspace/{workspace_id}/chat" + ("/stream" if streaming else "")
        try:
            response = client.post(endpoint, json={"message": "Pesquise"})
        except (RuntimeError, ExceptionGroup):
            assert outcome == "exception"
        else:
            if not streaming and outcome == "failed":
                assert response.status_code == 502
            elif not streaming:
                assert response.json() == {"response": "Evidência preservada."}

    history = client.get(f"/api/workspace/{workspace_id}/chat").json()["messages"]
    assert [(row["role"], row["content"]) for row in history] == [
        ("assistant", "Evidência preservada."),
    ]
    turns = client.get(f"/api/workspace/{workspace_id}/activity").json()["turns"]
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
            json={"message": "Pesquise", "conversation_id": conversation_id},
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
        json={"message": "olá"},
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


def test_workspace_chat_stream_projects_app_owned_child_trajectory_ids(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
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

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"message": "Pesquise"})

    assert response.status_code == 200
    assert "sdk-main" not in response.text
    assert "sdk-child" not in response.text
    assert '"trajectory_kind": "child"' in response.text
    assert '"parent_turn_id":' in response.text
    assert '"trajectory_attribution": "verified"' in response.text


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
                client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"message": "Pesquise"})
        else:
            response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"message": "Pesquise"})
            assert response.status_code == 200
            if outcome == "failed":
                assert "event: error" in response.text

    history = client.get(f"/api/workspace/{workspace_id}/chat").json()["messages"]
    assert [(row["role"], row["content"]) for row in history] == [
        ("assistant", "Dois preços verificados; falta o terceiro."),
    ]
    turns = client.get(f"/api/workspace/{workspace_id}/activity").json()["turns"]
    assert turns[0]["outcome_status"] == ("failed" if outcome == "exception" else outcome)
    assert history[0]["turn_id"] == turns[0]["id"]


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
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={"message": "Pesquise"})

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


def test_workspace_chat_stream_redacts_thoughts_and_tool_payloads(client):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.THOUGHT, {"text": "segredo interno"})
        yield AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "buscar_pncp", "call_id": "provider-signature", "arguments": {"api_key": "secret"}},
        )
        yield AgentEvent(AgentEventType.TOOL_RESULT, {"tool_name": "buscar_pncp", "result": {"secret": "secret"}})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat/stream",
            json={"message": "Pesquise"},
        )

    assert response.status_code == 200
    assert "segredo interno" not in response.text
    assert "provider-signature" not in response.text
    assert "api_key" not in response.text
    assert '"event_type": "reasoning"' not in response.text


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
            json={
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
        response = client.post(f"/api/workspace/{workspace_id}/chat/stream", json={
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

    activity = client.get(f"/api/workspace/{workspace_id}/activity", params={
        "conversation_id": conversation_id,
    }).json()["activity"]
    segments = [item for item in activity if item["event_type"] in {"reasoning", "tool"}]
    assert [item["event_type"] for item in segments] == ["reasoning", "tool", "reasoning"]
    assert [item["id"] for item in segments] == [frames[index]["activity_id"] for index in (0, 2, 3)]
    assert all("step_id" not in item for item in activity)
    assert "agy:sdk-main:" not in json.dumps(activity)
    assert "Texto A" not in json.dumps(activity) and "Texto B" not in json.dumps(activity)
    history = client.get(f"/api/workspace/{workspace_id}/conversations/{conversation_id}/chat").json()
    assert history["messages"][-1]["content"] == "Resposta final"
    assert history["messages"][-1]["reasoning"] is None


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
            json={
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


def test_workspace_chat_rejects_a_concurrent_default_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_default_conversation(db_session, workspace_id)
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
        f"/api/workspace/{workspace_id}/chat",
        json={"message": "Pesquise"},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Já existe um turno ativo nesta conversa."}


def test_workspace_chat_stream_rejects_a_concurrent_default_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_default_conversation(db_session, workspace_id)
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
        json={"message": "Esta mensagem é concorrente."},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Já existe um turno ativo nesta conversa."}


def test_workspace_chat_does_not_reclaim_terminal_turn_lease_before_release(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    conversation = WorkspaceCoreService().ensure_default_conversation(db_session, workspace_id)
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
            f"/api/workspace/{workspace_id}/chat",
            json={"message": "Continue no turno sucessor."},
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
                f"/api/workspace/{workspace_id}/chat",
                json={"message": "Execute B", "conversation_id": second["id"]},
            )

        assert response.status_code == 200
        assert response.json() == {"response": "B concluída"}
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
            f"/api/workspace/{workspace_id}/chat",
            json={"message": "Pesquise"},
        )

    assert response.status_code == 200
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace_id
    ).one_or_none() is None
    turn = db_session.query(WorkspaceTurn).filter_by(workspace_id=workspace_id).one()
    assert turn.execution_ready_at is not None


@pytest.mark.parametrize("endpoint", ["chat", "agent-task"])
def test_workspace_non_sse_keeps_lease_until_durable_turn_finalization(
    client, db_session, endpoint
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    sessions = sessionmaker(bind=db_session.get_bind())
    core = WorkspaceCoreService()
    competing_acquisitions = []
    original_finish = TurnActivityService.finish_turn

    def finish_with_competing_acquisition(activity, ws_id, turn_id, **kwargs):
        with sessions() as competing_db:
            acquired = core.acquire_conversation_lease(
                competing_db, ws_id, "competing-owner", kwargs["conversation_id"]
            )
            competing_acquisitions.append(acquired)
            if acquired:
                core.release_conversation_lease(
                    competing_db, ws_id, "competing-owner", kwargs["conversation_id"]
                )
        return original_finish(activity, ws_id, turn_id, **kwargs)

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.MESSAGE, {"text": "ok"})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service, patch.object(
        TurnActivityService, "finish_turn", finish_with_competing_acquisition
    ):
        agent_service.return_value.stream_run = agy_stream
        payload = {"message": "Pesquise"} if endpoint == "chat" else {"instruction": "Pesquise"}
        response = client.post(f"/api/workspace/{workspace_id}/{endpoint}", json=payload)

    assert response.status_code == 200
    assert competing_acquisitions == [False]
    turn = db_session.query(WorkspaceTurn).filter_by(workspace_id=workspace_id).one()
    assert turn.execution_ready_at is not None
    assert core.acquire_conversation_lease(db_session, workspace_id, "next-owner")
    core.release_conversation_lease(db_session, workspace_id, "next-owner")


def test_agent_task_provider_exception_is_finalized_as_failed_and_releases_readiness(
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
                f"/api/workspace/{workspace_id}/agent-task",
                json={"instruction": "Pesquise"},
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
    client.put(
        f"/api/workspace/{workspace_id}/chat",
        json={"sdk_conversation_id": "f" * 32, "messages": []},
    )

    async def agy_stream(_context, *, db, execution_context=None):
        yield AgentEvent(AgentEventType.ERROR, {"mensagem": "Sessão AGY não encontrada."})

    with patch("app.services.maestro_agent.MaestroAgentService") as agent_service:
        agent_service.return_value.stream_run = agy_stream
        response = client.post(
            f"/api/workspace/{workspace_id}/chat",
            json={"message": "Retome"},
        )

    assert response.status_code == 502
    assert response.json() == {"detail": "Sessão AGY não encontrada."}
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


def test_workspace_chat_rejects_an_invalid_saved_agent_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    # Simulate an ID written by the legacy backend directly in durable storage.
    # New writes are rejected by the request validator below.
    db_session.query(Workspace).filter_by(id=workspace_id).one().sdk_conversation_id = "legacy-id"
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/chat",
        json={"message": "Pesquise"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A conversa salva do agente é inválida e não pode ser retomada."
    }


def test_workspace_chat_does_not_persist_an_id_outside_the_sdk_contract(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]

    response = client.put(
        f"/api/workspace/{workspace_id}/chat",
        json={"sdk_conversation_id": "x" * 31 + "_", "messages": []},
    )

    assert response.status_code == 422
    assert db_session.query(Workspace).filter_by(id=workspace_id).one().sdk_conversation_id is None


def test_workspace_chat_stream_rejects_an_invalid_saved_agent_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    db_session.query(Workspace).filter_by(id=workspace_id).one().sdk_conversation_id = "legacy-id"
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/chat/stream",
        json={"message": "Pesquise"},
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
    client.get(f"/api/workspace/{workspace_id}/chat")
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
    conversation = WorkspaceCoreService().ensure_default_conversation(db_session, workspace_id)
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
        f"/api/workspace/{workspace_id}/activity?turn_id={lease.token}"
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
    client.get(f"/api/workspace/{workspace_id}/chat")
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
    client.get(f"/api/workspace/{workspace_id}/chat")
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


def test_turn_steering_endpoint_queues_on_live_control_without_second_root_or_lease(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/chat")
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
    control = turn_execution_registry.register(workspace_id, turn_id)

    response = client.post(
        f"/api/workspace/{workspace_id}/turns/{turn_id}/steering",
        json={
            "message": "Priorize prazo de entrega.",
            "client_message_id": "steer-live-http",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "pending"
    assert response.json()["delivery_mode"] == "queued"
    assert asyncio.run(control.has_pending_steering()) is True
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
    turn_execution_registry.unregister(turn_id)


@pytest.mark.parametrize("investigation_id", ["missing-investigation", "foreign-investigation"])
def test_turn_steering_rejects_nonexistent_or_cross_workspace_investigation_before_enqueue(
    client, db_session, investigation_id
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    foreign_workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Notebooks",
        "criterios": {"objeto": "notebooks"},
        "max_pncp_results": 10,
    }).json()["id"]
    if investigation_id == "foreign-investigation":
        db_session.add(WorkspaceInvestigation(
            id=investigation_id,
            workspace_id=foreign_workspace_id,
            primary_capability="pesquisa_precos",
            mission="Pesquisa alheia",
            origin="user_chat",
            status="open",
            summary_line="Pesquisa alheia",
        ))
        db_session.commit()

    client.get(f"/api/workspace/{workspace_id}/chat")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn_id = TurnActivityService(db_session).start_turn(
        workspace_id, conversation_id=conversation.id
    )
    db_session.commit()
    control = turn_execution_registry.register(workspace_id, turn_id)
    try:
        response = client.post(
            f"/api/workspace/{workspace_id}/turns/{turn_id}/steering",
            json={
                "message": "Priorize prazo de entrega.",
                "client_message_id": f"steer-{investigation_id}",
                "investigation_id": investigation_id,
            },
        )
        assert response.status_code == 404
        assert db_session.query(WorkspaceTurnSteering).filter_by(turn_id=turn_id).count() == 0
    finally:
        turn_execution_registry.unregister(turn_id)


def test_turn_steering_endpoint_routes_checkpoint_reply_through_existing_hitl_path(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/chat")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn = WorkspaceTurn(
        id="turn-steering-hitl",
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
        f"/api/workspace/{workspace_id}/turns/{turn.id}/steering",
        json={
            "message": "Continuar com a alternativa 1.",
            "client_message_id": "hitl-reply",
            "checkpoint_id": "input-live",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "turn_id": turn.id,
        "status": "accepted",
        "delivery_mode": "hitl",
        "checkpoint_id": "input-live",
    }
    control.answer.assert_awaited_once_with(
        "input-live",
        "Continuar com a alternativa 1.",
        selected_option_ids=None,
        freeform_response="Continuar com a alternativa 1.",
    )
    assert asyncio.run(control.has_pending_steering()) is False
    turn_execution_registry.unregister(turn.id)


def test_turn_steering_endpoint_promotes_guidance_after_turn_is_terminal(
    client, db_session
):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/chat")
    conversation = db_session.query(WorkspaceConversation).filter_by(
        workspace_id=workspace_id
    ).one()
    turn = WorkspaceTurn(
        id="turn-steering-terminal",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="completed",
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
    )
    db_session.add(turn)
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/turns/{turn.id}/steering",
        json={
            "message": "Inclua também manutenção.",
            "client_message_id": "late-http-steering",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "promoted"
    assert response.json()["delivery_mode"] == "successor"
