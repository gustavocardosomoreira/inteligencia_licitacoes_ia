from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceTurn
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import InvestigationExecutionPolicy, WorkspaceAgentRuntime
from app.services.turn_activity import TurnActivityService, public_agent_event_payload, serialize_activity
from app.services.workspace_trajectory import WorkspaceTrajectoryService
from google.antigravity import types as agy_types


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _workspace_and_parent(db_session):
    workspace = Workspace(
        id="trajectory-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(
        id="trajectory-conversation",
        workspace=workspace,
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()
    parent = WorkspaceTurn(
        id="parent-turn",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        trajectory_id="parent-trajectory",
        trajectory_kind="main",
        outcome_status="running",
    )
    db_session.add(parent)
    db_session.commit()
    return workspace, conversation, parent


def test_child_trajectory_has_stable_public_id_and_parent_relation(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    service = WorkspaceTrajectoryService(db_session)

    child = service.ensure_child(
        workspace.id,
        parent.id,
        conversation.id,
        sdk_trajectory_id="agy-child-1",
    )
    same_child = service.ensure_child(
        workspace.id,
        parent.id,
        conversation.id,
        sdk_trajectory_id="agy-child-1",
    )

    assert child.id == same_child.id
    assert child.trajectory_id.startswith("child-")
    assert child.trajectory_kind == "child"
    assert child.parent_turn_id == parent.id
    assert child.sdk_trajectory_id == "agy-child-1"
    assert child.trajectory_id != child.sdk_trajectory_id


def test_child_trajectory_rejects_unknown_or_nested_parent(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    service = WorkspaceTrajectoryService(db_session)

    with pytest.raises(ValueError, match="turno pai"):
        service.ensure_child(workspace.id, "missing", conversation.id, sdk_trajectory_id="x")

    child = service.ensure_child(
        workspace.id, parent.id, conversation.id, sdk_trajectory_id="agy-child-2"
    )
    with pytest.raises(ValueError, match="[Ss]ubagentes aninhados"):
        service.ensure_child(
            workspace.id, child.id, conversation.id, sdk_trajectory_id="agy-grandchild"
        )


def test_activity_routes_child_events_and_parent_completion_to_safe_child_turn(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    activity = TurnActivityService(db_session)

    activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "main",
                "trajectory_id": "main-trajectory",
                "trajectory_kind": "main",
                "step_id": "main-1",
            },
        ),
        conversation_id=conversation.id,
    )
    child_row = activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "child",
                "trajectory_id": "child-trajectory",
                "trajectory_kind": "child",
                "parent_trajectory_id": "main-trajectory",
                "step_id": "child-1",
            },
        ),
        conversation_id=conversation.id,
    )
    second_child_row = activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {
                "tool_name": "ler_documento",
                "trajectory_id": "child-trajectory",
                "trajectory_kind": "child",
                "parent_trajectory_id": "main-trajectory",
                "step_id": "child-2",
            },
        ),
        conversation_id=conversation.id,
    )

    assert child_row.turn_id != parent.id
    assert second_child_row.turn_id == child_row.turn_id
    assert child_row.subagent_id.startswith("child-")
    child_payload = serialize_activity(child_row)
    assert child_payload["trajectory_kind"] == "child"
    assert child_payload["parent_turn_id"] == parent.id
    assert child_payload["subagent_id"] == child_row.turn.trajectory_id
    assert "trajectory_id" not in child_payload
    assert "workspace_id" not in child_payload
    assert child_payload["trajectory_attribution"] == "verified"

    activity.finish_turn(
        workspace.id,
        parent.id,
        status="stopped",
        conversation_id=conversation.id,
    )
    db_session.refresh(child_row.turn)
    assert child_row.turn.outcome_status == "stopped"
    assert child_row.turn.completed_at is not None


def test_unrelated_sdk_trajectory_is_not_inferred_as_a_verified_child(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    activity = TurnActivityService(db_session)

    row = activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "unknown trajectory",
                "trajectory_id": "sdk-unknown",
                "step_id": "unknown-1",
            },
        ),
        conversation_id=conversation.id,
    )

    db_session.refresh(parent)
    payload = serialize_activity(row)
    assert row.turn_id == parent.id
    assert parent.sdk_trajectory_id is None
    assert payload["trajectory_kind"] == "main"
    assert payload["trajectory_attribution"] == "unverified"
    assert "trajectory_id" not in payload
    assert "workspace_id" not in payload


def test_explicit_parent_trajectory_signal_is_required_for_child_creation(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    activity = TurnActivityService(db_session)

    activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "main",
                "trajectory_id": "sdk-main",
                "trajectory_kind": "main",
                "step_id": "main-1",
            },
        ),
        conversation_id=conversation.id,
    )
    row = activity.record_event(
        workspace.id,
        parent.id,
        AgentEvent(
            AgentEventType.MESSAGE,
            {
                "text": "child",
                "trajectory_id": "sdk-child",
                "trajectory_kind": "child",
                "parent_trajectory_id": "sdk-main",
                "step_id": "child-1",
            },
        ),
        conversation_id=conversation.id,
    )

    assert row.turn_id != parent.id
    assert serialize_activity(row)["trajectory_attribution"] == "verified"


@pytest.mark.asyncio
async def test_runtime_enables_only_main_start_subagent_and_disables_nested_children():
    configs = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="ok")

            return stream()

    class FakeAgent:
        def __init__(self, config):
            configs.append(config)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    def ler_documento():
        pass

    def registrar_observacao_preco():
        pass

    def consultar_pesquisa_precos():
        pass

    def buscar_pncp():
        pass

    context = AgentInputContext(
        workspace_id="trajectory-runtime",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="analisar profundamente o candidato 1",
        metadata={"system_prompt": "prompt"},
        tools=[ler_documento, registrar_observacao_preco, consultar_pesquisa_precos, buscar_pncp],
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    events = [event async for event in runtime.stream_run(context)]

    assert events[-1].event_type is AgentEventType.PIPELINE_STEP
    config = configs[0]
    assert agy_types.BuiltinTools.START_SUBAGENT in config.capabilities.enabled_tools
    assert config.capabilities.enable_subagents is True
    assert len(config.subagents) == 1
    assert config.skills_paths
    assert config.skills_paths[0].replace("\\", "/").endswith("backend/app/skills")
    child = config.subagents[0]
    assert child.name == "deep-document-analysis"
    assert child.capabilities.enabled_tools == []
    assert {tool.__name__ for tool in child.tools} == {
        "ler_documento",
        "registrar_observacao_preco",
        "consultar_pesquisa_precos",
    }


@pytest.mark.asyncio
async def test_runtime_disables_deep_analysis_capability_when_feature_gate_is_off():
    configs = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="ok")

            return stream()

    class FakeAgent:
        def __init__(self, config):
            configs.append(config)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    context = AgentInputContext(
        workspace_id="trajectory-runtime-disabled",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="continue a conversa",
        metadata={"system_prompt": "prompt", "deep_analysis_enabled": False},
        tools=[],
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    _ = [event async for event in runtime.stream_run(context)]

    config = configs[0]
    assert config.capabilities.enable_subagents is False
    assert agy_types.BuiltinTools.START_SUBAGENT not in config.capabilities.enabled_tools
    assert config.subagents == []


@pytest.mark.asyncio
async def test_runtime_maps_public_trajectory_id_from_low_level_steps():
    configs = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        async def cancel(self):
            return None

    class Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="main-trajectory",
                trajectory_kind="main",
                step_index=1,
                thinking_delta="private thought",
                content_delta="",
                tool_calls=[],
                type=agy_types.StepType.THINKING,
                status=agy_types.StepStatus.ACTIVE,
                structured_output=None,
            )
            yield SimpleNamespace(
                trajectory_id="child-trajectory",
                trajectory_kind="child",
                parent_trajectory_id="main-trajectory",
                step_index=2,
                thinking_delta="child thought",
                content_delta="child result",
                tool_calls=[],
                type=agy_types.StepType.TEXT_RESPONSE,
                status=agy_types.StepStatus.DONE,
                structured_output=None,
            )

    class FakeAgent:
        conversation_id = "c" * 32

        def __init__(self, config):
            configs.append(config)
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    context = AgentInputContext(
        workspace_id="trajectory-runtime",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="analisar profundamente",
        metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    events = [event async for event in runtime.stream_run(context)]

    child_events = [
        event for event in events if event.payload.get("trajectory_id") == "child-trajectory"
    ]
    assert child_events
    assert all(event.payload["trajectory_id"] == "child-trajectory" for event in child_events)
    assert all(event.payload["trajectory_kind"] == "child" for event in child_events)
    assert all(event.payload["parent_trajectory_id"] == "main-trajectory" for event in child_events)
    public_events = [public_agent_event_payload(event) for event in events]
    assert all("private thought" not in event.values() for event in public_events)
    assert "child-trajectory" not in str(public_events)


@pytest.mark.asyncio
async def test_runtime_start_subagent_boundary_materializes_verified_child(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        async def cancel(self):
            return None

    class Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=1,
                tool_calls=[
                    agy_types.ToolCall(
                        name=agy_types.BuiltinTools.START_SUBAGENT.value,
                        id="main:5",
                        args={"TypeName": "deep-document-analysis"},
                    )
                ],
                type=agy_types.StepType.TOOL_CALL,
                status=agy_types.StepStatus.ACTIVE,
            )
            yield SimpleNamespace(
                trajectory_id="sdk-child",
                step_index=0,
                content_delta="child result",
                type=agy_types.StepType.TEXT_RESPONSE,
                status=agy_types.StepStatus.DONE,
            )

    class FakeAgent:
        conversation_id = "c" * 32

        def __init__(self, _config):
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="analisar profundamente",
        metadata={"system_prompt": "prompt"},
    )

    events = [event async for event in runtime.stream_run(context)]
    activity = TurnActivityService(db_session)
    rows = [
        activity.record_event(
            workspace.id,
            parent.id,
            event,
            conversation_id=conversation.id,
        )
        for event in events
    ]

    child_rows = [row for row in rows if row.turn_id != parent.id]
    assert child_rows
    assert all(row.subagent_id for row in child_rows)
    assert all(serialize_activity(row)["trajectory_attribution"] == "verified" for row in child_rows)
    assert child_rows[0].turn.sdk_trajectory_id == "sdk-child"
    assert child_rows[0].turn.parent_turn_id == parent.id


@pytest.mark.asyncio
async def test_runtime_materializes_verified_child_when_agy_omits_child_trajectory_id(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)
    configs = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        async def cancel(self):
            return None

    class Conversation:
        async def receive_steps(self):
            # Packaged AGY can omit the child trajectory entirely while still
            # exposing the accepted start_subagent hook. A later parent step
            # gives us the main SDK trajectory needed to persist the relation.
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=4,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class FakeAgent:
        conversation_id = "c" * 32

        def __init__(self, config):
            configs.append(config)
            self.config = config
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            decision = await self.config.hooks[0](
                agy_types.ToolCall(
                    name=agy_types.BuiltinTools.START_SUBAGENT.value,
                    id="launch-case12",
                    args={"TypeName": "deep-document-analysis"},
                )
            )
            assert decision.allow is True
            return Response()

    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Faça análise profunda e mostre a trajetória filha.",
        metadata={"system_prompt": "prompt"},
    )

    events = [event async for event in runtime.stream_run(context)]
    activity = TurnActivityService(db_session)
    rows = [
        activity.record_event(
            workspace.id,
            parent.id,
            event,
            conversation_id=conversation.id,
        )
        for event in events
    ]

    child_rows = [row for row in rows if row.turn_id != parent.id]
    assert len({row.turn_id for row in child_rows}) == 1
    assert child_rows
    assert all(row.subagent_id for row in child_rows)
    assert all(
        serialize_activity(row)["trajectory_attribution"] == "verified"
        for row in child_rows
    )
    assert child_rows[0].turn.parent_turn_id == parent.id


@pytest.mark.asyncio
async def test_runtime_materializes_each_accepted_child_when_agy_omits_all_child_steps(db_session):
    workspace, conversation, parent = _workspace_and_parent(db_session)

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        async def cancel(self):
            return None

    class Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=9,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class FakeAgent:
        conversation_id = "c" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            for index in (1, 2):
                decision = await self.config.hooks[0](
                    agy_types.ToolCall(
                        name=agy_types.BuiltinTools.START_SUBAGENT.value,
                        id=f"accepted-launch-{index}",
                        args={"TypeName": "deep-document-analysis"},
                    )
                )
                assert decision.allow is True
            return Response()

    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=FakeAgent,
        investigation_execution_policy=InvestigationExecutionPolicy(
            max_child_trajectories_per_turn=2,
        ),
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="Investigue e faça uma verificação independente.",
        metadata={"system_prompt": "prompt"},
    )

    events = [event async for event in runtime.stream_run(context)]
    activity = TurnActivityService(db_session)
    rows = [
        activity.record_event(
            workspace.id,
            parent.id,
            event,
            conversation_id=conversation.id,
        )
        for event in events
    ]

    child_turns = {row.turn_id for row in rows if row.turn_id != parent.id}
    assert len(child_turns) == 2
    child_rows = [row for row in rows if row.turn_id in child_turns]
    assert all(serialize_activity(row)["trajectory_attribution"] == "verified" for row in child_rows)
    assert all(row.turn.parent_turn_id == parent.id for row in child_rows)
