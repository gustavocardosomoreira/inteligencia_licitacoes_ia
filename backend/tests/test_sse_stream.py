import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.pool import StaticPool
from app.db.session import get_db
from app.db.models import Base
from app.db.workspace_models import Base as WorkspaceBase, Workspace, WorkspaceCandidate
from app.domain.agent_contract import AgentEvent, AgentEventType

engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)
WorkspaceBase.metadata.create_all(bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

@pytest.fixture
def client():
    from main import app
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()

def test_iniciar_analise_endpoint(client):
    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/iniciar",
        json={"prompt_adicional": "Teste"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == "ws_test_123"
    assert "stream_url" in data

def test_responder_checkpoint_endpoint(client):
    db = TestingSessionLocal()
    ws = Workspace(id="ws_test_123", descricao_necessidade="WS", criterios_json=json.dumps({}), status="ready")
    db.merge(ws)
    db.commit()
    from app.services.workspace_service import WorkspaceService
    from app.services.turn_activity import TurnActivityService
    WorkspaceService().get_conversation(db, ws.id)
    activity = TurnActivityService(db)
    turn_id = activity.start_turn(ws.id)
    activity.finish_turn(
        ws.id,
        turn_id,
        status="waiting_for_input",
        checkpoint_id="chk_1",
        checkpoint_question="Continuar?",
    )
    db.close()

    with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
        mock_agent = MagicMock()
        mock_agent.build_resume_history.return_value = [{"role": "user", "content": "continuar"}]
        mock_agent_cls.return_value = mock_agent

        response = client.post(
            "/api/workspace/ws_test_123/deep_analysis/resume",
            json={"checkpoint_id": "chk_1", "resposta": "continuar"}
        )
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]


@pytest.mark.asyncio
async def test_resume_validates_checkpoint_before_building_mutating_history():
    """A foreign checkpoint must fail before the AGY resume history is touched."""
    from fastapi import HTTPException
    from app.api.analysis_stream import ResumeCheckpointRequest, resume_analise
    from app.services.turn_activity import TurnStateError

    workspace = MagicMock()
    conversation = MagicMock(id="conversation-1")
    service = MagicMock()
    service.get_workspace.return_value = workspace
    service.get_conversation.return_value = conversation
    lease = MagicMock()
    lease.close = AsyncMock()

    with patch("app.api.analysis_stream.MaestroAgentService") as agent_cls, \
         patch("app.api.analysis_stream.TurnActivityService") as activity_cls, \
         patch("app.api.analysis_stream.acquire_workspace_lease", return_value=lease):
        activity_cls.return_value.validate_resume_checkpoint.side_effect = TurnStateError("Checkpoint ID mismatch.")

        with pytest.raises(HTTPException) as exc:
            await resume_analise(
                "workspace-1",
                ResumeCheckpointRequest(checkpoint_id="foreign-checkpoint", resposta="seguir"),
                db=MagicMock(),
                service=service,
            )

    assert exc.value.status_code == 400
    agent_cls.return_value.build_resume_history.assert_not_called()
    lease.close.assert_awaited_once()

def test_analysis_event_generator_auto_approval():
    from app.api.analysis_stream import _analysis_event_generator
    
    db = TestingSessionLocal()
    ws = Workspace(id="ws_test_1", descricao_necessidade="WS", criterios_json=json.dumps({}), status="ready")
    db.add(ws)
    db.commit()

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            async def fake_stream_run(context, db=None):
                yield AgentEvent(event_type=AgentEventType.MESSAGE, payload={"mensagem": "Iniciando Varredura..."})
            mock_agent.stream_run.side_effect = fake_stream_run
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, db=db):
                events.append(event)
        return events

    events = asyncio.run(run_gen())
    event_types = [e.get("event") for e in events]
    assert "message" in event_types

    db.close()

def test_analysis_event_generator_raciocinio_and_tool_call_routing():
    from app.api.analysis_stream import _analysis_event_generator
    
    db = TestingSessionLocal()
    ws = Workspace(id="ws_test_2", descricao_necessidade="WS", criterios_json=json.dumps({}), status="ready")
    db.add(ws)
    db.commit()

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            async def fake_stream_run(context, db=None):
                yield AgentEvent(event_type=AgentEventType.THOUGHT, payload={"thoughts": "Pensando..."})
                yield AgentEvent(event_type=AgentEventType.TOOL_CALL, payload={"tool_name": "extrair", "arguments": {}})
            mock_agent.stream_run.side_effect = fake_stream_run
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, db=db):
                events.append(event)
        return events

    events = asyncio.run(run_gen())
    event_types = [e.get("event") for e in events]
    assert "thought" in event_types
    assert "tool_call" in event_types

    db.close()

def test_maestro_agent_yields_raciocinio_and_tool_call():
    """Garante que o MaestroAgentService emite eventos através do SDK Antigravity."""
    from app.services.maestro_agent import MaestroAgentService
    from app.domain.agent_contract import AgentInputContext

    agent = MaestroAgentService()
    context = AgentInputContext(
        workspace_id="ws_1",
        workspace_type="pesquisa_precos",
        descricao_necessidade="WS",
        criterios={},
        maestro_instructions="",
        user_message="test",
        chat_history=[]
    )

    async def run():
        events = []
        class Runtime:
            async def stream_run(self, *_args, **_kwargs):
                from app.domain.agent_contract import AgentEvent, AgentEventType
                yield AgentEvent(AgentEventType.THOUGHT, {"text": "hello"})
                yield AgentEvent(AgentEventType.TOOL_CALL, {"tool_name": "extrair_precos"})

        agent.runtime = Runtime()
        async for event in agent.stream_run(context, db=MagicMock()):
            events.append(event)
        return events

    events = asyncio.run(run())
    
    event_types = [e.event_type.value for e in events]
    assert "thought" in event_types
    assert "tool_call" in event_types
