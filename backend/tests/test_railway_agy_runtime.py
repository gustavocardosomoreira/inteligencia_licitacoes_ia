"""Issue #97 contract tests for the production AGY runtime cutover.

These tests use the same loopback bridge and SDK-facing configuration as the
application, but replace the external AGY process with a deterministic harness
double.  They are intentionally hermetic: a green result proves the wiring,
projection, continuation, and lifecycle contract without requiring provider
credentials or a Railway deployment.
"""

import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.request import Request, urlopen

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.llm.router_bridge import RouterLLMBridge
from app.services import maestro_agent as maestro_agent_module
from app.services.maestro_agent import (
    AgentStorageConfigurationError,
    MaestroAgentService,
    WorkspaceAgentRuntime,
    _is_retryable_hitl_validation_message,
    _strip_internal_hitl_answer_prefix,
    default_sdk_storage_path,
    validate_agy_storage_configuration,
)
from app.services.turn_activity import project_agent_event, public_agent_event_payload
from app.services.turn_control import TurnControl
from google.antigravity import types as agy_types
from google.antigravity.conversation.conversation import Conversation as AgyConversation
from tests.maestro_hook_support import dispatch_native_tool_completion


def test_startup_storage_validation_requires_a_writable_absolute_root(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "postgresql://db")
    monkeypatch.setattr("app.services.maestro_agent.settings.AGY_STORAGE_DIR", None)

    with pytest.raises(AgentStorageConfigurationError, match="AGY_STORAGE_DIR"):
        validate_agy_storage_configuration()

    storage_root = tmp_path / "agy-volume"
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(storage_root)
    )
    assert Path(validate_agy_storage_configuration()) == storage_root
    assert storage_root.is_dir()

    occupied_by_file = tmp_path / "not-a-directory"
    occupied_by_file.write_text("no volume", encoding="utf-8")
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(occupied_by_file)
    )
    with pytest.raises(AgentStorageConfigurationError, match="armazenamento AGY"):
        validate_agy_storage_configuration()


def test_default_storage_path_is_workspace_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path)
    )
    path = Path(default_sdk_storage_path("workspace-97"))
    assert path == tmp_path / "workspace-97"


class _ContractRouter:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return AIMessage(content="bridge inference ok")


def test_internal_hitl_answer_prefix_is_removed_from_terminal_model_text():
    control = SimpleNamespace(
        latest_answered_interaction=lambda: {
            "question": "Qual prioridade?",
            "options": ["Rapidez", "Precisão"],
            "is_multi_select": False,
            "selected_option_indexes": [0],
            "freeform_response": "",
        }
    )

    assert (
        _strip_internal_hitl_answer_prefix("R1: Rapidez — REPLAY OK", control)
        == "REPLAY OK"
    )
    assert _strip_internal_hitl_answer_prefix("R1: Rapidez", control) == ""
    assert _strip_internal_hitl_answer_prefix("REPLAY OK", control) == "REPLAY OK"


def test_replay_tool_action_validation_error_is_recoverable_only_with_exact_markers():
    assert _is_retryable_hitl_validation_message(
        "InputValidationError: toolAction required in tool call - please retry."
    )
    assert not _is_retryable_hitl_validation_message(
        "InputValidationError: toolAction missing from request."
    )
    assert not _is_retryable_hitl_validation_message(
        "toolAction required in tool call"
    )


class _HarnessResponse:
    def __init__(self, *, cancelled=False):
        self.cancelled = asyncio.Event()
        self.cancel = AsyncMock(side_effect=self._cancel)
        self._cancelled_mode = cancelled

    async def _cancel(self):
        self.cancelled.set()

    @property
    def chunks(self):
        async def stream():
            if self._cancelled_mode:
                while not self.cancelled.is_set():
                    await asyncio.sleep(0)
                return
            yield agy_types.Thought(step_index=0, text="private thought")
            yield agy_types.ToolCall(
                name="custom_tool", id="call-custom", args={"credential": "omit"}
            )
            yield agy_types.ToolResult(
                name="custom_tool", id="call-custom", result={"provider": "omit"}
            )
            yield agy_types.Text(step_index=0, text="first resumed answer")

        return stream()


class _ContractConversation:
    def __init__(self, resumed):
        self.resumed = resumed

    async def receive_steps(self):
        # This is the shape emitted by the packaged AGY harness.  The child
        # trajectory carries only an attribution id; its private text is still
        # reduced by WorkspaceAgentRuntime._events_for_step before projection.
        yield SimpleNamespace(type="COMPACTION", trajectory_id="main", step_index=4)
        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            trajectory_id="child-static",
            step_index=0,
            content_delta="child result",
        )


class _SystemErrorThenHangConversation:
    """SDK seam that reproduces HTTP-0 system error without terminal idle."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if self.agent.chat_calls == 1:
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error="Model produced invalid output.",
                trajectory_id="main",
                step_index=0,
            )
            # The real harness may begin another model attempt after the
            # retryable platform error.  A non-terminal model update is not
            # proof that the turn recovered: that attempt can stall too.
            yield SimpleNamespace(
                type="THINKING",
                status="ACTIVE",
                source="MODEL",
                target="UNKNOWN",
                http_code=0,
                thinking_delta="retrying",
                trajectory_id="main",
                step_index=1,
            )
            await asyncio.Event().wait()
            return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _SystemErrorThenHangAgent:
    instances = []

    def __init__(self, config):
        self.config = config
        self.chat_calls = 0
        self.conversation_id = config.conversation_id or "h" * 32
        self.conversation = _SystemErrorThenHangConversation(self)
        self.responses = []
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def chat(self, _prompt):
        self.chat_calls += 1
        response = _HarnessResponse()
        self.responses.append(response)
        return response


class _SystemErrorThenCancellationResistantConversation:
    """SDK seam where the pending read delays cancellation after HTTP-0."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if self.agent.chat_calls == 1:
            self.agent.system_error_at = asyncio.get_running_loop().time()
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error="Model produced invalid output.",
                trajectory_id="main",
                step_index=0,
            )
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                # asyncio.wait_for waits for this cancellation path to settle,
                # which can postpone recovery well past the liveness deadline.
                await asyncio.sleep(0.25)
                return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _SystemErrorThenCancellationResistantAgent(_SystemErrorThenHangAgent):
    instances = []

    def __init__(self, config):
        super().__init__(config)
        self.conversation = _SystemErrorThenCancellationResistantConversation(self)
        self.system_error_at = None
        self.recovery_chat_at = None

    async def chat(self, prompt):
        response = await super().chat(prompt)
        if self.chat_calls == 2:
            self.recovery_chat_at = asyncio.get_running_loop().time()
        return response


class _EmptyHitlSystemErrorConversation:
    """SDK seam for the deterministic empty ask_question system error."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if not self.agent.is_resumed:
            self.agent.system_error_at = asyncio.get_running_loop().time()
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error=(
                    "The model produced an invalid tool call. "
                    "(model output error: invalid tool call error (invalid_args) "
                    "at least one question is required)"
                ),
                trajectory_id="main",
                step_index=0,
            )
            await asyncio.Event().wait()
            return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _EmptyHitlSystemErrorAgent:
    instances = []

    def __init__(self, config):
        self.config = config
        self.chat_calls = 0
        self.conversation_id = config.conversation_id or "e" * 32
        self.is_resumed = (
            config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME
        )
        self.conversation = _EmptyHitlSystemErrorConversation(self)
        self.responses = []
        self.system_error_at = None
        self.chat_at = None
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def chat(self, _prompt):
        self.chat_calls += 1
        self.chat_at = asyncio.get_running_loop().time()
        response = _HarnessResponse()
        self.responses.append(response)
        return response


class _InvalidHitlSignatureSystemErrorConversation:
    """SDK seam for a deterministic malformed ask_question signature."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if not self.agent.is_resumed:
            self.agent.system_error_at = asyncio.get_running_loop().time()
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error=(
                    "The model produced an invalid tool call. "
                    "(model output error: invalid tool call error (invalid_signature) "
                    "json: cannot unmarshal string into Go struct field "
                    "askQuestionArgs.questions.0.is_multi_select of type bool)"
                ),
                trajectory_id="main",
                step_index=0,
            )
            await asyncio.Event().wait()
            return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _InvalidHitlSignatureSystemErrorAgent(_EmptyHitlSystemErrorAgent):
    instances = []

    def __init__(self, config):
        super().__init__(config)
        self.conversation = _InvalidHitlSignatureSystemErrorConversation(self)


class _RepeatedSystemErrorConversation:
    """SDK seam for a provider retry loop that keeps emitting HTTP-0 errors."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if self.agent.chat_calls == 1:
            step_index = 0
            while True:
                yield SimpleNamespace(
                    type="SYSTEM_MESSAGE",
                    status="ERROR",
                    source="SYSTEM",
                    target="UNKNOWN",
                    http_code=0,
                    error="Model produced invalid output.",
                    trajectory_id="main",
                    step_index=step_index,
                )
                step_index += 1
                await asyncio.sleep(0.01)

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _EmptyModelOutputSystemErrorConversation:
    """SDK seam for the exact provider empty-output failure seen on Railway."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if self.agent.chat_calls == 1:
            self.agent.system_error_at = asyncio.get_running_loop().time()
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error=(
                    'Model produced invalid output. ("model output error: model output '
                    "must contain either output text or tool calls, these cannot both be "
                    'empty, please try again")'
                ),
                trajectory_id="main",
                step_index=0,
            )
            await asyncio.Event().wait()
            return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _RepeatedSystemErrorAgent:
    instances = []

    def __init__(self, config):
        self.config = config
        self.chat_calls = 0
        self.conversation_id = config.conversation_id or "r" * 32
        self.conversation = _RepeatedSystemErrorConversation(self)
        self.responses = []
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def chat(self, _prompt):
        self.chat_calls += 1
        response = _HarnessResponse()
        self.responses.append(response)
        return response


class _EmptyModelOutputSystemErrorAgent(_RepeatedSystemErrorAgent):
    instances = []

    def __init__(self, config):
        super().__init__(config)
        self.system_error_at = None
        self.chat_at = None
        self.conversation = _EmptyModelOutputSystemErrorConversation(self)

    async def chat(self, prompt):
        response = await super().chat(prompt)
        if self.chat_calls > 1:
            self.chat_at = asyncio.get_running_loop().time()
        return response


class _PostHitlGenericSystemErrorConversation:
    """SDK seam for a generic HTTP-0 emitted after an accepted HITL answer."""

    def __init__(self, agent):
        self.agent = agent

    async def receive_steps(self):
        if not self.agent.is_resumed:
            self.agent.system_error_at = asyncio.get_running_loop().time()
            yield SimpleNamespace(
                type="SYSTEM_MESSAGE",
                status="ERROR",
                source="SYSTEM",
                target="UNKNOWN",
                http_code=0,
                error="Model produced invalid output.",
                trajectory_id="main",
                step_index=0,
            )
            await asyncio.Event().wait()
            return

        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            trajectory_id="main",
            step_index=1,
            content_delta="REPLAY OK",
        )


class _PostHitlGenericSystemErrorAgent:
    instances = []

    def __init__(self, config):
        self.config = config
        self.conversation_id = config.conversation_id or "p" * 32
        self.is_resumed = (
            config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME
        )
        self.conversation = _PostHitlGenericSystemErrorConversation(self)
        self.responses = []
        self.system_error_at = None
        self.chat_at = None
        self.chat_prompt = None
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def chat(self, prompt):
        self.chat_at = asyncio.get_running_loop().time()
        self.chat_prompt = prompt
        response = _HarnessResponse()
        self.responses.append(response)
        return response


class _PackagedHarnessAgent:
    configs = []
    responses = []
    tool_invocations = []

    def __init__(self, config):
        self.config = config
        self.configs.append(config)
        self.conversation_id = config.conversation_id or None
        self.conversation = (
            _ContractConversation(resumed=True)
            if config.conversation_id
            else SimpleNamespace(receive_steps=None)
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def chat(self, _prompt):
        # Ask the real loopback bridge for one inference.  This validates the
        # packaged harness endpoint instead of merely inspecting its URL.
        body = json.dumps(
            {"model": self.config.model, "messages": [{"role": "user", "content": "ping"}]}
        ).encode("utf-8")
        with urlopen(
            Request(
                f"{self.config.base_url}/v1/chat/completions",
                data=body,
                headers={"Content-Type": "application/json"},
            ),
            timeout=3,
        ) as response:
            payload = json.load(response)
        assert payload["choices"][0]["message"]["content"] == "bridge inference ok"

        # The harness must be able to continue after a custom tool returns;
        # this call represents the tool runner boundary without exposing its
        # arguments or result in a public event.
        if self.config.tools:
            self.tool_invocations.append(self.config.tools[0]("tool input"))

        if self.conversation_id is None:
            self.conversation_id = "c" * 32
            response = _HarnessResponse()
        else:
            response = _HarnessResponse(cancelled=True)
        self.responses.append(response)
        return response


@pytest.mark.asyncio
async def test_packaged_harness_contract_inference_continuation_compaction_child_and_cancel(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    _PackagedHarnessAgent.configs = []
    _PackagedHarnessAgent.responses = []
    _PackagedHarnessAgent.tool_invocations = []
    router = _ContractRouter()
    runtime = WorkspaceAgentRuntime(
        router,
        bridge_factory=lambda **kwargs: RouterLLMBridge(**kwargs),
        agent_factory=_PackagedHarnessAgent,
    )

    def custom_tool(value):
        return {"result": value, "credential": "must stay private"}

    def context(message, *, session_id=None, tools=None):
        return AgentInputContext(
            workspace_id="harness-97",
            workspace_type="pesquisa_precos",
            descricao_necessidade="objeto",
            criterios={},
            maestro_instructions="",
            user_message=message,
            session_id=session_id,
            tools=tools or [],
            metadata={"system_prompt": "system"},
        )

    first = [
        event
        async for event in runtime.stream_run(
            context("primeiro turno", tools=[custom_tool])
        )
    ]
    second = [
        event
        async for event in runtime.stream_run(
            context("segundo turno", session_id="c" * 32, tools=[custom_tool])
        )
    ]

    assert any(event.event_type is AgentEventType.TOOL_CALL for event in first)
    assert any(event.event_type is AgentEventType.TOOL_RESULT for event in first)
    assert any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "context"
        for event in second
    )
    child = next(event for event in second if event.payload.get("trajectory_id") == "child-static")
    assert child.event_type is AgentEventType.MESSAGE
    assert _PackagedHarnessAgent.configs[0].session_continuation_mode is agy_types.SessionContinuationMode.CREATE_ONLY
    assert _PackagedHarnessAgent.configs[1].session_continuation_mode is agy_types.SessionContinuationMode.RESUME
    assert _PackagedHarnessAgent.configs[0].compaction_config.token_threshold == 100000
    child_config = _PackagedHarnessAgent.configs[0].subagents[0]
    assert child_config.name == "deep-document-analysis"
    assert child_config.capabilities.enabled_tools == []
    assert len(router.calls) == 2
    assert _PackagedHarnessAgent.tool_invocations == [
        {"result": "tool input", "credential": "must stay private"},
        {"result": "tool input", "credential": "must stay private"},
    ]

    control = TurnControl("harness-97", "turn-cancel")
    cancel_task = asyncio.create_task(
        _collect(
            runtime.stream_run(
                context("cancelar", session_id="c" * 32, tools=[custom_tool]),
                turn_control=control,
            )
        )
    )
    await asyncio.wait_for(control.response_ready.wait(), timeout=3)
    await control.cancel()
    cancelled_events = await asyncio.wait_for(cancel_task, timeout=3)
    assert _PackagedHarnessAgent.responses[-1].cancel.await_count == 1
    assert len(router.calls) == 3
    assert not any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
        for event in cancelled_events
    )


@pytest.mark.asyncio
async def test_runtime_recovers_when_system_http0_error_never_reaches_terminal_idle(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        0.05,
        raising=False,
    )
    _SystemErrorThenHangAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_SystemErrorThenHangAgent,
    )
    control = TurnControl("harness-http0-hang", "turn-http0-hang")
    context = AgentInputContext(
        workspace_id="harness-http0-hang",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=1
    )

    agent = _SystemErrorThenHangAgent.instances[-1]
    assert agent.chat_calls == 2
    assert agent.responses[0].cancel.await_count == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )
    assert not any(
        event.event_type is AgentEventType.ERROR
        and "invalid output" in event.payload.get("mensagem", "").lower()
        for event in events
    )


@pytest.mark.asyncio
async def test_runtime_http0_watchdog_does_not_wait_for_cancellation_resistant_step_read(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        0.05,
        raising=False,
    )
    _SystemErrorThenCancellationResistantAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_SystemErrorThenCancellationResistantAgent,
    )
    control = TurnControl("harness-http0-resistant", "turn-http0-resistant")
    context = AgentInputContext(
        workspace_id="harness-http0-resistant",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=1
    )

    agent = _SystemErrorThenCancellationResistantAgent.instances[-1]
    assert agent.chat_calls == 2
    assert agent.system_error_at is not None
    assert agent.recovery_chat_at is not None
    assert agent.recovery_chat_at - agent.system_error_at < 0.2
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_empty_hitl_system_error_recovers_immediately_without_generic_watchdog(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        10.0,
        raising=False,
    )
    _EmptyHitlSystemErrorAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_EmptyHitlSystemErrorAgent,
    )
    control = TurnControl("harness-empty-hitl", "turn-empty-hitl")
    context = AgentInputContext(
        workspace_id="harness-empty-hitl",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=0.5
    )

    assert len(_EmptyHitlSystemErrorAgent.instances) == 2
    first, resumed = _EmptyHitlSystemErrorAgent.instances
    assert first.system_error_at is not None
    assert resumed.chat_at is not None
    assert resumed.chat_at - first.system_error_at < 0.2
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_invalid_hitl_signature_system_error_recovers_immediately_without_generic_watchdog(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        10.0,
        raising=False,
    )
    _InvalidHitlSignatureSystemErrorAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_InvalidHitlSignatureSystemErrorAgent,
    )
    control = TurnControl("harness-invalid-hitl-signature", "turn-invalid-hitl-signature")
    context = AgentInputContext(
        workspace_id="harness-invalid-hitl-signature",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=0.5
    )

    assert len(_InvalidHitlSignatureSystemErrorAgent.instances) == 2
    first, resumed = _InvalidHitlSignatureSystemErrorAgent.instances
    assert first.system_error_at is not None
    assert resumed.chat_at is not None
    assert resumed.chat_at - first.system_error_at < 0.2
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_runtime_recovers_when_system_http0_errors_repeat_without_progress(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        0.05,
        raising=False,
    )
    _RepeatedSystemErrorAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_RepeatedSystemErrorAgent,
    )
    control = TurnControl("harness-http0-repeat", "turn-http0-repeat")
    context = AgentInputContext(
        workspace_id="harness-http0-repeat",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=0.5
    )

    agent = _RepeatedSystemErrorAgent.instances[-1]
    assert agent.chat_calls == 2
    assert agent.responses[0].cancel.await_count == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_empty_model_output_system_error_recovers_immediately_without_generic_watchdog(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        10.0,
        raising=False,
    )
    _EmptyModelOutputSystemErrorAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_EmptyModelOutputSystemErrorAgent,
    )
    control = TurnControl("harness-empty-model-output", "turn-empty-model-output")
    context = AgentInputContext(
        workspace_id="harness-empty-model-output",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue a execução até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=0.5
    )

    agent = _EmptyModelOutputSystemErrorAgent.instances[-1]
    assert agent.system_error_at is not None
    assert agent.chat_at is not None
    assert agent.chat_at - agent.system_error_at < 0.2
    assert agent.chat_calls == 2
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_generic_system_http0_after_accepted_hitl_recovers_immediately_with_replay_context(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        10.0,
        raising=False,
    )
    _PostHitlGenericSystemErrorAgent.instances = []
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        agent_factory=_PostHitlGenericSystemErrorAgent,
    )
    control = TurnControl("harness-post-hitl-http0", "turn-post-hitl-http0")

    interaction = agy_types.AskQuestionInteractionSpec(
        questions=[
            agy_types.AskQuestionEntry(
                question="Qual prioridade?",
                options=[
                    agy_types.AskQuestionOption(id="fast", text="Rapidez"),
                    agy_types.AskQuestionOption(id="safe", text="Precisão"),
                ],
            )
        ]
    )
    interaction_task = asyncio.create_task(control.handle_interaction(interaction))
    pending = await asyncio.wait_for(control.input_ready(), timeout=0.2)
    event_kind, _ = await asyncio.wait_for(control.next_event(), timeout=0.2)
    assert event_kind == "event"
    assert await control.answer(
        pending["checkpoint_id"], selected_option_ids=["safe"]
    ) is True
    await asyncio.wait_for(interaction_task, timeout=0.2)

    context = AgentInputContext(
        workspace_id="harness-post-hitl-http0",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue após a resposta aceita até REPLAY OK.",
        metadata={"system_prompt": "Finalize com REPLAY OK."},
    )

    events = await asyncio.wait_for(
        _collect(runtime.stream_run(context, turn_control=control)), timeout=0.5
    )

    assert len(_PostHitlGenericSystemErrorAgent.instances) == 2
    first, resumed = _PostHitlGenericSystemErrorAgent.instances
    assert first.system_error_at is not None
    assert resumed.is_resumed is True
    assert resumed.chat_at is not None
    assert resumed.chat_at - first.system_error_at < 0.2
    assert resumed.chat_prompt is not None
    assert "Qual prioridade?" in resumed.chat_prompt
    assert '"Precisão"' in resumed.chat_prompt
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


async def _collect(stream):
    return [event async for event in stream]


class _IndependentConversationRouter:
    """Hold conversation A while allowing conversation B to finish immediately."""

    def __init__(self):
        self.a_started = threading.Event()
        self.release_a = threading.Event()
        self.b_finished = threading.Event()

    async def astream_raw(self, messages, **_kwargs):
        message_text = "\n".join(
            str(getattr(message, "content", "")) for message in messages
        )
        if "CONVERSA-A" in message_text:
            self.a_started.set()
            await asyncio.to_thread(self.release_a.wait)
            yield {
                "choices": [{
                    "delta": {"role": "assistant", "content": "A concluída"},
                    "finish_reason": "stop",
                }]
            }
            return

        if "CONVERSA-B" in message_text:
            self.b_finished.set()
            yield {
                "choices": [{
                    "delta": {"role": "assistant", "content": "B concluída"},
                    "finish_reason": "stop",
                }]
            }
            return

        raise AssertionError(f"Prompt inesperado no teste concorrente: {message_text}")


class _SharedStorageBinding:
    def __init__(self, storage_path):
        self.state = SimpleNamespace(
            sdk_conversation_id=None,
            sdk_storage_path=str(storage_path),
            conversation_record_id=None,
        )

    def load(self):
        return self.state

    def persist_identity(self, sdk_conversation_id):
        self.state.sdk_conversation_id = sdk_conversation_id
        return True


@pytest.mark.asyncio
async def test_real_agy_allows_two_conversations_in_same_workspace_to_run_concurrently(
    tmp_path, monkeypatch
):
    """L-15 seam: B must finish while A remains active in the same workspace."""
    storage_path = tmp_path / "agy" / "workspace-shared"
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _IndependentConversationRouter()
    runtime = WorkspaceAgentRuntime(router)

    def context(marker):
        return AgentInputContext(
            workspace_id="workspace-shared",
            workspace_type="pesquisa_precos",
            descricao_necessidade="objeto",
            criterios={},
            maestro_instructions="",
            user_message=marker,
            metadata={"system_prompt": "Responda somente ao pedido atual."},
        )

    persistence_a = _SharedStorageBinding(storage_path)
    persistence_b = _SharedStorageBinding(storage_path)
    task_a = asyncio.create_task(
        _collect(runtime.stream_run(context("CONVERSA-A"), persistence=persistence_a))
    )
    assert await asyncio.to_thread(router.a_started.wait, 5)

    try:
        events_b = await asyncio.wait_for(
            _collect(runtime.stream_run(context("CONVERSA-B"), persistence=persistence_b)),
            timeout=3,
        )
        assert router.b_finished.is_set()
        assert not task_a.done()
        assert any(
            event.event_type is AgentEventType.MESSAGE
            and event.payload.get("text") == "B concluída"
            for event in events_b
        )
    finally:
        router.release_a.set()
        await asyncio.wait_for(task_a, timeout=5)


class _RetryingChoiceCheckpointRouter:
    """Provider boundary double for the Railway duplicate-checkpoint failure."""

    def __init__(self):
        self.calls = []

    @staticmethod
    def _question_chunk(call_id):
        return {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": "ask_question",
                                    "arguments": json.dumps(
                                        {
                                            "questions": [
                                                {
                                                    "question": "Qual prioridade?",
                                                    "options": ["Rapidez", "Precisão"],
                                                    "is_multi_select": False,
                                                }
                                            ]
                                        }
                                    ),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number <= 2:
            # Railway's provider may retry the exact interaction even after it
            # received a valid selected option. The user must not be asked to
            # make the same decision twice within one live turn.
            yield self._question_chunk(f"call-question-{call_number}")
            return

        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "DECISÃO REGISTRADA"},
                    "finish_reason": "stop",
                }
            ]
        }


class _MalformedReplayCheckpointRouter(_RetryingChoiceCheckpointRouter):
    """Provider double for the Railway empty ask_question replay failure."""

    RECOVERY_MARKER = "Continue the interrupted turn after the invalid ask_question call."
    EXACT_REPLAY_MARKERS = (
        '"question": "Qual prioridade?"',
        '"options": ["Rapidez", "Precisão"]',
        '"is_multi_select": false',
    )

    def __init__(self):
        super().__init__()
        self.recovery_seen = False

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        message_text = "\n".join(
            str(getattr(message, "content", "")) for message in messages
        )

        if call_number == 1:
            yield self._question_chunk("call-question-first")
            return

        if (
            self.RECOVERY_MARKER in message_text
            and all(marker in message_text for marker in self.EXACT_REPLAY_MARKERS)
        ):
            if not self.recovery_seen:
                self.recovery_seen = True
                yield self._question_chunk("call-question-replayed")
                return
            yield {
                "choices": [
                    {
                        "delta": {"role": "assistant", "content": "REPLAY OK"},
                        "finish_reason": "stop",
                    }
                ]
            }
            return

        yield {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": f"call-question-invalid-{call_number}",
                                "type": "function",
                                "function": {
                                    "name": "ask_question",
                                    "arguments": json.dumps({"questions": []}),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }


class _MalformedReplayThenEmptyOutputRouter(_MalformedReplayCheckpointRouter):
    """Provider double for the full Railway replay failure sequence."""

    def __init__(self):
        super().__init__()
        self.empty_output_seen = False
        self.recovery_counts = []

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        message_text = "\n".join(
            str(getattr(message, "content", "")) for message in messages
        )
        recovery_count = message_text.count(self.RECOVERY_MARKER)
        self.recovery_counts.append(recovery_count)

        if call_number == 1:
            yield self._question_chunk("call-question-first")
            return

        if recovery_count == 1 and not self.recovery_seen:
            self.recovery_seen = True
            yield self._question_chunk("call-question-replayed")
            return

        if recovery_count == 2:
            self.empty_output_seen = True
            return

        if recovery_count >= 3:
            yield {
                "choices": [
                    {
                        "delta": {"role": "assistant", "content": "REPLAY OK"},
                        "finish_reason": "stop",
                    }
                ]
            }
            return

        # Before the first runtime RESUME, and after the accepted replay within
        # the first recovery session, keep reproducing Railway's empty
        # ask_question provider fault. SDK-level retries may hit this branch
        # more than once before the runtime owns the recovery decision.
        if recovery_count <= 1:
            yield {
                "choices": [
                    {
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": f"call-question-invalid-{call_number}",
                                    "type": "function",
                                    "function": {
                                        "name": "ask_question",
                                        "arguments": json.dumps({"questions": []}),
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
            return


class _PrematureIdenticalReplayTerminalRouter(_RetryingChoiceCheckpointRouter):
    """Provider stops after the first answer although an identical replay was requested."""

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield self._question_chunk("call-question-first")
            return
        if call_number == 2:
            yield {
                "choices": [
                    {
                        "delta": {"role": "assistant", "content": "A2: Rapidez"},
                        "finish_reason": "stop",
                    }
                ]
            }
            return
        if call_number == 3:
            yield self._question_chunk("call-question-replayed")
            return
        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "REPLAY OK"},
                    "finish_reason": "stop",
                }
            ]
        }


class _MultiStageChoiceCheckpointRouter:
    """Provider double for A -> tool -> different B -> final in one live turn."""

    def __init__(self):
        self.calls = []

    @staticmethod
    def _tool_chunk(name, call_id, arguments):
        return {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": name,
                                    "arguments": json.dumps(arguments),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield self._tool_chunk(
                "ask_question",
                "call-question-a",
                {
                    "questions": [
                        {
                            "question": "Qual prioridade?",
                            "options": ["Rapidez", "Precisão"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return
        if call_number == 2:
            yield self._tool_chunk(
                "ferramenta_simples",
                "call-simple-tool",
                {"value": "A"},
            )
            return
        if call_number == 3:
            yield self._tool_chunk(
                "ask_question",
                "call-question-b",
                {
                    "questions": [
                        {
                            "question": "Qual formato?",
                            "options": ["Curto", "Detalhado"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return

        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "FLUXO CONCLUÍDO"},
                    "finish_reason": "stop",
                }
            ]
        }


class _PrematurePostHitlTerminalRouter(_MultiStageChoiceCheckpointRouter):
    """Provider double for Railway ending immediately after the first HITL answer."""

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield self._tool_chunk(
                "ask_question",
                "call-premature-question-a",
                {
                    "questions": [
                        {
                            "question": "Qual prioridade?",
                            "options": ["Rapidez", "Precisão"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return
        if call_number == 2:
            yield {
                "choices": [
                    {
                        "delta": {"role": "assistant", "content": "A2: Curto"},
                        "finish_reason": "stop",
                    }
                ]
            }
            return
        if call_number == 3:
            yield self._tool_chunk(
                "ferramenta_simples",
                "call-premature-simple-tool",
                {"value": "A"},
            )
            return
        if call_number == 4:
            yield self._tool_chunk(
                "ask_question",
                "call-premature-question-b",
                {
                    "questions": [
                        {
                            "question": "Qual formato?",
                            "options": ["Curto", "Detalhado"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return
        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "FLUXO CONCLUÍDO"},
                    "finish_reason": "stop",
                }
            ]
        }


class _ContextDependentPrematurePostHitlRouter(_PrematurePostHitlTerminalRouter):
    """Railway double that only progresses when recovery restates live turn state."""

    async def astream_raw(self, messages, **_kwargs):
        next_call = len(self.calls) + 1
        if next_call == 3:
            message_text = "\n".join(
                str(getattr(message, "content", "")) for message in messages
            )
            if (
                "Original user request:" not in message_text
                or "Latest accepted HITL state:" not in message_text
                or "Qual prioridade?" not in message_text
                or "Rapidez" not in message_text
            ):
                self.calls.append(messages)
                yield {
                    "choices": [
                        {
                            "delta": {"role": "assistant", "content": "A1: Rapidez"},
                            "finish_reason": "stop",
                        }
                    ]
                }
                return
        async for chunk in super().astream_raw(messages, **_kwargs):
            yield chunk


class _RepeatedPostToolPrematureTerminalRouter(_MultiStageChoiceCheckpointRouter):
    """Railway double that needs more explicit continuations after real tool progress."""

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield self._tool_chunk(
                "ask_question",
                "call-repeated-question-a",
                {
                    "questions": [
                        {
                            "question": "Qual prioridade?",
                            "options": ["Rapidez", "Precisão"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return
        if call_number == 2:
            yield self._tool_chunk(
                "ferramenta_simples",
                "call-repeated-simple-tool",
                {"value": "A"},
            )
            return
        if 3 <= call_number <= 6:
            yield {
                "choices": [
                    {
                        "delta": {"role": "assistant", "content": "A2: Curto"},
                        "finish_reason": "stop",
                    }
                ]
            }
            return
        if call_number == 7:
            yield self._tool_chunk(
                "ask_question",
                "call-repeated-question-b",
                {
                    "questions": [
                        {
                            "question": "Qual formato?",
                            "options": ["Curto", "Detalhado"],
                            "is_multi_select": False,
                        }
                    ]
                },
            )
            return
        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "FLUXO CONCLUÍDO"},
                    "finish_reason": "stop",
                }
            ]
        }


class _DuplicateLocalToolAttemptRouter:
    """Provider double that always attempts the same local tool twice."""

    def __init__(self):
        self.calls = []

    @staticmethod
    def _tool_chunk(call_id, value):
        return {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": "ferramenta_simples",
                                    "arguments": json.dumps({"value": value}),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield self._tool_chunk("call-cardinality-a", "A")
            return
        if call_number == 2:
            yield self._tool_chunk("call-cardinality-b", "B")
            return
        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "CARDINALIDADE OK"},
                    "finish_reason": "stop",
                }
            ]
        }


class _PriceResearchTerminalSynthesisRouter:
    """Provider double for a price-research obligation already active at turn start."""

    def __init__(self):
        self.calls = []

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        if len(self.calls) == 1:
            yield {
                "choices": [
                    {
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-price-terminal-synthesis",
                                    "type": "function",
                                    "function": {
                                        "name": "registrar_sintese_pesquisa_precos",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
            return
        yield {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "content": "PESQUISA DE PREÇOS CONCLUÍDA",
                    },
                    "finish_reason": "stop",
                }
            ]
        }


class _PriceResearchTerminalBoundaryRouter:
    """Provider resumes evidence work after an incomplete terminal attempt."""

    def __init__(self):
        self.calls = []

    @staticmethod
    def _tool_chunk(call_id, tool_name):
        return {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": tool_name,
                                    "arguments": "{}",
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        call_number = len(self.calls)
        if call_number == 1:
            yield {
                "choices": [
                    {
                        "delta": {
                            "role": "assistant",
                            "content": "Tentando encerrar antes da síntese canônica.",
                        },
                        "finish_reason": "stop",
                    }
                ]
            }
            return
        if call_number == 2:
            yield self._tool_chunk(
                "call-reopen-price-state",
                "consultar_pesquisa_precos",
            )
            return
        if call_number == 3:
            yield self._tool_chunk("call-resumed-document", "ler_documento")
            return
        if call_number == 4:
            yield self._tool_chunk(
                "call-terminal-price-synthesis",
                "registrar_sintese_pesquisa_precos",
            )
            return
        yield {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "content": "PESQUISA DE PREÇOS CONCLUÍDA",
                    },
                    "finish_reason": "stop",
                }
            ]
        }


class _ReasoningAcrossToolRouter:
    """Provider double for the real AGY reasoning/tool continuation seam."""

    def __init__(self):
        self.calls = []

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        if len(self.calls) == 1:
            yield {
                "choices": [{
                    "delta": {
                        "role": "assistant",
                        "reasoning_details": [
                            {"type": "reasoning.text", "text": "Vou consultar a ferramenta. "},
                            {"type": "reasoning.encrypted", "data": "opaque-private"},
                        ],
                    },
                    "finish_reason": None,
                }]
            }
            yield {
                "choices": [{
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [{
                            "index": 0,
                            "id": "call-reasoning-tool",
                            "type": "function",
                            "function": {
                                "name": "ferramenta_simples",
                                "arguments": json.dumps({"value": "A"}),
                            },
                        }],
                    },
                    "finish_reason": "tool_calls",
                }]
            }
            return

        yield {
            "choices": [{
                "delta": {
                    "role": "assistant",
                    "reasoning_content": "Recebi o resultado e vou responder. ",
                },
                "finish_reason": None,
            }]
        }
        yield {
            "choices": [{
                "delta": {"role": "assistant", "content": "RACIOCÍNIO OK"},
                "finish_reason": "stop",
            }]
        }


class _DelayedReasoningAcrossToolRouter:
    """Proves reasoning is emitted before the provider reaches a tool boundary."""

    def __init__(self):
        self.calls = []
        self.first_tool_emitted = threading.Event()

    async def astream_raw(self, messages, **_kwargs):
        self.calls.append(messages)
        if len(self.calls) == 1:
            yield {
                "choices": [{
                    "delta": {
                        "role": "assistant",
                        "reasoning_content": "Raciocínio ainda em andamento. ",
                    },
                    "finish_reason": None,
                }]
            }
            await asyncio.sleep(0.4)
            self.first_tool_emitted.set()
            yield self._tool_chunk("call-delayed-reasoning-tool", "A")
            return

        yield {
            "choices": [{
                "delta": {"role": "assistant", "content": "STREAM OK"},
                "finish_reason": "stop",
            }]
        }

    @staticmethod
    def _tool_chunk(call_id, value):
        return {
            "choices": [{
                "delta": {
                    "role": "assistant",
                    "tool_calls": [{
                        "index": 0,
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": "ferramenta_simples",
                            "arguments": json.dumps({"value": value}),
                        },
                    }],
                },
                "finish_reason": "tool_calls",
            }]
        }


class _ManualReasoningBridge:
    """Small bridge seam for lifecycle tests that do not need HTTP."""

    model = "router-maestro"
    harness_base_url = "http://127.0.0.1:1"

    def __init__(self):
        self.listener = None
        self.listener_set_count = 0
        self.listener_clear_count = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.clear_reasoning_listener()

    def set_reasoning_listener(self, listener, *, loop=None):
        self.listener = listener
        self.listener_set_count += 1

    def clear_reasoning_listener(self):
        self.listener = None
        self.listener_clear_count += 1

    def emit_reasoning(self, call_key, text):
        if self.listener is not None:
            self.listener(call_key, text)


class _IdleReasoningResponse:
    def __init__(self):
        self.cancelled = asyncio.Event()

    async def cancel(self):
        self.cancelled.set()

    @property
    def chunks(self):
        async def stream():
            await self.cancelled.wait()
            if False:
                yield None

        return stream()


class _IdleReasoningAgent:
    instances = []

    def __init__(self, config):
        self.config = config
        self.conversation_id = config.conversation_id or "r" * 32
        self.conversation = SimpleNamespace()
        self.response = _IdleReasoningResponse()
        self.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def chat(self, _prompt):
        return self.response


class _NativeReasoningConversation:
    async def receive_steps(self):
        yield SimpleNamespace(
            type="THINKING",
            status="ACTIVE",
            source="MODEL",
            target="TARGET_USER",
            thinking_delta="native reasoning",
            trajectory_id="main",
            step_index=0,
        )
        # Real 0.1.23 steps retain the cumulative snapshot after the delta.
        yield SimpleNamespace(
            type="THINKING",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            thinking="native reasoning",
            thinking_delta="",
            trajectory_id="main",
            step_index=0,
        )
        yield SimpleNamespace(
            type="TEXT_RESPONSE",
            status="DONE",
            source="MODEL",
            target="TARGET_USER",
            content_delta="native answer",
            trajectory_id="main",
            step_index=1,
        )


class _NativeReasoningAgent(_IdleReasoningAgent):
    def __init__(self, config):
        super().__init__(config)
        self.conversation = _NativeReasoningConversation()


class _RecordingTurnControl(TurnControl):
    def __init__(self, workspace_id, turn_id):
        super().__init__(workspace_id, turn_id)
        self.published = []
        self.thought_published = asyncio.Event()

    async def publish_event(self, event):
        self.published.append(event)
        if event.event_type is AgentEventType.THOUGHT:
            self.thought_published.set()
        await super().publish_event(event)


class _BlockingThoughtTurnControl(_RecordingTurnControl):
    """Hold THOUGHT publication open to exercise tool-boundary backpressure."""

    def __init__(self, workspace_id, turn_id):
        super().__init__(workspace_id, turn_id)
        self.thought_publish_started = asyncio.Event()
        self.release_thought_publish = asyncio.Event()

    async def publish_event(self, event):
        if event.event_type is AgentEventType.THOUGHT:
            self.thought_publish_started.set()
            await self.release_thought_publish.wait()
        await super().publish_event(event)


@pytest.mark.asyncio
async def test_real_agy_surfaces_reasoning_before_and_after_tool_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _ReasoningAcrossToolRouter()
    runtime = WorkspaceAgentRuntime(router)
    tool_calls = []

    def ferramenta_simples(value: str) -> dict:
        tool_calls.append(value)
        return {"ok": True, "value": value}

    context = AgentInputContext(
        workspace_id="harness-reasoning-tool",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Use ferramenta_simples uma vez e responda.",
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Use a ferramenta solicitada e finalize."},
    )

    events = [
        event
        async for event in runtime.stream_run(context)
    ]
    meaningful = [
        event.event_type
        for event in events
        if event.event_type in {
            AgentEventType.THOUGHT,
            AgentEventType.TOOL_CALL,
            AgentEventType.TOOL_RESULT,
            AgentEventType.MESSAGE,
        }
    ]

    assert tool_calls == ["A"]
    first_thought = meaningful.index(AgentEventType.THOUGHT)
    tool_call = meaningful.index(AgentEventType.TOOL_CALL)
    second_thought = meaningful.index(AgentEventType.THOUGHT, first_thought + 1)
    final_message = meaningful.index(AgentEventType.MESSAGE, second_thought + 1)
    assert first_thought < tool_call < second_thought < final_message
    assert AgentEventType.TOOL_RESULT in meaningful
    thoughts = [
        event.payload.get("text")
        for event in events
        if event.event_type is AgentEventType.THOUGHT
    ]
    assert thoughts == [
        "Vou consultar a ferramenta. ",
        "Recebi o resultado e vou responder. ",
    ]
    assert "opaque-private" not in "".join(str(event.payload) for event in events)
    continuation_assistant_messages = [
        message
        for message in router.calls[1]
        if isinstance(message, AIMessage)
    ]
    assert continuation_assistant_messages[0].additional_kwargs["reasoning_details"] == [
        {"type": "reasoning.text", "text": "Vou consultar a ferramenta. "},
        {"type": "reasoning.encrypted", "data": "opaque-private"},
    ]


@pytest.mark.asyncio
async def test_real_agy_reasoning_delta_arrives_before_delayed_tool_boundary(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _DelayedReasoningAcrossToolRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = _BlockingThoughtTurnControl(
        "harness-live-reasoning-tool",
        "turn-live-reasoning-tool",
    )
    tool_executed = threading.Event()

    def ferramenta_simples(value: str) -> dict:
        tool_executed.set()
        return {"ok": True, "value": value}

    context = AgentInputContext(
        workspace_id="harness-live-reasoning-tool",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Use ferramenta_simples uma vez e responda.",
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Use a ferramenta solicitada e finalize."},
    )

    collect_task = asyncio.create_task(
        _collect(runtime.stream_run(context, turn_control=control))
    )
    await asyncio.wait_for(control.thought_publish_started.wait(), timeout=10)
    provider_reached_tool = await asyncio.to_thread(router.first_tool_emitted.wait, 2)
    tool_released_while_thought_blocked = await asyncio.to_thread(tool_executed.wait, 0.2)
    control.release_thought_publish.set()
    events = await asyncio.wait_for(collect_task, timeout=10)

    assert provider_reached_tool
    assert not tool_released_while_thought_blocked
    assert control.thought_published.is_set()
    assert tool_executed.is_set()
    thought_index = next(
        index
        for index, event in enumerate(events)
        if event.event_type is AgentEventType.THOUGHT
    )
    tool_call_index = next(
        index
        for index, event in enumerate(events)
        if event.event_type is AgentEventType.TOOL_CALL
    )
    assert events[thought_index].payload.get("text") == "Raciocínio ainda em andamento. "
    assert thought_index < tool_call_index
    assert any(
        event.event_type is AgentEventType.TOOL_CALL
        for event in events
    )
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "STREAM OK"
        for event in events
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("sdk_version, listener_count", [("0.2.0", 0), ("0.1.23", 1)])
async def test_newer_agy_harness_uses_native_reasoning_without_bridge_fallback(
    tmp_path, monkeypatch, sdk_version, listener_count
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(maestro_agent_module, "_AGY_SDK_VERSION", sdk_version)
    bridge = _ManualReasoningBridge()
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        bridge_factory=lambda **_kwargs: bridge,
        agent_factory=_NativeReasoningAgent,
    )
    context = AgentInputContext(
        workspace_id="harness-native-reasoning",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Responda usando o reasoning nativo.",
        metadata={"system_prompt": "Finalize."},
    )

    events = [event async for event in runtime.stream_run(context)]

    assert bridge.listener_set_count == listener_count
    assert [
        event.payload.get("text")
        for event in events
        if event.event_type is AgentEventType.THOUGHT
    ] == ["native reasoning"]


@pytest.mark.asyncio
async def test_cancelled_turn_rejects_late_bridge_reasoning(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(maestro_agent_module, "_AGY_SDK_VERSION", "0.1.8")
    bridge = _ManualReasoningBridge()
    runtime = WorkspaceAgentRuntime(
        _ContractRouter(),
        bridge_factory=lambda **_kwargs: bridge,
        agent_factory=_IdleReasoningAgent,
    )
    control = _RecordingTurnControl("harness-cancel-reasoning", "turn-cancel-reasoning")
    context = AgentInputContext(
        workspace_id="harness-cancel-reasoning",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Continue pensando até eu cancelar.",
        metadata={"system_prompt": "Aguarde."},
    )

    collect_task = asyncio.create_task(
        _collect(runtime.stream_run(context, turn_control=control))
    )
    await asyncio.wait_for(control.response_ready.wait(), timeout=1)
    bridge.emit_reasoning("call-before-cancel", "before cancel")
    await asyncio.wait_for(control.thought_published.wait(), timeout=1)

    await control.cancel()
    bridge.emit_reasoning("call-after-cancel", "after cancel")
    await asyncio.wait_for(collect_task, timeout=1)

    assert [
        event.payload.get("text")
        for event in control.published
        if event.event_type is AgentEventType.THOUGHT
    ] == ["before cancel"]
    assert bridge.listener_clear_count >= 1


@pytest.mark.asyncio
async def test_real_agy_choice_resumes_once_without_reopening_the_same_checkpoint(
    tmp_path, monkeypatch
):
    """A selected option is one answer, not an option plus a write-in answer."""
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _RetryingChoiceCheckpointRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl", "turn-hitl")
    context = AgentInputContext(
        workspace_id="harness-hitl",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Pergunte uma vez e continue.",
        metadata={"system_prompt": "Pergunte uma vez e continue."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if (
                event.event_type is AgentEventType.CHECKPOINT
                and event.payload.get("checkpoint_id")
            ):
                accepted = await control.answer(
                    event.payload["checkpoint_id"],
                    selected_option_ids=["1"],
                )
                assert accepted is True

    await asyncio.wait_for(run_turn(), timeout=15)

    checkpoints = [
        event for event in events if event.event_type is AgentEventType.CHECKPOINT
    ]
    assert len(checkpoints) == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "DECISÃO REGISTRADA"
        for event in events
    )


@pytest.mark.asyncio
async def test_real_agy_choice_recovers_from_empty_replay_tool_call_without_second_checkpoint(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        0.05,
        raising=False,
    )
    router = _MalformedReplayCheckpointRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl-invalid-replay", "turn-hitl-invalid-replay")
    context = AgentInputContext(
        workspace_id="harness-hitl-invalid-replay",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Pergunte, repita a mesma pergunta e finalize com REPLAY OK.",
        metadata={"system_prompt": "Repita a mesma pergunta e finalize com REPLAY OK."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is AgentEventType.CHECKPOINT:
                accepted = await control.answer(
                    event.payload["checkpoint_id"], selected_option_ids=["1"]
                )
                assert accepted is True

    await asyncio.wait_for(run_turn(), timeout=15)

    checkpoints = [
        event for event in events if event.event_type is AgentEventType.CHECKPOINT
    ]
    assert len(checkpoints) == 1
    assert router.recovery_seen is True
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_real_agy_choice_recovers_when_replay_faults_end_in_empty_model_output(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.SYSTEM_ERROR_LIVENESS_TIMEOUT_SECONDS",
        0.05,
        raising=False,
    )
    router = _MalformedReplayThenEmptyOutputRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl-invalid-empty", "turn-hitl-invalid-empty")
    context = AgentInputContext(
        workspace_id="harness-hitl-invalid-empty",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Pergunte, repita a mesma pergunta e finalize com REPLAY OK.",
        metadata={"system_prompt": "Repita a mesma pergunta e finalize com REPLAY OK."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is AgentEventType.CHECKPOINT:
                accepted = await control.answer(
                    event.payload["checkpoint_id"], selected_option_ids=["1"]
                )
                assert accepted is True

    await asyncio.wait_for(run_turn(), timeout=15)

    checkpoints = [
        event for event in events if event.event_type is AgentEventType.CHECKPOINT
    ]
    assert len(checkpoints) == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "REPLAY OK"
        for event in events
    )
    assert router.empty_output_seen is True


@pytest.mark.asyncio
async def test_real_agy_continues_until_explicit_identical_hitl_replay_occurs(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _PrematureIdenticalReplayTerminalRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl-replay-count", "turn-hitl-replay-count")
    context = AgentInputContext(
        workspace_id="harness-hitl-replay-count",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message=(
            'Primeiro use HITL para perguntar exatamente "Qual prioridade?" com as opções '
            '"Rapidez" e "Precisão". Depois faça uma SEGUNDA chamada a ask_question com '
            'EXATAMENTE a mesma pergunta e as mesmas opções. Em seguida responda somente REPLAY OK.'
        ),
        metadata={"system_prompt": "Execute toda a sequência solicitada."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is AgentEventType.CHECKPOINT:
                assert await control.answer(
                    event.payload["checkpoint_id"], selected_option_ids=["1"]
                ) is True

    await asyncio.wait_for(run_turn(), timeout=15)

    assert control.interaction_call_count("Qual prioridade?") == 2
    public_messages = [
        event.payload.get("text")
        for event in events
        if event.event_type is AgentEventType.MESSAGE
    ]
    assert "REPLAY OK" in public_messages
    assert "A2: Rapidez" not in public_messages


@pytest.mark.asyncio
async def test_real_agy_choice_can_continue_through_tool_and_different_checkpoint_same_turn(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _MultiStageChoiceCheckpointRouter()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl-multi", "turn-hitl-multi")
    tool_calls = []

    def ferramenta_simples(value: str) -> dict:
        tool_calls.append(value)
        return {"ok": True, "value": value}

    context = AgentInputContext(
        workspace_id="harness-hitl-multi",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Pergunte A, execute a ferramenta, pergunte B e finalize.",
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Execute a sequência solicitada."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is not AgentEventType.CHECKPOINT:
                continue
            selected = "1" if event.payload["pergunta"] == "Qual prioridade?" else "2"
            accepted = await control.answer(
                event.payload["checkpoint_id"], selected_option_ids=[selected]
            )
            assert accepted is True

    await asyncio.wait_for(run_turn(), timeout=15)

    checkpoints = [
        event for event in events if event.event_type is AgentEventType.CHECKPOINT
    ]
    assert [event.payload["pergunta"] for event in checkpoints] == [
        "Qual prioridade?",
        "Qual formato?",
    ]
    assert tool_calls == ["A"]
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "FLUXO CONCLUÍDO"
        for event in events
    )
    assert sum(
        1
        for event in events
        if event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
    ) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "router_cls",
    [
        _PrematurePostHitlTerminalRouter,
        _ContextDependentPrematurePostHitlRouter,
        _RepeatedPostToolPrematureTerminalRouter,
    ],
)
async def test_real_agy_recovers_premature_terminal_until_explicit_same_turn_steps_finish(
    tmp_path, monkeypatch, router_cls
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = router_cls()
    runtime = WorkspaceAgentRuntime(router)
    control = TurnControl("harness-hitl-premature", "turn-hitl-premature")
    tool_calls = []

    def ferramenta_simples(value: str) -> dict:
        tool_calls.append(value)
        return {"ok": True, "value": value}

    context = AgentInputContext(
        workspace_id="harness-hitl-premature",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message=(
            'No MESMO TURNO: use a interface HITL para perguntar "Qual prioridade?" '
            'com as opções "Rapidez" e "Precisão"; depois chame ferramenta_simples '
            'exatamente uma vez; depois pergunte via HITL "Qual formato?" com as opções '
            '"Curto" e "Detalhado"; depois responda somente FLUXO CONCLUÍDO.'
        ),
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Execute toda a sequência no mesmo turno."},
    )
    events = []

    async def run_turn():
        async for event in runtime.stream_run(context, turn_control=control):
            events.append(event)
            if event.event_type is not AgentEventType.CHECKPOINT:
                continue
            selected = "1" if event.payload["pergunta"] == "Qual prioridade?" else "2"
            assert await control.answer(
                event.payload["checkpoint_id"], selected_option_ids=[selected]
            ) is True

    await asyncio.wait_for(run_turn(), timeout=15)

    checkpoints = [
        event.payload["pergunta"]
        for event in events
        if event.event_type is AgentEventType.CHECKPOINT
    ]
    assert checkpoints == ["Qual prioridade?", "Qual formato?"]
    assert control.answered_interaction_questions() == ["Qual prioridade?", "Qual formato?"]
    assert tool_calls == ["A"]
    messages = [
        event.payload.get("text")
        for event in events
        if event.event_type is AgentEventType.MESSAGE
    ]
    assert "A2: Curto" not in messages
    assert set(messages) == {"FLUXO CONCLUÍDO"}
    assert len({
        event.payload.get("step_id")
        for event in events
        if event.event_type is AgentEventType.MESSAGE
    }) == 1


@pytest.mark.asyncio
async def test_real_agy_does_not_treat_user_prompt_as_terminal_price_research_response(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr("app.services.maestro_agent.EXPLICIT_TURN_CONTINUATION_LIMIT", 1)
    router = _PriceResearchTerminalSynthesisRouter()
    runtime = WorkspaceAgentRuntime(router)
    syntheses = []
    cancel_calls = []

    original_cancel = AgyConversation.cancel

    async def record_cancel(conversation):
        cancel_calls.append(conversation)
        await original_cancel(conversation)

    monkeypatch.setattr(AgyConversation, "cancel", record_cancel)

    def registrar_sintese_pesquisa_precos() -> dict:
        """Persist the terminal synthesis required by price research."""
        syntheses.append("done")
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"canonical_finding_ids": []}

    context = AgentInputContext(
        workspace_id="harness-price-research-terminal-source",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Conclua a pesquisa de preços.",
        tools=[registrar_sintese_pesquisa_precos],
        metadata={
            "system_prompt": "Conclua a pesquisa usando a ferramenta canônica.",
            "investigation_id": "investigation-price-terminal-source",
            "investigation_primary_capability": "pesquisa_precos",
            "deep_analysis_enabled": False,
        },
    )
    control = TurnControl(
        context.workspace_id,
        "turn-price-research-terminal-source",
    )

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]

    assert len(router.calls) == 2
    assert syntheses == ["done"]
    assert cancel_calls == []
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "PESQUISA DE PREÇOS CONCLUÍDA"
        for event in events
    )
    assert any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
        for event in events
    )


@pytest.mark.asyncio
async def test_real_agy_explicit_terminal_continuation_does_not_cancel_completed_turn(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")

    class PrematureTerminalRouter:
        def __init__(self):
            self.calls = []

        async def astream_raw(self, messages, **_kwargs):
            self.calls.append(messages)
            if len(self.calls) == 1:
                yield {
                    "choices": [
                        {
                            "delta": {
                                "role": "assistant",
                                "content": "Encerrando cedo sem registrar a síntese.",
                            },
                            "finish_reason": "stop",
                        }
                    ]
                }
                return
            if len(self.calls) == 2:
                yield {
                    "choices": [
                        {
                            "delta": {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call-summary-after-continuation",
                                        "type": "function",
                                        "function": {
                                            "name": "registrar_sintese_pesquisa_precos",
                                            "arguments": "{}",
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                }
                return
            yield {
                "choices": [
                    {
                        "delta": {
                            "role": "assistant",
                            "content": "Pesquisa concluída.",
                        },
                        "finish_reason": "stop",
                    }
                ]
            }

    router = PrematureTerminalRouter()
    runtime = WorkspaceAgentRuntime(router)
    syntheses = []
    cancel_calls = []
    original_cancel = AgyConversation.cancel

    async def record_cancel(conversation):
        cancel_calls.append(conversation)
        await original_cancel(conversation)

    monkeypatch.setattr(AgyConversation, "cancel", record_cancel)

    def registrar_sintese_pesquisa_precos() -> dict:
        syntheses.append("done")
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"canonical_finding_ids": []}

    context = AgentInputContext(
        workspace_id="harness-price-research-explicit-continuation",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Conclua a pesquisa de preços.",
        tools=[registrar_sintese_pesquisa_precos],
        metadata={
            "system_prompt": "Conclua a pesquisa usando a ferramenta canônica.",
            "investigation_id": "investigation-price-explicit-continuation",
            "investigation_primary_capability": "pesquisa_precos",
            "deep_analysis_enabled": False,
        },
    )
    control = TurnControl(
        context.workspace_id,
        "turn-price-research-explicit-continuation",
    )

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]

    assert len(router.calls) == 3
    assert syntheses == ["done"]
    assert cancel_calls == []
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "Pesquisa concluída."
        for event in events
    )


@pytest.mark.asyncio
async def test_price_research_premature_terminal_allows_research_before_synthesis(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _PriceResearchTerminalBoundaryRouter()
    runtime = WorkspaceAgentRuntime(router)
    state_reads = []
    document_reads = []
    syntheses = []

    def consultar_pesquisa_precos() -> dict:
        state_reads.append("read")
        return {"status": "sucesso"}

    def registrar_sintese_pesquisa_precos() -> dict:
        assert document_reads == ["read"]
        syntheses.append("done")
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"canonical_finding_ids": []}

    def ler_documento() -> dict:
        document_reads.append("read")
        return {"status": "sucesso", "text": "Evidência documental para avaliar."}

    context = AgentInputContext(
        workspace_id="harness-price-terminal-boundary",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Conclua a pesquisa de preços com evidência defensável.",
        tools=[consultar_pesquisa_precos, ler_documento, registrar_sintese_pesquisa_precos],
        metadata={
            "system_prompt": "Conclua a pesquisa usando a ferramenta canônica.",
            "investigation_id": "investigation-price-terminal-boundary",
            "investigation_primary_capability": "pesquisa_precos",
            "deep_analysis_enabled": False,
        },
    )
    control = TurnControl(context.workspace_id, "turn-price-terminal-boundary")

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]

    assert state_reads == ["read"]
    assert document_reads == ["read"]
    assert syntheses == ["done"]
    assert len(router.calls) == 5
    continuation_prompt = getattr(router.calls[1][-1], "content", "")
    assert "Do not call any other tool before it" not in continuation_prompt
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "PESQUISA DE PREÇOS CONCLUÍDA"
        for event in events
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user_request", "expected_calls"),
    [
        ("Chame ferramenta_simples exatamente uma vez neste turno.", ["A"]),
        ("Chame ferramenta_simples exatamente duas vezes neste turno.", ["A", "B"]),
    ],
)
async def test_real_agy_enforces_explicit_local_tool_cardinality_without_overblocking(
    tmp_path, monkeypatch, user_request, expected_calls
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _DuplicateLocalToolAttemptRouter()
    runtime = WorkspaceAgentRuntime(router)
    tool_calls = []

    def ferramenta_simples(value: str) -> dict:
        tool_calls.append(value)
        return {"ok": True, "value": value}

    context = AgentInputContext(
        workspace_id="harness-explicit-cardinality",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message=user_request,
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Siga a contagem explícita do usuário e finalize."},
    )
    events = []

    async for event in runtime.stream_run(context):
        events.append(event)

    assert tool_calls == expected_calls
    assert sum(
        1
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
        and event.payload.get("tool_name") == "ferramenta_simples"
    ) == len(expected_calls)
    messages = [
        event.payload.get("text")
        for event in events
        if event.event_type is AgentEventType.MESSAGE
    ]
    assert all("Tool cardinality guard:" not in str(message) for message in messages)
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "CARDINALIDADE OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_explicit_tool_reservation_is_released_when_sdk_never_starts_the_call(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    decisions = []
    executions = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Conversation:
        def __init__(self, agent):
            self.agent = agent

        async def receive_steps(self):
            if self.agent.chat_calls == 1:
                return
                yield  # pragma: no cover

            tool_call = agy_types.ToolCall(
                name="ferramenta_simples",
                id="call-retried-after-orphan-reservation",
                args={},
            )
            yield SimpleNamespace(
                type="TOOL_CALL",
                status="ACTIVE",
                source="MODEL",
                target="ENVIRONMENT",
                trajectory_id="main",
                step_index=1,
                tool_calls=[tool_call],
            )
            yield SimpleNamespace(
                type="TEXT_RESPONSE",
                status="DONE",
                source="MODEL",
                target="TARGET_USER",
                trajectory_id="main",
                step_index=2,
                content="CARDINALIDADE OK",
                content_delta="",
            )

    class FakeAgent:
        conversation_id = "r" * 32

        def __init__(self, config):
            self.config = config
            self.chat_calls = 0
            self.conversation = Conversation(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            self.chat_calls += 1
            decision = await self.config.hooks[0](
                agy_types.ToolCall(name="ferramenta_simples", args={})
            )
            decisions.append(decision.allow)
            if self.chat_calls == 2 and decision.allow:
                executions.append(self.config.tools[0]())
                await dispatch_native_tool_completion(
                    self.config,
                    "ferramenta_simples",
                    "call-retried-after-orphan-reservation",
                    "completed",
                )
            return _HarnessResponse()

    def ferramenta_simples():
        return {"ok": True}

    runtime = WorkspaceAgentRuntime(
        object(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    control = TurnControl("harness-orphan-reservation", "turn-orphan-reservation")
    context = AgentInputContext(
        workspace_id="harness-orphan-reservation",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Chame ferramenta_simples exatamente uma vez neste turno.",
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Execute a chamada solicitada e finalize."},
    )

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]

    assert decisions == [True, True]
    assert executions == [{"ok": True}]
    assert sum(
        1
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
        and event.payload.get("tool_name") == "ferramenta_simples"
    ) == 1
    assert sum(
        1
        for event in events
        if event.event_type is AgentEventType.TOOL_RESULT
        and event.payload.get("tool_name") == "ferramenta_simples"
        and event.payload.get("status") == "completed"
    ) == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "CARDINALIDADE OK"
        for event in events
    )


@pytest.mark.asyncio
async def test_local_tool_completion_is_published_before_later_model_output(
    tmp_path, monkeypatch
):
    """A completed local tool must stop looking active while the AGY turn continues."""
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class PublishingControl(TurnControl):
        def __init__(self):
            super().__init__("harness-live-tool-result", "turn-live-tool-result")
            self.tool_started = asyncio.Event()

        async def publish_event(self, event):
            await super().publish_event(event)
            if event.event_type is AgentEventType.TOOL_CALL:
                self.tool_started.set()

    control = PublishingControl()
    completion_recorded = asyncio.Event()

    class Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                type="TOOL_CALL",
                status="ACTIVE",
                source="MODEL",
                target="ENVIRONMENT",
                trajectory_id="main",
                step_index=1,
                tool_calls=[
                    agy_types.ToolCall(
                        name="ferramenta_simples",
                        id="call-live-tool-result",
                        args={},
                    )
                ],
            )
            await completion_recorded.wait()
            yield SimpleNamespace(
                type="TEXT_RESPONSE",
                status="DONE",
                source="MODEL",
                target="TARGET_USER",
                trajectory_id="main",
                step_index=2,
                content="CONTINUOU APÓS A FERRAMENTA",
                content_delta="",
            )

    class FakeAgent:
        conversation_id = "l" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation()
            self.completion_task = None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            if self.completion_task is not None:
                await self.completion_task
            return None

        async def chat(self, _prompt):
            async def complete_after_public_start():
                await control.tool_started.wait()
                await dispatch_native_tool_completion(
                    self.config,
                    "ferramenta_simples", "call-live-tool-result", "completed"
                )
                completion_recorded.set()

            self.completion_task = asyncio.create_task(complete_after_public_start())
            return _HarnessResponse()

    def ferramenta_simples():
        return {"ok": True}

    runtime = WorkspaceAgentRuntime(
        object(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    context = AgentInputContext(
        workspace_id="harness-live-tool-result",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Use a ferramenta e continue o trabalho.",
        tools=[ferramenta_simples],
        metadata={"system_prompt": "Execute a ferramenta e depois responda."},
    )

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]
    relevant = [
        event.event_type
        for event in events
        if event.event_type
        in {AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT, AgentEventType.MESSAGE}
    ]

    assert relevant.index(AgentEventType.TOOL_RESULT) < relevant.index(AgentEventType.MESSAGE)


class _PromptDirectedDeepAnalysisRouter:
    """Deterministic provider double for the Railway case-11 orchestration seam."""

    def __init__(self, *, relaunch_after_child=False):
        self.calls = []
        self.decisions = []
        self.subagent_launched = False
        self.relaunch_after_child = relaunch_after_child
        self.subagent_requests = 0

    @staticmethod
    def _tool_names(kwargs):
        names = set()
        for tool in kwargs.get("tools") or []:
            if not isinstance(tool, dict):
                continue
            function = tool.get("function") or {}
            if isinstance(function, dict) and function.get("name"):
                names.add(function["name"])
        return names

    @staticmethod
    def _tool_chunk(name, call_id, arguments):
        return {
            "choices": [
                {
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": name,
                                    "arguments": json.dumps(arguments),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    @staticmethod
    def _text_chunk(text):
        return {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ]
        }

    async def astream_raw(self, messages, **kwargs):
        tool_names = self._tool_names(kwargs)
        self.calls.append((messages, tool_names))
        last_message = messages[-1] if messages else None
        last_content = str(getattr(last_message, "content", "")) if last_message else ""
        prompt_text = "\n".join(str(getattr(message, "content", "")) for message in messages)

        if "invoke_subagent" in tool_names:
            if not self.subagent_launched:
                if "análise profunda" in prompt_text.lower():
                    self.subagent_launched = True
                    self.subagent_requests += 1
                    self.decisions.append("invoke_subagent")
                    yield self._tool_chunk(
                        "invoke_subagent",
                        "call-deep-subagent",
                        {
                            "Subagents": [
                                {
                                    "TypeName": "deep-document-analysis",
                                    "Role": "analista documental",
                                    "Prompt": "Analise profundamente o candidato promissor e cite a evidência.",
                                }
                            ]
                        },
                    )
                    return
                self.decisions.append("listar_candidatos")
                yield self._tool_chunk("listar_candidatos", "call-parent-list", {})
                return

            if "<SYSTEM_MESSAGE>" not in last_content:
                self.decisions.append("parent_wait")
                yield self._text_chunk("Aguardando o resultado do subagente.")
                return

            if self.relaunch_after_child and self.subagent_requests == 1:
                self.subagent_requests += 1
                self.decisions.append("invoke_subagent")
                yield self._tool_chunk(
                    "invoke_subagent",
                    "call-deep-subagent-again",
                    {
                        "Subagents": [
                            {
                                "TypeName": "deep-document-analysis",
                                "Role": "analista documental",
                                "Prompt": "Analise novamente o mesmo candidato promissor.",
                            }
                        ]
                    },
                )
                return

            self.decisions.append("parent_final")
            yield self._text_chunk("FINAL: análise profunda concluída com citação ata.pdf p.2")
            return

        if "ler_documento" in tool_names:
            if "Tool response for ler_documento:" not in last_content:
                self.decisions.append("ler_documento")
                yield self._tool_chunk("ler_documento", "call-child-read", {})
                return
            self.decisions.append("child_final")
            yield self._text_chunk("Achado: preço verificado em ata.pdf p.2")
            return

        self.decisions.append("fallback_final")
        yield self._text_chunk("fim")


class _ForcedDelegationProbeRouter(_PromptDirectedDeepAnalysisRouter):
    """Observe whether explicit Deep Path forces only the launch decision."""

    def __init__(self):
        super().__init__()
        self.parent_tool_choices = []

    async def astream_raw(self, messages, **kwargs):
        tool_names = self._tool_names(kwargs)
        if "invoke_subagent" in tool_names:
            self.parent_tool_choices.append(kwargs.get("tool_choice"))
        async for chunk in super().astream_raw(messages, **kwargs):
            yield chunk


class _CandidateSelectingDeepAnalysisRouter(_PromptDirectedDeepAnalysisRouter):
    """Match case 12: parent selects a candidate before launching the child."""

    async def astream_raw(self, messages, **kwargs):
        tool_names = self._tool_names(kwargs)
        prompt_text = "\n".join(str(getattr(message, "content", "")) for message in messages)

        if "invoke_subagent" in tool_names and not self.subagent_launched:
            if "Tool response for listar_candidatos:" not in prompt_text:
                self.decisions.append("listar_candidatos")
                yield self._tool_chunk("listar_candidatos", "call-parent-list", {})
                return
            if "Tool response for obter_detalhes_candidato:" not in prompt_text:
                self.decisions.append("obter_detalhes_candidato")
                yield self._tool_chunk(
                    "obter_detalhes_candidato", "call-parent-detail", {"candidate_id": "cand-1"}
                )
                return

        async for chunk in super().astream_raw(messages, **kwargs):
            yield chunk


class _ParentChildSessionOverlapRouter:
    """Keep a child tool commit open while the parent emits a visible response."""

    def __init__(self, commit_started):
        self.commit_started = commit_started
        self.subagent_launched = False
        self.child_tool_requested = False

    async def astream_raw(self, messages, **kwargs):
        tool_names = _PromptDirectedDeepAnalysisRouter._tool_names(kwargs)
        last_message = messages[-1] if messages else None
        last_content = str(getattr(last_message, "content", "")) if last_message else ""

        if "invoke_subagent" in tool_names:
            if not self.subagent_launched:
                self.subagent_launched = True
                yield _PromptDirectedDeepAnalysisRouter._tool_chunk(
                    "invoke_subagent",
                    "call-overlap-subagent",
                    {
                        "Subagents": [{
                            "TypeName": "deep-document-analysis",
                            "Role": "analista documental",
                            "Prompt": "Salve a análise e retorne o achado.",
                        }]
                    },
                )
                return
            if "<SYSTEM_MESSAGE>" in last_content:
                yield _PromptDirectedDeepAnalysisRouter._text_chunk("síntese final")
                return
            await asyncio.to_thread(self.commit_started.wait, 2)
            yield _PromptDirectedDeepAnalysisRouter._text_chunk(
                "resposta intermediária visível"
            )
            return

        if "ler_documento" in tool_names:
            if not self.child_tool_requested:
                self.child_tool_requested = True
                yield _PromptDirectedDeepAnalysisRouter._tool_chunk(
                    "ler_documento", "call-child-save", {}
                )
                return
            yield _PromptDirectedDeepAnalysisRouter._text_chunk("achado filho")
            return

        yield _PromptDirectedDeepAnalysisRouter._text_chunk("fim")


@pytest.mark.asyncio
async def test_real_agy_parent_events_do_not_share_the_child_tool_database_session(
    tmp_path, monkeypatch
):
    """A child tool may commit while the parent stream keeps projecting events."""
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True
    )
    engine = create_engine(
        f"sqlite:///{tmp_path / 'wave2-session-overlap.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    request_session = Session()
    request_session.add(
        Workspace(
            id="harness-parent-child-session-overlap",
            descricao_necessidade="objeto",
            criterios_json="{}",
        )
    )
    request_session.commit()
    request_session.execute(text("SELECT 1"))
    request_session.commit()
    created_sessions = []
    commit_enabled = threading.Event()
    commit_started = threading.Event()
    release_commit = threading.Event()
    session_errors = []

    def new_session():
        session = Session()
        created_sessions.append(session)
        return session

    monkeypatch.setattr("app.db.session.SessionLocal", new_session)

    @event.listens_for(engine, "commit")
    def hold_child_commit(_connection):
        if commit_enabled.is_set():
            commit_started.set()
            release_commit.wait(timeout=2)

    def fake_create_scoped_domain_tools(session_factory, *_args, **_kwargs):
        # Use an admitted child tool. The old fixture executed a filtered-out
        # parent tool in 0.1.8, which is not available to the child in 0.1.23.
        def ler_documento():
            db = session_factory()
            created_sessions.append(db)
            db.execute(text("SELECT 1"))
            commit_enabled.set()
            db.commit()
            return {"status": "salvo"}

        return [ler_documento]

    monkeypatch.setattr(
        "app.services.maestro_agent.create_scoped_domain_tools",
        fake_create_scoped_domain_tools,
    )
    router = _ParentChildSessionOverlapRouter(commit_started)
    context = AgentInputContext(
        workspace_id="harness-parent-child-session-overlap",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Faça análise profunda de um candidato.",
    )
    events = []

    try:
        async def consume_turn():
            async for item in MaestroAgentService(router).stream_run(
                context, db=request_session
            ):
                events.append(item)
                if (
                    item.event_type is AgentEventType.MESSAGE
                    and item.payload.get("text") == "resposta intermediária visível"
                ):
                    try:
                        request_session.execute(text("SELECT 1"))
                    except Exception as exc:
                        session_errors.append(str(exc))
                    finally:
                        release_commit.set()

        # The real AGY harness may need several seconds to start under the full
        # backend suite. This test asserts session isolation, not turn latency.
        await asyncio.wait_for(consume_turn(), timeout=20)
    finally:
        release_commit.set()
        for session in created_sessions:
            session.close()
        request_session.close()
        engine.dispose()

    assert commit_started.is_set(), [(item.event_type.value, item.payload) for item in events]
    assert any(
        item.event_type is AgentEventType.PIPELINE_STEP
        and item.payload == {"step": "agent_run", "status": "completed"}
        for item in events
    )
    assert session_errors == []


@pytest.mark.asyncio
async def test_real_agy_case12_child_is_attributed_after_parent_candidate_selection(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _CandidateSelectingDeepAnalysisRouter()

    def listar_candidatos():
        return [{"id": "cand-1", "potencial": 0.95}]

    def obter_detalhes_candidato(candidate_id: str):
        return {"id": candidate_id, "arquivos": ["ata.pdf"]}

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-case12-parent-selection",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message="Faça análise profunda de um candidato e mostre o progresso da trajetória filha.",
        tools=[listar_candidatos, obter_detalhes_candidato, ler_documento],
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)

    events = await asyncio.wait_for(
        _collect(WorkspaceAgentRuntime(router).stream_run(context)), timeout=15
    )

    assert router.decisions[:3] == [
        "listar_candidatos",
        "obter_detalhes_candidato",
        "invoke_subagent",
    ]
    child_events = [
        event
        for event in events
        if event.payload.get("trajectory_kind") == "child"
        and event.payload.get("parent_trajectory_id")
    ]
    assert child_events, "Case 12 must expose a verified child after parent candidate selection"
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "Achado: preço verificado" in event.payload.get("text", "")
        for event in child_events
    )


@pytest.mark.asyncio
async def test_real_agy_explicit_deep_analysis_delegates_before_parent_tool_expansion(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _PromptDirectedDeepAnalysisRouter()

    def listar_candidatos():
        return [{"id": "cand-1", "potencial": 0.95}]

    def obter_detalhes_candidato():
        return {"id": "cand-1", "arquivos": ["ata.pdf"]}

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-deep-analysis",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message=(
            "Faça análise profunda de um candidato promissor nesta conversa "
            "e apresente o resultado final com citações."
        ),
        tools=[listar_candidatos, obter_detalhes_candidato, ler_documento],
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)
    runtime = WorkspaceAgentRuntime(router)

    events = await asyncio.wait_for(_collect(runtime.stream_run(context)), timeout=15)

    logical_tool_calls = {
        (event.payload.get("tool_name"), event.payload.get("call_id"))
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
    }
    assert router.decisions[0] == "invoke_subagent"
    assert router.decisions.count("invoke_subagent") == 1
    assert not any(name == "listar_candidatos" for name, _ in logical_tool_calls)
    assert any(name == "ler_documento" for name, _ in logical_tool_calls)
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "FINAL: análise profunda concluída" in event.payload.get("text", "")
        for event in events
    )


@pytest.mark.asyncio
async def test_real_agy_explicit_deep_analysis_leaves_parent_strategy_choice_adaptive(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _ForcedDelegationProbeRouter()

    def listar_candidatos():
        return [{"id": "cand-1", "potencial": 0.95}]

    def obter_detalhes_candidato(candidate_id: str = "cand-1"):
        return {"id": candidate_id, "arquivos": ["ata.pdf"]}

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-deep-analysis-forced-launch",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message="Faça análise profunda de um candidato e mostre o progresso da trajetória filha.",
        tools=[listar_candidatos, obter_detalhes_candidato, ler_documento],
        metadata={
            "workspace_context": {
                "directory": [{"id": "cand-1", "potencial": 0.95}],
            }
        },
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)

    events = await asyncio.wait_for(
        _collect(WorkspaceAgentRuntime(router).stream_run(context)), timeout=15
    )

    assert router.parent_tool_choices
    assert all(choice == "auto" for choice in router.parent_tool_choices)
    assert router.decisions[0] == "invoke_subagent"
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "FINAL: análise profunda concluída" in event.payload.get("text", "")
        for event in events
    )


@pytest.mark.asyncio
async def test_real_agy_model_can_launch_second_focused_trajectory_without_app_budget(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _PromptDirectedDeepAnalysisRouter(relaunch_after_child=True)

    def listar_candidatos():
        return [{"id": "cand-1", "potencial": 0.95}]

    def obter_detalhes_candidato():
        return {"id": "cand-1", "arquivos": ["ata.pdf"]}

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-deep-analysis-relaunch",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message=(
            "Faça análise profunda de um candidato promissor nesta conversa "
            "e apresente o resultado final com citações."
        ),
        tools=[listar_candidatos, obter_detalhes_candidato, ler_documento],
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)
    runtime = WorkspaceAgentRuntime(router)

    events = await asyncio.wait_for(_collect(runtime.stream_run(context)), timeout=15)

    child_read_calls = [
        event
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
        and event.payload.get("tool_name") == "ler_documento"
    ]
    assert router.decisions.count("invoke_subagent") == 2
    assert len(child_read_calls) == 2
    messages = [
        event.payload.get("text", "")
        for event in events
        if event.event_type is AgentEventType.MESSAGE
    ]
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "FINAL: análise profunda concluída" in event.payload.get("text", "")
        for event in events
    ), (router.decisions, messages)


class _ExpansionFirstDeepAnalysisRouter(_PromptDirectedDeepAnalysisRouter):
    """The provider repeats an offered document tool even after hook rejection."""

    def __init__(self):
        super().__init__()
        self.parent_lookup_attempts = 0

    async def astream_raw(self, messages, **kwargs):
        tool_names = self._tool_names(kwargs)
        if ("invoke_subagent" in tool_names and "ler_documento" in tool_names
                and not self.subagent_launched):
            self.parent_lookup_attempts += 1
            if self.parent_lookup_attempts <= 2:
                self.decisions.append("parent_read_attempt")
                yield self._tool_chunk("ler_documento", f"parent-read-{self.parent_lookup_attempts}", {})
                return
            yield self._text_chunk("PARENT_ONLY: continuing document research without a child")
            return
        async for chunk in super().astream_raw(messages, **kwargs):
            yield chunk


@pytest.mark.asyncio
@pytest.mark.parametrize("user_message", [
    "Faça análise profunda de um candidato promissor nesta conversa e apresente o resultado final com citações.",
    "Faça análise profunda de um candidato e mostre o progresso da trajetória filha.",
])
async def test_real_agy_explicit_deep_analysis_can_finish_with_bounded_parent_reads(
    tmp_path, monkeypatch, user_message
):
    monkeypatch.setattr("app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy"))
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _ExpansionFirstDeepAnalysisRouter()

    def listar_candidatos():
        return [{"id": "cand-1", "arquivos": ["ata.pdf"]}]

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-deep-analysis-parent-expansion",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message=user_message,
        tools=[listar_candidatos, ler_documento],
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)
    events = await asyncio.wait_for(_collect(WorkspaceAgentRuntime(router).stream_run(context)), timeout=15)

    assert router.parent_lookup_attempts == 3
    assert sum(
        1
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
        and event.payload.get("tool_name") == "ler_documento"
    ) == 2
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "PARENT_ONLY: continuing document research without a child"
        in event.payload.get("text", "")
        for event in events
    )
    assert not any(event.payload.get("trajectory_kind") == "child" for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("user_message", [
    "Leia o documento e resuma o preço.",
    "Não faça análise profunda; leia somente este documento.",
])
async def test_real_agy_document_read_without_deep_request_stays_in_parent(
    tmp_path, monkeypatch, user_message
):
    monkeypatch.setattr("app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy"))
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _ExpansionFirstDeepAnalysisRouter()

    def ler_documento():
        return {"arquivo": "ata.pdf", "pagina": 2, "texto": "Preço unitário: R$ 10,00"}

    context = AgentInputContext(
        workspace_id="harness-parent-document-read",
        workspace_type="pesquisa_precos",
        descricao_necessidade="aquisição de materiais",
        criterios={},
        maestro_instructions="",
        user_message=user_message,
        tools=[ler_documento],
    )
    context.metadata["system_prompt"] = MaestroAgentService(router).build_system_prompt(context)
    events = await asyncio.wait_for(_collect(WorkspaceAgentRuntime(router).stream_run(context)), timeout=15)

    assert any(
        event.event_type is AgentEventType.MESSAGE
        and "PARENT_ONLY:" in event.payload.get("text", "")
        for event in events
    )
    assert not any(event.payload.get("trajectory_kind") == "child" for event in events)


def test_security_projection_allow_lists_all_private_runtime_payloads():
    private_values = (
        "Bearer top-secret",
        "raw-tool-argument",
        "raw-provider-payload",
        "signature-value",
        "hidden chain of thought",
    )
    events = [
        AgentEvent(AgentEventType.THOUGHT, {"text": private_values[-1]}),
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "custom_tool", "args": private_values[1], "credential": private_values[0]},
        ),
        AgentEvent(
            AgentEventType.TOOL_RESULT,
            {"tool_name": "custom_tool", "result": private_values[2], "signature": private_values[3]},
        ),
        AgentEvent(AgentEventType.ERROR, {"mensagem": private_values[2]}),
    ]
    for event in events:
        encoded = json.dumps(
            {
                "live": public_agent_event_payload(event),
                "persisted": project_agent_event(event),
            },
            ensure_ascii=False,
        )
        assert all(value not in encoded for value in private_values)


def test_active_api_paths_use_workspace_runtime_only():
    endpoints = Path(__file__).parents[1] / "app" / "api" / "workspace_endpoints.py"
    source = endpoints.read_text(encoding="utf-8")
    assert "from app.services.workspace_agent import WorkspaceAgent" not in source
    assert "deep_analysis/scan" not in source
    assert "deep_analysis/sample" not in source
    assert "NotebookLMService" not in source
    assert "MaestroAgentService(" in source
    assert ".stream_run(" in source

    tools = (Path(__file__).parents[1] / "app" / "domain" / "tools.py").read_text(
        encoding="utf-8"
    )
    assert "CrossExaminerSubagent" not in tools

    assert not (Path(__file__).parents[1] / "app" / "api" / "analysis_stream.py").exists()

    main = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    assert main.index("validate_agy_storage_configuration()") < main.index(
        "inicializar_banco()"
    )
