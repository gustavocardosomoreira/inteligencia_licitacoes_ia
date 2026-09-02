"""Issue #97 contract tests for the production AGY runtime cutover.

These tests use the same loopback bridge and SDK-facing configuration as the
application, but replace the external AGY process with a deterministic harness
double.  They are intentionally hermetic: a green result proves the wiring,
projection, continuation, and lifecycle contract without requiring provider
credentials or a Railway deployment.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.request import Request, urlopen

import pytest
from langchain_core.messages import AIMessage

from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.llm.router_bridge import RouterLLMBridge
from app.services.maestro_agent import (
    AgentStorageConfigurationError,
    WorkspaceAgentRuntime,
    default_sdk_storage_path,
    validate_agy_storage_configuration,
)
from app.services.turn_activity import project_agent_event, public_agent_event_payload
from app.services.turn_control import TurnControl
from google.antigravity import types as agy_types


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
    assert _PackagedHarnessAgent.configs[0].capabilities.compaction_threshold == 50000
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


async def _collect(stream):
    return [event async for event in stream]


class _RepeatedChoiceCheckpointRouter:
    """Provider boundary double for the Railway duplicate-checkpoint failure."""

    def __init__(self):
        self.calls = []
        self.model_results = []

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
        self.model_results.extend(
            str(message.content)
            for message in messages
            if isinstance(message, AIMessage) and message.content
        )
        call_number = len(self.calls)
        if call_number == 1:
            yield self._question_chunk("call-question-1")
            return

        if call_number == 2 and "A1: Rapidez, 1" in self.model_results:
            # This is the exact ambiguous transcript observed before Railway
            # opened the same checkpoint again with a fresh application id.
            yield self._question_chunk("call-question-2")
            return

        yield {
            "choices": [
                {
                    "delta": {"role": "assistant", "content": "DECISÃO REGISTRADA"},
                    "finish_reason": "stop",
                }
            ]
        }


@pytest.mark.asyncio
async def test_real_agy_choice_resumes_once_without_reopening_the_same_checkpoint(
    tmp_path, monkeypatch
):
    """A selected option is one answer, not an option plus a write-in answer."""
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(tmp_path / "agy")
    )
    monkeypatch.setattr("app.services.maestro_agent.settings.DATABASE_URL", "sqlite://")
    router = _RepeatedChoiceCheckpointRouter()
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
        event
        for event in events
        if event.event_type is AgentEventType.CHECKPOINT
        and event.payload.get("checkpoint_id")
    ]
    assert len(checkpoints) == 1
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "DECISÃO REGISTRADA"
        for event in events
    )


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
    assert "MaestroAgentService().stream_run" in source

    tools = (Path(__file__).parents[1] / "app" / "domain" / "tools.py").read_text(
        encoding="utf-8"
    )
    assert "CrossExaminerSubagent" not in tools

    analysis = (Path(__file__).parents[1] / "app" / "api" / "analysis_stream.py").read_text(
        encoding="utf-8"
    )
    assert '"/{workspace_id}/deep_mode/stream"' not in analysis
    assert "_deep_mode_batch_event_generator" not in analysis

    main = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    assert main.index("validate_agy_storage_configuration()") < main.index(
        "inicializar_banco()"
    )
