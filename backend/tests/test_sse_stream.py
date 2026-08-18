import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import asyncio
import json
from unittest.mock import MagicMock, patch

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
        with patch.object(agent, "agent_harness") as mock_harness:
            class FakeEvent:
                def __init__(self, t, p):
                    self.type = t
                    self.payload = p
                    
            async def fake_chat(*args, **kwargs):
                yield FakeEvent("thought", {"thoughts": "hello"})
                yield FakeEvent("tool_call", {"tool_name": "extrair_precos"})
                
            mock_harness.chat = fake_chat
            
            async for event in agent.stream_run(context, db=MagicMock()):
                events.append(event)
        return events

    events = asyncio.run(run())
    
    event_types = [e.event_type.value for e in events]
    assert "thought" in event_types
    assert "tool_call" in event_types
