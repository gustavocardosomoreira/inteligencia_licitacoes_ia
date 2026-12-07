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
    WorkspaceTurnSteering,
)
from app.investigation.persistence import WorkspaceInvestigation
from app.services.turn_activity import TurnActivityService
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

    # Assistant turn associations are persisted only when they reference a
    # real durable turn (the FK intentionally rejects invented provider IDs).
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
    assert len(put_data["messages"]) == 2

    # 4. GET saved chat history
    get_res2 = client.get(f"/api/workspace/{ws_id}/chat")
    assert get_res2.status_code == 200
    chat_data2 = get_res2.json()
    assert chat_data2["sdk_conversation_id"] == "a" * 32
    assert len(chat_data2["messages"]) == 2
    assert chat_data2["messages"][0]["role"] == "user"
    assert chat_data2["messages"][0]["content"] == "Olá, qual a necessidade?"
    assert chat_data2["messages"][1]["role"] == "assistant"
    assert chat_data2["messages"][1]["reasoning"] == "Comparei a pergunta com o contexto do workspace."
    assert chat_data2["messages"][1]["turn_id"] == "turn-assistant-1"
    assert chat_data2["messages"][0]["reasoning"] is None

    # 5. PUT replace browser-owned chat history while preserving the durable
    # assistant projection already associated with a real server turn.
    put_payload_replace = {
        "sdk_conversation_id": "b" * 32,
        "messages": [
            {"role": "user", "content": "Mensagem nova única"}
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
    assert payload["activity"][0]["step_id"] == "tool:buscar_pncp"
    assert payload["activity"][0]["metadata"] == {"tool_name": "buscar_pncp"}
    assert "workspace_id" not in payload
    assert all("workspace_id" not in item for item in payload["turns"])
    assert all("workspace_id" not in item for item in payload["activity"])
    assert all("trajectory_id" not in item for item in payload["turns"])
    assert all("trajectory_id" not in item for item in payload["activity"])
    assert "secret" not in response.text
    assert "arguments" not in response.text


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
async def test_workspace_chat_stream_closing_client_iterator_keeps_turn_running_until_runtime_finishes(
    db_session,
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
            yield AgentEvent(
                AgentEventType.PIPELINE_STEP,
                {"step": "agent_run", "status": "completed"},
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

    assert turn.outcome_status == "completed"
    assert turn.completed_at is not None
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


def test_workspace_chat_reclaims_terminal_turn_lease_for_successor(client, db_session):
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

    assert response.status_code == 200
    assert response.json() == {"response": "Sucessor concluído"}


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

    assert response.status_code == 200
    assert response.json() == {"turn_id": turn_id, "status": "stopped"}
    assert control.cancel_requested is True
    assert db_session.query(WorkspaceTurn).filter_by(id=turn_id).one().outcome_status == "stopped"
    turn_execution_registry.unregister(turn_id)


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
