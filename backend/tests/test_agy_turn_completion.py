"""Turn completion through the real SDK and a deterministic local provider."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.services.maestro_agent import WorkspaceAgentRuntime
from google.antigravity import Agent, types as agy_types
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
        user_message="Pesquise com fontes e registre a avaliação.",
        tools=tools,
        metadata={
            "system_prompt": "Pesquise com fontes e registre a avaliação.",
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
async def test_cancel_observed_at_normal_exhaustion_does_not_restart_turn(
    isolated_agy_storage,
):
    def precos_comparabilidade_registrar() -> dict:
        pytest.fail("Cancelled turn executed a tool")

    context = price_context([precos_comparabilidade_registrar])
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

    def precos_comparabilidade_registrar():
        pytest.fail("CancelledError iniciou ferramenta")

    context = price_context([precos_comparabilidade_registrar])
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
@pytest.mark.parametrize("tool_name", ["documento_ler", "precos_observacao_salvar"])
async def test_intermediate_text_preserves_tool_events_without_resending_turn(
    isolated_agy_storage, tool_name
):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 2, "Unexpected extra model request"
            if len(self.calls) == 1:
                chunk = self._tool_chunk("source-action", tool_name)
                chunk["choices"][0]["delta"]["content"] = "Vou examinar a fonte."
                yield chunk
            else:
                yield final_chunk()

    actions = []

    def source_action() -> dict:
        actions.append(tool_name)
        return {"text": "Fonte de preço."}

    source_action.__name__ = tool_name

    context = price_context([source_action])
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
    ] == [tool_name]
    completions = [
        index for index, event in enumerate(events)
        if event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
    ]
    assert completions == [len(events) - 1]
    assert len(router.calls) == 2
    assert not any(
        "Continue the same user turn." in str(getattr(message, "content", ""))
        for call in router.calls for message in call
    )


@pytest.mark.asyncio
async def test_child_output_stays_separate_from_root_answer():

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

    context = price_context([])
    events = [event async for event in WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=Agent,
    ).stream_run(context, turn_control=TurnControl(context.workspace_id, "child-partial"))]
    root = [event for event in events if event.payload.get("trajectory_kind") != "child"]
    child = [event for event in events if event.payload.get("trajectory_kind") == "child"]
    assert accumulated_message_text(root) == "Resultado principal."
    assert accumulated_message_text(child) == "Análise do filho."
    assert not any(event.event_type is AgentEventType.ERROR for event in events)


@pytest.mark.asyncio
async def test_autonomous_turn_rejects_exhausted_budget(isolated_agy_storage):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            yield final_chunk()

    def agent_factory(config):
        return Agent(config.model_copy(update={
            "budget_config": agy_types.BudgetConfig(max_model_calls=1),
        }))

    router = Router()
    events = [event async for event in WorkspaceAgentRuntime(
        router, agent_factory=agent_factory,
    ).stream_run(price_context([]))]
    assert len(router.calls) == 1
    assert any(event.event_type is AgentEventType.ERROR for event in events)
    assert not any(event.event_type is AgentEventType.PIPELINE_STEP
                   and event.payload.get("status") == "completed" for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("interactive", [True, False])
@pytest.mark.parametrize("partial", [True, False])
async def test_http_terminal_response_does_not_restart_turn(
    isolated_agy_storage, interactive, partial,
):
    from tests.stophook_http_support import make_server

    plan = (["Resultado parcial útil."] if partial else []) + ["HTTP_ERROR"]
    server, state = make_server(plan)

    class Bridge:
        model = "mock-local"
        base_url = f"http://127.0.0.1:{server.server_address[1]}/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            server.shutdown()
            server.server_close()

    def precos_comparabilidade_registrar() -> dict:
        pytest.fail("Fatal model failure invoked a tool")

    context = price_context([precos_comparabilidade_registrar])
    control = TurnControl(context.workspace_id, "fatal-http") if interactive else None
    events = [event async for event in WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(),
    ).stream_run(context, turn_control=control)]
    assert state["requests"] == 1
    assert sum(e.event_type is AgentEventType.ERROR for e in events) == (0 if partial else 1)
    assert sum(e.event_type is AgentEventType.PIPELINE_STEP
               and e.payload.get("status") == "completed" for e in events) == (1 if partial else 0)
    assert accumulated_message_text(events) == ("Resultado parcial útil." if partial else "")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["price_research", "no_investigation", "benchmarking", "tool_unavailable"])
async def test_normal_stop_does_not_restart_turn(isolated_agy_storage, mode):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            yield final_chunk()

    def precos_comparabilidade_registrar() -> dict:
        pytest.fail("Unexpected tool call")

    context = price_context([] if mode == "tool_unavailable" else [precos_comparabilidade_registrar])
    if mode == "no_investigation":
        context.metadata.pop("investigation_id")
    if mode == "benchmarking":
        context.metadata["investigation_primary_capability"] = "benchmarking"
    router = Router()
    events = [event async for event in WorkspaceAgentRuntime(router).stream_run(context)]
    assert len(router.calls) == 1
    assert not any(e.event_type is AgentEventType.ERROR for e in events)
    assert accumulated_message_text(events) == "Pesquisa concluída."
    assert sum(e.event_type is AgentEventType.PIPELINE_STEP
               and e.payload.get("status") == "completed" for e in events) == 1


@pytest.mark.asyncio
async def test_real_child_output_stays_separate_from_root_completion(
    isolated_agy_storage, monkeypatch,
):
    from google.antigravity.hooks import hooks as agy_hooks
    from tests.test_railway_agy_runtime import _PromptDirectedDeepAnalysisRouter

    stops = []
    original_stop = agy_hooks.stop

    def stop(callback):
        async def observe(data):
            result = await callback(data)
            stops.append((data.trajectory_id, result.decision))
            return result
        return original_stop(observe)

    monkeypatch.setattr(agy_hooks, "stop", stop)

    class Router(_PriceResearchTerminalBoundaryRouter):
        launched = False

        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 10
            tool_names = _PromptDirectedDeepAnalysisRouter._tool_names(kwargs)
            if "invoke_subagent" not in tool_names:
                chunk = final_chunk()
                chunk["choices"][0]["delta"]["content"] = "Achado do filho."
                yield chunk
            elif not self.launched:
                self.launched = True
                yield _PromptDirectedDeepAnalysisRouter._tool_chunk(
                    "invoke_subagent", "child-launch", {"Subagents": [{
                        "TypeName": "deep-document-analysis", "Role": "analista",
                        "Prompt": "Retorne um achado documental.",
                    }]},
                )
            else:
                yield final_chunk()

    context = price_context([])
    context.metadata["deep_analysis_enabled"] = True
    events = [event async for event in WorkspaceAgentRuntime(Router()).stream_run(
        context, turn_control=TurnControl(context.workspace_id, "real-child-native"),
    )]
    root = [e for e in events if e.payload.get("trajectory_kind") != "child"]
    child = [e for e in events if e.payload.get("trajectory_kind") == "child"]
    assert accumulated_message_text(root) == "Pesquisa concluída."
    assert accumulated_message_text(child) == "Achado do filho."
    root_ids = {e.payload["trajectory_id"] for e in root if e.payload.get("trajectory_id")}
    assert len(root_ids) == 1
    assert not stops
    assert not any(e.event_type is AgentEventType.ERROR for e in events)
