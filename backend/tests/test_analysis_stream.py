import pytest
import json
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from app.api.analysis_stream import _deep_mode_event_generator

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
        
        # Then the iterator raises exception, generator catches it and yields two error events
        thought_err = events[-2]
        tool_err = events[-1]

        assert thought_err["event"] == "thought"
        assert "Fake LLM Error" in json.loads(thought_err["data"])["mensagem"]

        assert tool_err["event"] == "tool_result"
        assert "Fake LLM Error" in json.loads(tool_err["data"])["error"]
