import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.pool import StaticPool
from app.db.session import get_db
from app.db.models import Base
from app.db.workspace_models import Base as WorkspaceBase, Workspace, WorkspaceCandidate, WorkspaceConversation
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.services.turn_activity import TurnActivityService
from app.services.turn_control import turn_execution_registry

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
    db = TestingSessionLocal()
    db.merge(
        Workspace(
            id="ws_test_123",
            descricao_necessidade="WS",
            criterios_json=json.dumps({}),
            status="ready",
        )
    )
    db.commit()
    db.close()

    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/iniciar",
        json={"prompt_adicional": "Teste"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == "ws_test_123"
    assert "stream_url" in data
    assert "conversation_id=" in data["stream_url"]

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
    from app.api.analysis_stream import _analysis_event_generator, _build_agent_input_context
    
    db = TestingSessionLocal()
    ws = Workspace(id="ws_test_1", descricao_necessidade="WS", criterios_json=json.dumps({}), status="ready")
    db.add(ws)
    db.commit()
    agent_context = _build_agent_input_context(ws)

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            async def fake_stream_run(context, db=None):
                yield AgentEvent(event_type=AgentEventType.MESSAGE, payload={"mensagem": "Iniciando Varredura..."})
            mock_agent.stream_run.side_effect = fake_stream_run
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, db=db, agent_context=agent_context):
                events.append(event)
        return events

    events = asyncio.run(run_gen())
    event_types = [e.get("event") for e in events]
    assert "message" in event_types

    db.close()

def test_analysis_event_generator_raciocinio_and_tool_call_routing():
    from app.api.analysis_stream import _analysis_event_generator, _build_agent_input_context
    
    db = TestingSessionLocal()
    ws = Workspace(id="ws_test_2", descricao_necessidade="WS", criterios_json=json.dumps({}), status="ready")
    db.add(ws)
    db.commit()
    agent_context = _build_agent_input_context(ws)

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            async def fake_stream_run(context, db=None):
                yield AgentEvent(event_type=AgentEventType.THOUGHT, payload={"thoughts": "Pensando..."})
                yield AgentEvent(event_type=AgentEventType.TOOL_CALL, payload={"tool_name": "extrair", "arguments": {}})
            mock_agent.stream_run.side_effect = fake_stream_run
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, db=db, agent_context=agent_context):
                events.append(event)
        return events

    events = asyncio.run(run_gen())
    event_types = [e.get("event") for e in events]
    assert "thought" in event_types
    assert "tool_call" in event_types

    db.close()


def test_deep_analysis_context_routes_at_reference_to_focus_packet():
    from app.api.analysis_stream import _build_deep_analysis_workspace_context

    service = MagicMock()
    focus_packet = object()
    service.build_workspace_turn_context.return_value = SimpleNamespace(
        focus_packet=focus_packet
    )

    context = _build_deep_analysis_workspace_context(
        service,
        db=MagicMock(),
        workspace_id="workspace-deep-at",
        user_prompt="Analise @candidate-17 com foco no prazo.",
    )

    service.choose_autonomous_candidate_id.assert_not_called()
    call = service.build_workspace_turn_context.call_args
    assert call.args[1] == "workspace-deep-at"
    assert call.kwargs["at_reference"] == "@candidate-17"
    assert call.kwargs["autonomous_candidate_id"] is None
    assert context.focus_packet is focus_packet


def test_deep_analysis_context_resolves_autonomous_focus_packet():
    from app.api.analysis_stream import _build_deep_analysis_workspace_context

    service = MagicMock()
    service.choose_autonomous_candidate_id.return_value = 23
    focus_packet = object()
    service.build_workspace_turn_context.return_value = SimpleNamespace(
        focus_packet=focus_packet
    )

    db = MagicMock()
    context = _build_deep_analysis_workspace_context(
        service,
        db=db,
        workspace_id="workspace-deep-autonomous",
        user_prompt="Continue a pesquisa de preços.",
    )

    service.choose_autonomous_candidate_id.assert_called_once_with(
        db, "workspace-deep-autonomous"
    )
    call = service.build_workspace_turn_context.call_args
    assert call.kwargs["at_reference"] is None
    assert call.kwargs["autonomous_candidate_id"] == 23
    assert context.focus_packet is focus_packet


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


def test_analysis_disconnect_persists_stopped_turn():
    from app.api.analysis_stream import _analysis_event_generator, _build_agent_input_context

    db = TestingSessionLocal()
    workspace_id = "ws-disconnect-turn"
    db.add(Workspace(id=workspace_id, descricao_necessidade="WS", criterios_json="{}", status="ready"))
    db.add(WorkspaceConversation(id="conversation-disconnect", workspace_id=workspace_id))
    db.commit()
    ws = db.query(Workspace).filter_by(id=workspace_id).one()
    turn_id = TurnActivityService(db).start_turn(
        workspace_id,
        conversation_id="conversation-disconnect",
    )
    turn_execution_registry.register(workspace_id, turn_id)
    agent_context = _build_agent_input_context(
        ws,
        turn_id=turn_id,
        conversation_id="conversation-disconnect",
    )

    async def fake_stream_run(context, db=None):
        raise asyncio.CancelledError()
        yield  # pragma: no cover - keeps this an async generator

    async def run_gen():
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent_cls.return_value.stream_run.side_effect = fake_stream_run
            async for _event in _analysis_event_generator(
                workspace_id,
                db,
                agent_context,
                turn_id=turn_id,
            ):
                pass

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_gen())

    assert db.query(WorkspaceCandidate).count() == 0
    turn = TurnActivityService(db).list_turns(workspace_id, turn_id=turn_id)[0]
    assert turn.outcome_status == "stopped"
    assert turn.completed_at is not None
    assert turn_execution_registry.get(turn_id) is None
    db.close()


def test_live_checkpoint_answer_finishes_the_same_turn_as_completed():
    from app.api.analysis_stream import _analysis_event_generator, _build_agent_input_context

    db = TestingSessionLocal()
    workspace_id = "ws-live-checkpoint-complete"
    conversation_id = "conversation-live-checkpoint"
    db.add(Workspace(id=workspace_id, descricao_necessidade="WS", criterios_json="{}", status="ready"))
    db.add(WorkspaceConversation(id=conversation_id, workspace_id=workspace_id))
    db.commit()
    ws = db.query(Workspace).filter_by(id=workspace_id).one()
    turn_id = TurnActivityService(db).start_turn(
        workspace_id,
        conversation_id=conversation_id,
    )
    turn_execution_registry.register(workspace_id, turn_id)
    agent_context = _build_agent_input_context(
        ws,
        turn_id=turn_id,
        conversation_id=conversation_id,
    )

    async def fake_stream_run(context, db=None):
        yield AgentEvent(
            AgentEventType.CHECKPOINT,
            {"pergunta": "Continuar?", "opcoes": []},
        )
        yield AgentEvent(
            AgentEventType.PIPELINE_STEP,
            {"step": "agent_run", "status": "completed"},
        )

    async def run_gen():
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent_cls.return_value.stream_run = fake_stream_run
            return [
                event
                async for event in _analysis_event_generator(
                    workspace_id,
                    db,
                    agent_context,
                    turn_id=turn_id,
                )
            ]

    events = asyncio.run(run_gen())
    turn = TurnActivityService(db).list_turns(workspace_id, turn_id=turn_id)[0]
    assert [event["event"] for event in events] == ["checkpoint", "pipeline_step"]
    assert turn.outcome_status == "completed"
    assert turn.completed_at is not None
    db.close()
