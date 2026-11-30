"""Turn completion through the real SDK and a deterministic local provider."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.services.maestro_agent import WorkspaceAgentRuntime
from google.antigravity import Agent, types as agy_types
from google.antigravity.conversation.conversation import Conversation as AgyConversation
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
    def registrar_sintese_pesquisa_precos() -> dict:
        pytest.fail("Cancelled turn executed synthesis")

    context = price_context([registrar_sintese_pesquisa_precos])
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
        "app.services.maestro_agent.SYNTHESIS_CONTINUATION_LIMIT", 1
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
    monkeypatch.setattr("app.services.maestro_agent.SYNTHESIS_CONTINUATION_LIMIT", 0)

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


@pytest.mark.asyncio
@pytest.mark.parametrize("interactive", [True, False])
@pytest.mark.parametrize("outcome", ["initial_admission", "admitted", "exhausted", "budget", "budget_admitted"])
async def test_native_synthesis_stop_boundaries(isolated_agy_storage, monkeypatch, interactive, outcome):
    chats, receivers, admissions = [], [], []
    original_chat = Agent.chat
    original_receive = AgyConversation.receive_steps

    async def chat(agent, *args, **kwargs):
        chats.append(agent)
        return await original_chat(agent, *args, **kwargs)

    async def receive(conversation, *args, **kwargs):
        receivers.append(conversation)
        async for step in original_receive(conversation, *args, **kwargs):
            yield step

    monkeypatch.setattr(Agent, "chat", chat)
    monkeypatch.setattr(AgyConversation, "receive_steps", receive)

    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            if ((outcome == "admitted" and len(self.calls) == 2)
                    or (outcome in {"initial_admission", "budget_admitted"} and len(self.calls) == 1)):
                yield self._tool_chunk("admission", "registrar_sintese_pesquisa_precos")
                return
            chunk = final_chunk()
            chunk["choices"][0]["delta"]["content"] = (
                "Final admitido." if admissions else f"Parcial {len(self.calls)}."
            )
            yield chunk

    def registrar_sintese_pesquisa_precos() -> dict:
        admissions.append("saved")
        context.metadata["investigation_synthesis_record"] = {"checkpoint_id": "saved"}
        return {"checkpoint_id": "saved"}

    def agent_factory(config):
        if outcome in {"budget", "budget_admitted"}:
            config = config.model_copy(update={"budget_config": agy_types.BudgetConfig(
                max_model_calls=2 if outcome == "budget_admitted" else 1,
            )})
        return Agent(config)

    context = price_context([registrar_sintese_pesquisa_precos])
    router = Router()
    control = TurnControl(context.workspace_id, "native-boundaries") if interactive else None
    events = [event async for event in WorkspaceAgentRuntime(router, agent_factory=agent_factory).stream_run(
        context, turn_control=control,
    )]
    assert len(chats) == len(receivers) == 1
    errors = [e for e in events if e.event_type is AgentEventType.ERROR]
    completions = [e for e in events if e.event_type is AgentEventType.PIPELINE_STEP
                   and e.payload.get("status") == "completed" and e.payload.get("step") == "agent_run"]
    if outcome in {"admitted", "initial_admission"}:
        assert admissions == ["saved"]
        assert len(router.calls) == (3 if outcome == "admitted" else 2)
        assert not errors and len(completions) == 1
        assert accumulated_message_text(events) == "Final admitido."
        assert not any("Parcial" in e.payload.get("text", "") for e in events)
    else:
        assert admissions == (["saved"] if outcome == "budget_admitted" else [])
        assert not completions and len(errors) == 1
        assert len(router.calls) == ({"budget": 1, "budget_admitted": 2}.get(outcome, 7))
        assert accumulated_message_text(events) == (
            "Final admitido." if admissions else f"Parcial {len(router.calls)}."
        )
        if outcome in {"budget", "budget_admitted"}:
            assert "MAX_MODEL_CALLS_EXCEEDED" in errors[0].payload["mensagem"]


@pytest.mark.asyncio
async def test_autonomous_turn_without_synthesis_still_rejects_exhausted_budget(isolated_agy_storage):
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
@pytest.mark.parametrize("rejection", ["result", "exception"])
async def test_native_stop_exhausts_six_continuations_after_failed_registration(
    isolated_agy_storage, rejection,
):
    attempts = []

    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            assert len(self.calls) <= 14
            if len(self.calls) % 2:
                yield self._tool_chunk(f"rejected-{len(self.calls)}", "registrar_sintese_pesquisa_precos")
            else:
                chunk = final_chunk()
                chunk["choices"][0]["delta"]["content"] = f"Parcial {len(attempts)}."
                yield chunk

    def registrar_sintese_pesquisa_precos() -> dict:
        attempts.append("rejected")
        if rejection == "exception":
            raise ValueError("Sem suporte documental")
        return {"status": "erro", "erro": "Sem suporte documental"}

    router = Router()
    events = [event async for event in WorkspaceAgentRuntime(router).stream_run(
        price_context([registrar_sintese_pesquisa_precos]),
        turn_control=TurnControl("turn-completion", "six-repairs"),
    )]
    assert len(attempts) == 7  # initial attempt plus the existing six continuations
    assert len(router.calls) == 14
    assert accumulated_message_text(events) == "Parcial 7."
    assert sum(e.event_type is AgentEventType.ERROR for e in events) == 1
    assert not any(e.event_type is AgentEventType.PIPELINE_STEP
                   and e.payload.get("status") == "completed" for e in events)


@pytest.mark.asyncio
async def test_native_continuation_preserves_accepted_hitl_and_shares_limit_across_resume(
    isolated_agy_storage, monkeypatch,
):
    import json
    from google.antigravity.hooks import hooks as agy_hooks
    from tests.test_railway_agy_runtime import _RetryingChoiceCheckpointRouter

    stops, chats = [], []
    original_stop, original_chat = agy_hooks.stop, Agent.chat

    def stop(callback):
        async def observe(data):
            result = await callback(data)
            stops.append((data.continuation_count, result.decision))
            return result
        return original_stop(observe)

    async def chat(agent, *args, **kwargs):
        chats.append((agent, args))
        return await original_chat(agent, *args, **kwargs)

    monkeypatch.setattr(agy_hooks, "stop", stop)
    monkeypatch.setattr(Agent, "chat", chat)

    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            index = len(self.calls)
            assert index <= 10, "Continuation budget reset after RESUME"
            if index in {1, 4}:
                yield _RetryingChoiceCheckpointRouter._question_chunk(f"question-{index}")
            elif index == 3:
                chunk = _RetryingChoiceCheckpointRouter._question_chunk("invalid-replay")
                chunk["choices"][0]["delta"]["tool_calls"][0]["function"]["arguments"] = json.dumps({"questions": []})
                yield chunk
            else:
                chunk = final_chunk()
                chunk["choices"][0]["delta"]["content"] = f"Parcial {index}."
                yield chunk

    def registrar_sintese_pesquisa_precos() -> dict:
        pytest.fail("This provider omits synthesis")

    context = price_context([registrar_sintese_pesquisa_precos])
    control = TurnControl(context.workspace_id, "native-hitl-resume-limit")
    router, events = Router(), []

    async def run():
        async for event in WorkspaceAgentRuntime(router).stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is AgentEventType.CHECKPOINT:
                assert await control.answer(event.payload["checkpoint_id"], selected_option_ids=["1"])

    await asyncio.wait_for(run(), timeout=45)
    assert len(chats) == 2  # the second chat belongs only to explicit HITL repair
    assert len(router.calls) == 10
    assert sum(decision == agy_types.StopDecision.CONTINUE for _, decision in stops) == 6
    assert sum(count == 0 for count, _ in stops) >= 2  # native count resets on RESUME
    assert sum(e.event_type is AgentEventType.CHECKPOINT for e in events) == 1
    assert control.latest_answered_interaction()["selected_option_indexes"] == [0]
    recovery_prompt = chats[1][1][0]
    assert '"question": "Qual prioridade?"' in recovery_prompt
    assert '"options": ["Rapidez", "Precisão"]' in recovery_prompt
    assert accumulated_message_text(events) == "Parcial 10."
    assert sum(e.event_type is AgentEventType.ERROR for e in events) == 1
    assert not any(e.event_type is AgentEventType.PIPELINE_STEP
                   and e.payload.get("status") == "completed" for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("interactive", [True, False])
@pytest.mark.parametrize("partial", [True, False])
async def test_fatal_http_error_never_starts_semantic_repair_after_error(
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

    def registrar_sintese_pesquisa_precos() -> dict:
        pytest.fail("Fatal model failure invoked synthesis")

    context = price_context([registrar_sintese_pesquisa_precos])
    control = TurnControl(context.workspace_id, "fatal-http") if interactive else None
    events = [event async for event in WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(),
    ).stream_run(context, turn_control=control)]
    assert state["requests"] == len(plan)
    assert sum(e.event_type is AgentEventType.ERROR for e in events) == 1
    assert not any(e.event_type is AgentEventType.PIPELINE_STEP
                   and e.payload.get("status") == "completed" for e in events)
    assert accumulated_message_text(events) == ("Resultado parcial útil." if partial else "")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["no_investigation", "benchmarking", "tool_unavailable"])
async def test_normal_stop_without_synthesis_obligation_does_not_repair(isolated_agy_storage, mode):
    class Router(_PriceResearchTerminalBoundaryRouter):
        async def astream_raw(self, messages, **kwargs):
            self.calls.append(messages)
            yield final_chunk()

    def registrar_sintese_pesquisa_precos() -> dict:
        pytest.fail("No synthesis obligation in this turn")

    context = price_context([] if mode == "tool_unavailable" else [registrar_sintese_pesquisa_precos])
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
async def test_real_child_output_stays_separate_during_native_root_continuation(
    isolated_agy_storage, monkeypatch,
):
    from google.antigravity.hooks import hooks as agy_hooks
    from tests.test_railway_agy_runtime import _PromptDirectedDeepAnalysisRouter

    stops, admissions = [], []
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
            elif admissions:
                yield final_chunk()
            elif "The required price research synthesis has not been admitted." in str(messages):
                yield self._tool_chunk("root-synthesis", "registrar_sintese_pesquisa_precos")
            else:
                chunk = final_chunk()
                chunk["choices"][0]["delta"]["content"] = "Parcial raiz antes do hook."
                yield chunk

    def registrar_sintese_pesquisa_precos() -> dict:
        admissions.append("saved")
        context.metadata["investigation_synthesis_record"] = {"checkpoint_id": "saved"}
        return {"checkpoint_id": "saved"}

    context = price_context([registrar_sintese_pesquisa_precos])
    context.metadata["deep_analysis_enabled"] = True
    events = [event async for event in WorkspaceAgentRuntime(Router()).stream_run(
        context, turn_control=TurnControl(context.workspace_id, "real-child-native"),
    )]
    root = [e for e in events if e.payload.get("trajectory_kind") != "child"]
    child = [e for e in events if e.payload.get("trajectory_kind") == "child"]
    assert admissions == ["saved"]
    assert accumulated_message_text(root) == "Pesquisa concluída."
    assert accumulated_message_text(child) == "Achado do filho."
    root_ids = {e.payload["trajectory_id"] for e in root if e.payload.get("trajectory_id")}
    assert len(root_ids) == 1
    assert stops and all(trajectory in root_ids for trajectory, _ in stops)
    assert any(decision == agy_types.StopDecision.CONTINUE for _, decision in stops)
    assert not any(e.event_type is AgentEventType.ERROR for e in events)
