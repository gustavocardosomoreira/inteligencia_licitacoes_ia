"""Turn completion through the real SDK and a deterministic local provider."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.services.maestro_agent import WorkspaceAgentRuntime
from app.services.turn_control import TurnControl
from tests.test_railway_agy_runtime import _PriceResearchTerminalBoundaryRouter


@pytest.fixture
def isolated_agy_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")


def price_context(tools):
    return AgentInputContext(
        workspace_id="turn-completion",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Manutenção de elevadores",
        criterios={},
        maestro_instructions="",
        user_message="Pesquise com fontes e registre a síntese.",
        tools=tools,
        metadata={
            "system_prompt": "Pesquise com fontes e registre a síntese canônica.",
            "investigation_id": "price-investigation",
            "investigation_primary_capability": "pesquisa_precos",
            "deep_analysis_enabled": False,
        },
    )


def final_chunk():
    return {
        "choices": [{
            "delta": {"role": "assistant", "content": "Pesquisa concluída."},
            "finish_reason": "stop",
        }]
    }


def accumulated_message_text(events) -> str:
    """Apply the public MESSAGE delta/snapshot contract used by the clients."""
    text = ""
    for event in events:
        if event.event_type is not AgentEventType.MESSAGE:
            continue
        fragment = event.payload.get("text", "")
        if event.payload.get("delta") is False:
            text = fragment
        else:
            text += fragment
    return text


@pytest.mark.asyncio
async def test_cancel_observed_at_normal_exhaustion_does_not_start_synthesis_continuation(
    isolated_agy_storage,
):
    context = price_context([])
    control = TurnControl(context.workspace_id, "cancel-before-continuation")

    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            if len(self.calls) == 1:
                await control.cancel()
                yield final_chunk()
            else:
                pytest.fail("CANCEL observado iniciou uma nova chamada de continuação")

    router = Router()
    events = [
        event async for event in WorkspaceAgentRuntime(router).stream_run(
            context, turn_control=control
        )
    ]
    assert len(router.calls) == 1
    assert not any(event.event_type is AgentEventType.TOOL_CALL for event in events)


@pytest.mark.asyncio
async def test_cancelled_reader_does_not_start_another_chat_or_tool(monkeypatch):
    class Conversation:
        async def receive_steps(self):
            raise asyncio.CancelledError()
            yield  # pragma: no cover - keeps this an async generator

    class Response:
        async def cancel(self):
            return None

    class Agent:
        conversation_id = "c" * 32
        chat_calls = 0

        def __init__(self, _config):
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            type(self).chat_calls += 1
            if type(self).chat_calls > 1:
                pytest.fail("CancelledError iniciou uma nova chamada de chat")
            return Response()

    class Bridge:
        model = "local"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def registrar_sintese_pesquisa_precos():
        pytest.fail("CancelledError iniciou ferramenta de síntese")

    context = price_context([registrar_sintese_pesquisa_precos])
    control = TurnControl(context.workspace_id, "cancelled-reader")
    await control.cancel()
    events = [
        event async for event in WorkspaceAgentRuntime(
            MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=Agent,
        ).stream_run(context, turn_control=control)
    ]

    assert Agent.chat_calls == 1
    assert not any(event.event_type is AgentEventType.TOOL_CALL for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", ["ler_documento", "registrar_observacao_preco"])
async def test_intermediate_text_preserves_tool_events_without_resending_turn(
    isolated_agy_storage, tool_name
):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 3, "Unexpected extra model request"
            if len(self.calls) == 1:
                chunk = self._tool_chunk("source-action", tool_name)
                chunk["choices"][0]["delta"]["content"] = "Vou examinar a fonte."
                yield chunk
            elif len(self.calls) == 2:
                yield self._tool_chunk("synthesis", "registrar_sintese_pesquisa_precos")
            else:
                yield final_chunk()

    actions = []

    def source_action() -> dict:
        actions.append(tool_name)
        return {"text": "Fonte de preço."}

    source_action.__name__ = tool_name

    def registrar_sintese_pesquisa_precos() -> dict:
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"checkpoint_id": "saved-checkpoint", "canonical_finding_ids": []}

    context = price_context([source_action, registrar_sintese_pesquisa_precos])
    router = Router()
    events = [
        event async for event in WorkspaceAgentRuntime(router).stream_run(
            context, turn_control=TurnControl(context.workspace_id, "source-turn")
        )
    ]

    assert actions == [tool_name]
    assert [
        event.payload["tool_name"] for event in events
        if event.event_type is AgentEventType.TOOL_CALL
    ] == [tool_name, "registrar_sintese_pesquisa_precos"]
    completions = [
        index for index, event in enumerate(events)
        if event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
    ]
    assert completions == [len(events) - 1]
    assert len(router.calls) == 3
    assert not any(
        "Continue the same user turn." in str(getattr(message, "content", ""))
        for call in router.calls for message in call
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("rejection", ["result", "exception"])
async def test_rejected_synthesis_does_not_satisfy_durable_write_obligation(
    isolated_agy_storage, rejection,
):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 4, "Unexpected extra model request"
            if len(self.calls) in {1, 3}:
                yield self._tool_chunk(
                    f"synthesis-{len(self.calls)}", "registrar_sintese_pesquisa_precos"
                )
            else:
                yield final_chunk()

    attempts = []

    def registrar_sintese_pesquisa_precos() -> dict:
        attempts.append("attempt")
        if len(attempts) == 1:
            if rejection == "exception":
                raise ValueError("Conclusão sem suporte documental")
            return {"status": "erro", "erro": "Conclusão sem suporte documental"}
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"checkpoint_id": "saved-checkpoint", "canonical_finding_ids": []}

    context = price_context([registrar_sintese_pesquisa_precos])
    context.metadata["investigation_synthesis_record"] = {
        "checkpoint_id": "prior-turn-checkpoint", "finding_ids": [],
    }
    router = Router()
    events = [
        event async for event in WorkspaceAgentRuntime(router).stream_run(
            context, turn_control=TurnControl(context.workspace_id, "write-turn")
        )
    ]

    assert attempts == ["attempt", "attempt"]
    assert context.metadata["investigation_synthesis_record"]["checkpoint_id"] == "saved-checkpoint"
    assert sum(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
        for event in events
    ) == 1


@pytest.mark.asyncio
async def test_failed_required_write_preserves_useful_partial_answer(
    isolated_agy_storage, monkeypatch,
):
    monkeypatch.setattr(
        "app.services.maestro_agent.EXPLICIT_TURN_CONTINUATION_LIMIT", 1
    )

    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 4, "Unexpected extra model request"
            if len(self.calls) in {1, 3}:
                yield self._tool_chunk(
                    f"synthesis-{len(self.calls)}", "registrar_sintese_pesquisa_precos"
                )
            else:
                chunk = final_chunk()
                chunk["choices"][0]["delta"]["content"] = "Resultado parcial útil."
                yield chunk

    def registrar_sintese_pesquisa_precos() -> dict:
        return {"status": "erro", "erro": "Conclusão sem suporte documental"}

    context = price_context([registrar_sintese_pesquisa_precos])
    events = [
        event async for event in WorkspaceAgentRuntime(Router()).stream_run(
            context, turn_control=TurnControl(context.workspace_id, "failed-write-turn")
        )
    ]

    assert accumulated_message_text(events) == "Resultado parcial útil."
    errors = [
        event for event in events if event.event_type is AgentEventType.ERROR
    ]
    assert len(errors) == 1
    assert "não conseguiu concluir" in errors[0].payload.get("mensagem", "")
    assert not any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
        for event in events
    )


@pytest.mark.asyncio
async def test_failed_write_keeps_child_output_separate_from_root_partial(monkeypatch):
    monkeypatch.setattr("app.services.maestro_agent.EXPLICIT_TURN_CONTINUATION_LIMIT", 0)

    class Conversation:
        async def receive_steps(self):
            for trajectory, text in [("main", "Resultado principal."), ("child", "Análise do filho.")]:
                yield SimpleNamespace(
                    type="TEXT_RESPONSE", status="DONE", trajectory_id=trajectory,
                    trajectory_kind="main" if trajectory == "main" else "child",
                    parent_trajectory_id=None if trajectory == "main" else "main",
                    content=text, content_delta="", step_index=1,
                )
            yield SimpleNamespace(type="FINISH", status="DONE", trajectory_id="main")

    class Agent:
        conversation_id = "a" * 32

        def __init__(self, _config):
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def chat(self, _prompt):
            return SimpleNamespace(cancel=AsyncMock())

    class Bridge:
        model = "local"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def registrar_sintese_pesquisa_precos() -> dict:
        return {"status": "erro"}

    context = price_context([registrar_sintese_pesquisa_precos])
    events = [event async for event in WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=Agent,
    ).stream_run(context, turn_control=TurnControl(context.workspace_id, "child-partial"))]
    root = [event for event in events if event.payload.get("trajectory_kind") != "child"]
    child = [event for event in events if event.payload.get("trajectory_kind") == "child"]
    assert accumulated_message_text(root) == "Resultado principal."
    assert accumulated_message_text(child) == "Análise do filho."
    assert any(event.event_type is AgentEventType.ERROR for event in events)
