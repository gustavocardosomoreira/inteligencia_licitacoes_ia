import pytest
import json
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from app.api.analysis_stream import _coerce_legacy_agent_event, _deep_mode_event_generator
from app.domain.agent_contract import AgentEventType


def test_legacy_deep_checkpoint_tool_call_is_canonicalized_before_projection():
    event = MagicMock(
        event_type="tool_call",
        tool_name="solicitar_decisao_usuario",
        tool_args={"pergunta": "Prosseguir?", "opcoes": ["sim", "não"], "secret": "nope"},
        run_id="deep-run",
    )
    safe_event, subagent_id = _coerce_legacy_agent_event(event)

    assert safe_event.event_type is AgentEventType.CHECKPOINT
    assert safe_event.payload == {"pergunta": "Prosseguir?", "opcoes": ["sim", "não"]}
    assert subagent_id == "deep-run"

@pytest.mark.asyncio
async def test_deep_mode_event_generator_exception_handling():
    # Setup mocks
    db = MagicMock(spec=Session)
    ws_mock = MagicMock()
    ws_mock.criterios_json = "{}"
    ws_mock.modo_operacao = "pesquisa"
    ws_mock.descricao_necessidade = "teste"
    ws_mock.maestro_instructions = ""
    db.query.return_value.filter_by.return_value.first.return_value = ws_mock

    # Create a mock agent that raises an exception during iteration
    class FakeEvent:
        def __init__(self):
            self.run_id = "test-run"
            self.event_type = "tool_result"
            self.tool_name = "test_tool"
        def model_dump(self):
            return {"tipo": "tool_result", "mensagem": "Test"}

    class FailingAgentStream:
        async def __aiter__(self):
            yield FakeEvent()  # Before exception
            raise RuntimeError("Fake LLM Error")

    with patch('app.api.analysis_stream.MaestroAgentService', create=True) as mock_agent_cls, patch('app.services.maestro_agent.MaestroAgentService') as mock_agent_cls2:
        agent_inst = MagicMock()
        agent_inst.stream_run = MagicMock(return_value=FailingAgentStream())
        # Apply the same mock instance to both possible import paths
        mock_agent_cls.return_value = agent_inst
        mock_agent_cls2.return_value = agent_inst

        generator = _deep_mode_event_generator("ws-123", 42, db)

        events = []
        try:
            async for ev in generator:
                events.append(ev)
        except Exception as e:
            pytest.fail(f"Generator should catch exceptions, but raised: {e}")

        # The generator yields an initial thought before iterating
        assert len(events) >= 2
        assert events[0]["event"] == "thought"

        # Then the iterator raises exception, generator catches it without
        # forwarding provider exception details to the browser.
        thought_err = events[-2]
        error_event = events[-1]

        assert thought_err["event"] == "thought"
        assert json.loads(thought_err["data"])["summary"] == "A execução encontrou um erro."
        assert error_event["event"] == "error"
        error_data = json.loads(error_event["data"])
        assert error_data["mensagem"] == "A execução encontrou um erro."
        assert "Fake LLM Error" not in json.dumps(events)

@pytest.mark.asyncio
async def test_resume_analise_generator_uses_checkpoint_dto():
    from app.api.analysis_stream import _analysis_event_generator
    from app.domain.agent_contract import AgentEvent, AgentEventType
    from app.db.workspace_models import Workspace
    
    db = MagicMock(spec=Session)
    ws_mock = MagicMock()
    ws_mock.criterios_json = "{}"
    ws_mock.modo_operacao = "pesquisa"
    ws_mock.descricao_necessidade = "teste"
    ws_mock.maestro_instructions = ""
    db.query.return_value.filter_by.return_value.first.return_value = ws_mock

    class FakeAgentService:
        async def stream_run(self, context, db):
            yield AgentEvent(AgentEventType.CHECKPOINT, {
                "checkpoint_id": "checkpoint-color",
                "pergunta": "Qual cor?",
                "opcoes": ["Azul"],
            })
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "Finalizado"})
    
    with patch("app.api.analysis_stream.MaestroAgentService", return_value=FakeAgentService()):
        gen = _analysis_event_generator("ws_1", db)
        
        event1 = await anext(gen)
        assert event1["event"] == "checkpoint"
        data1 = json.loads(event1["data"])
        assert data1["checkpoint_id"] == "checkpoint-color"
        assert data1["pergunta"] == "Qual cor?"
        
        # Generator should break after yielding checkpoint
        with pytest.raises(StopAsyncIteration):
            await anext(gen)


@pytest.mark.asyncio
@pytest.mark.parametrize("checkpoint_id", [None, "not a safe checkpoint"])
async def test_regular_analysis_stream_fails_unresumable_checkpoints(checkpoint_id):
    """The general SSE path must never persist a waiting turn it cannot resume."""
    from app.api.analysis_stream import _analysis_event_generator
    from app.domain.agent_contract import AgentEvent, AgentEventType

    db = MagicMock(spec=Session)
    ws_mock = MagicMock()
    ws_mock.criterios_json = "{}"
    ws_mock.modo_operacao = "pesquisa"
    ws_mock.descricao_necessidade = "teste"
    ws_mock.maestro_instructions = ""
    db.query.return_value.filter_by.return_value.first.return_value = ws_mock

    class FakeAgentService:
        async def stream_run(self, context, db):
            payload = {"pergunta": "Continuar?", "opcoes": ["Sim"]}
            if checkpoint_id is not None:
                payload["checkpoint_id"] = checkpoint_id
            yield AgentEvent(AgentEventType.CHECKPOINT, payload)

    with patch("app.api.analysis_stream.MaestroAgentService", return_value=FakeAgentService()), \
         patch("app.api.analysis_stream.TurnActivityService") as mock_activity:
        mock_activity.return_value.record_event.return_value = MagicMock(
            id=1, step_id="checkpoint", sequence=0, created_at=None
        )
        events = [event async for event in _analysis_event_generator("ws_1", db, turn_id="turn_1")]

    assert [event["event"] for event in events] == ["error"]
    assert "identificador seguro" in json.loads(events[0]["data"])["mensagem"]
    mock_activity.return_value.finish_turn.assert_called_once_with(
        "ws_1", "turn_1", status="failed"
    )

@pytest.mark.asyncio
async def test_deep_mode_event_generator_uses_checkpoint_dto():
    from app.api.analysis_stream import _deep_mode_event_generator
    from app.domain.agent_contract import AgentEvent, AgentEventType

    db = MagicMock(spec=Session)
    ws_mock = MagicMock()
    ws_mock.criterios_json = "{}"
    ws_mock.modo_operacao = "pesquisa"
    ws_mock.descricao_necessidade = "teste"
    ws_mock.maestro_instructions = ""
    db.query.return_value.filter_by.return_value.first.return_value = ws_mock

    class FakeAgentService:
        async def stream_run(self, context, db):
            yield AgentEvent(AgentEventType.CHECKPOINT, {
                "checkpoint_id": "deep-checkpoint-42",
                "pergunta": "Deep cor?",
                "opcoes": ["Vermelho"],
                "provider_payload": {"secret": "never-public"},
            })

    with patch("app.api.analysis_stream.MaestroAgentService", return_value=FakeAgentService()), \
         patch("app.api.analysis_stream.TurnActivityService") as mock_activity:
        mock_activity_inst = mock_activity.return_value
        gen = _deep_mode_event_generator("ws_1", 42, db, turn_id="t_1")
        event1 = await anext(gen)
        assert event1["event"] == "thought"
        event2 = await anext(gen)
        assert event2["event"] == "checkpoint"
        data2 = json.loads(event2["data"])
        assert data2["checkpoint_id"] == "deep-checkpoint-42"
        assert data2["pergunta"] == "Deep cor?"
        assert "provider_payload" not in data2
        await gen.aclose()
        mock_activity_inst.finish_turn.assert_called_with(
            "ws_1", "t_1", status="waiting_for_input",
            checkpoint_id="deep-checkpoint-42",
            checkpoint_question="Deep cor?",
            checkpoint_options=["Vermelho"]
        )


@pytest.mark.asyncio
async def test_deep_mode_checkpoint_without_valid_id_fails_without_inventing_one():
    from app.api.analysis_stream import _deep_mode_event_generator
    from app.domain.agent_contract import AgentEvent, AgentEventType

    db = MagicMock(spec=Session)
    ws_mock = MagicMock()
    ws_mock.criterios_json = "{}"
    ws_mock.modo_operacao = "pesquisa"
    ws_mock.descricao_necessidade = "teste"
    ws_mock.maestro_instructions = ""
    db.query.return_value.filter_by.return_value.first.return_value = ws_mock

    class FakeAgentService:
        async def stream_run(self, context, db):
            yield AgentEvent(AgentEventType.CHECKPOINT, {"pergunta": "Sem ID", "opcoes": ["Continuar"]})

    with patch("app.api.analysis_stream.MaestroAgentService", return_value=FakeAgentService()), \
         patch("app.api.analysis_stream.TurnActivityService") as mock_activity:
        events = [event async for event in _deep_mode_event_generator("ws_1", 42, db, turn_id="t_1")]

    error = json.loads(events[-1]["data"])
    assert events[-1]["event"] == "error"
    assert "identificador seguro" in error["mensagem"]
    assert "checkpoint_42" not in json.dumps(events)
    mock_activity.return_value.finish_turn.assert_called_with("ws_1", "t_1", status="failed")


def test_legacy_hitl_tool_call_reads_user_fields_from_tool_args():
    """Legacy SDK tool calls keep only their HITL fields from tool_args."""
    from app.api.analysis_stream import _coerce_legacy_agent_event
    from app.domain.agent_contract import AgentEventType

    event = MagicMock(
        event_type="tool_call",
        tool_name="solicitar_decisao_usuario",
        tool_args={
            "checkpoint_id": "checkpoint-legacy",
            "pergunta": "Qual caminho?",
            "opcoes": ["A", "B"],
        },
        payload={"pergunta": "não usar", "provider_secret": "never-public"},
        run_id="child-1",
    )

    safe_event, _ = _coerce_legacy_agent_event(event)

    assert safe_event.event_type is AgentEventType.CHECKPOINT
    assert safe_event.payload.items() >= {
        "checkpoint_id": "checkpoint-legacy",
        "pergunta": "Qual caminho?",
        "opcoes": ["A", "B"],
    }.items()
    assert "provider_secret" not in safe_event.payload
