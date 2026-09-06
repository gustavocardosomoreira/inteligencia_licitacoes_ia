import asyncio
from unittest.mock import MagicMock

import pytest

from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.services.e2e_agent import E2EAgentService
from app.services.maestro_agent import WorkspaceAgentRuntime
from app.services.turn_control import TurnControl, TurnExecutionRegistry, turn_execution_registry


class _Bridge:
    model = "router-maestro"
    base_url = "http://127.0.0.1:1234/v1"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


def _context(turn_id: str) -> AgentInputContext:
    return AgentInputContext(
        workspace_id="workspace-control",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="executar",
        metadata={"system_prompt": "prompt", "turn_id": turn_id},
    )


@pytest.mark.asyncio
async def test_live_turn_cancel_invokes_response_cancel_and_emits_stopped():
    control = TurnControl("workspace-control", "turn-cancel")
    response_cancelled = asyncio.Event()

    class Response:
        @property
        def chunks(self):
            async def stream():
                await response_cancelled.wait()
                raise asyncio.CancelledError()
                yield  # pragma: no cover

            return stream()

        async def cancel(self):
            response_cancelled.set()

    class Agent:
        def __init__(self, _config):
            self.conversation_id = "c" * 32

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=Agent,
    )
    task = asyncio.create_task(
        _collect(runtime.stream_run(_context("turn-cancel"), turn_control=control))
    )
    await control.response_ready.wait()

    await control.cancel()
    events = await task

    assert control.cancel_requested is True
    assert any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "turn", "status": "stopped"}
        for event in events
    )


@pytest.mark.asyncio
async def test_live_interaction_emits_generic_checkpoint_and_resumes_with_answer():
    control = TurnControl("workspace-control", "turn-input")

    class Response:
        @property
        def chunks(self):
            async def stream():
                from google.antigravity import types

                yield types.Text(step_index=0, text="resumed")

            return stream()

    class Agent:
        def __init__(self, config):
            self.config = config
            self.conversation_id = "d" * 32

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            from google.antigravity import hooks
            from google.antigravity import types

            hook = next(
                hook for hook in self.config.hooks
                if isinstance(hook, hooks.OnInteractionHook)
            )
            interaction = types.AskQuestionInteractionSpec(
                questions=[
                    types.AskQuestionEntry(
                        question="Qual escopo?",
                        options=[types.AskQuestionOption(id="1", text="Completo")],
                    )
                ]
            )
            self.answer = asyncio.create_task(hook.run(None, interaction))
            return Response()

    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=Agent,
    )
    task = asyncio.create_task(
        _collect(runtime.stream_run(_context("turn-input"), turn_control=control))
    )
    pending = await asyncio.wait_for(control.input_ready(), timeout=5)

    assert pending["question"] == "Qual escopo?"
    assert pending["options"] == [{"id": "1", "label": "Completo"}]
    assert "conversation" not in pending
    assert "interaction" not in pending

    assert await control.answer(pending["checkpoint_id"], "Completo") is True
    events = await task

    assert any(
        event.event_type is AgentEventType.CHECKPOINT
        and event.payload["pergunta"] == "Qual escopo?"
        for event in events
    )
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload["text"] == "resumed"
        for event in events
    )
    assert any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
        for event in events
    )


@pytest.mark.asyncio
async def test_registry_rejects_answer_after_process_restart():
    registry = TurnExecutionRegistry()
    assert await registry.answer("missing-turn", "checkpoint", "answer") is False


@pytest.mark.asyncio
async def test_live_interaction_exposes_at_most_three_user_options():
    control = TurnControl("workspace-control", "turn-three-options")
    from google.antigravity import types

    interaction = types.AskQuestionInteractionSpec(
        questions=[
            types.AskQuestionEntry(
                question="Qual candidato?",
                options=[
                    types.AskQuestionOption(id=str(index), text=f"Candidato {index}")
                    for index in range(1, 7)
                ],
            )
        ]
    )
    hook_task = asyncio.create_task(control.handle_interaction(interaction))
    pending = await control.input_ready()

    assert pending["options"] == [
        {"id": "1", "label": "Candidato 1"},
        {"id": "2", "label": "Candidato 2"},
        {"id": "3", "label": "Candidato 3"},
    ]

    assert await control.answer(
        pending["checkpoint_id"],
        selected_option_ids=["1"],
    ) is True
    result = await hook_task
    assert result.responses[0].selected_option_ids == ["1"]
    assert result.responses[0].freeform_response == ""


@pytest.mark.asyncio
async def test_identical_interaction_replay_reuses_answer_with_regenerated_option_ids():
    control = TurnControl("workspace-control", "turn-replayed-input")
    from google.antigravity import types

    first = types.AskQuestionInteractionSpec(
        questions=[
            types.AskQuestionEntry(
                question="Qual prioridade?",
                options=[
                    types.AskQuestionOption(id="first-fast", text="Rapidez"),
                    types.AskQuestionOption(id="first-safe", text="Precisão"),
                ],
            )
        ]
    )
    first_task = asyncio.create_task(control.handle_interaction(first))
    pending = await asyncio.wait_for(control.input_ready(), timeout=1)
    event_kind, _ = await asyncio.wait_for(control.next_event(), timeout=1)

    assert event_kind == "event"
    assert await control.answer(
        pending["checkpoint_id"],
        selected_option_ids=["first-safe"],
    ) is True
    first_result = await asyncio.wait_for(first_task, timeout=1)
    assert first_result.responses[0].selected_option_ids == ["first-safe"]
    assert control.latest_answered_interaction() == {
        "question": "Qual prioridade?",
        "options": ["Rapidez", "Precisão"],
        "is_multi_select": False,
        "selected_option_indexes": [1],
        "freeform_response": "",
    }

    replay = types.AskQuestionInteractionSpec(
        questions=[
            types.AskQuestionEntry(
                question="Qual prioridade?",
                options=[
                    types.AskQuestionOption(id="second-fast", text="Rapidez"),
                    types.AskQuestionOption(id="second-safe", text="Precisão"),
                ],
            )
        ]
    )
    replayed = await asyncio.wait_for(control.handle_interaction(replay), timeout=0.2)

    assert replayed.cancelled is False
    assert replayed.responses[0].selected_option_ids == ["second-safe"]
    assert replayed.responses[0].freeform_response == ""
    assert control.pending_input is None
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(control.next_event(), timeout=0.05)


@pytest.mark.asyncio
async def test_e2e_checkpoint_fixture_honors_selected_option_ids(monkeypatch):
    turn_id = "turn-e2e-selected-option"
    control = TurnControl("workspace-control", turn_id)
    monkeypatch.setattr(
        turn_execution_registry,
        "get",
        lambda candidate_turn_id: control if candidate_turn_id == turn_id else None,
    )

    task = asyncio.create_task(
        _collect(E2EAgentService("checkpoint_three_options").stream_run(_context(turn_id)))
    )
    pending = await asyncio.wait_for(control.input_ready(), timeout=5)

    assert await control.answer(
        pending["checkpoint_id"],
        selected_option_ids=["opt-2"],
    ) is True
    events = await asyncio.wait_for(task, timeout=5)

    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload["text"] == "Continuação E2E após opção 2."
        for event in events
    )


@pytest.mark.asyncio
async def test_cancelling_a_pending_input_returns_cancelled_to_agy():
    control = TurnControl("workspace-control", "turn-input-cancel")
    from google.antigravity import types

    interaction = types.AskQuestionInteractionSpec(
        questions=[types.AskQuestionEntry(question="Continuar?", options=[])]
    )
    hook_task = asyncio.create_task(control.handle_interaction(interaction))
    await control.input_ready()

    await control.cancel()
    result = await hook_task

    assert result.cancelled is True
    assert control.pending_input is None


async def _collect(events):
    return [event async for event in events]
