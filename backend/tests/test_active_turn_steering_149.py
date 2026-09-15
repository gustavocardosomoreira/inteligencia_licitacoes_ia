import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.antigravity import types as agy_types
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Importing the Investigation package first matches the application bootstrap
# order and avoids the repository's pre-existing isolated-import cycle between
# candidate_dossier, price_research and investigation.
import app.investigation  # noqa: F401
from app.services.maestro_agent import WorkspaceAgentRuntime
from app.db.models import Base
from app.db.workspace_models import (
    Workspace,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceTurn,
    WorkspaceTurnSteering,
)
from app.domain.agent_contract import AgentEventType, AgentInputContext
from app.services.turn_activity import serialize_turn
from app.services.turn_control import TurnControl
from app.services.turn_steering import TurnSteeringService
from app.workspace_core.service import WorkspaceCoreService


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _seed_running_turn(db, *, turn_id="turn-steering"):
    workspace = Workspace(
        id="workspace-steering",
        descricao_necessidade="objeto",
        criterios_json="{}",
        status="ready",
    )
    conversation = WorkspaceConversation(
        id="conversation-steering",
        workspace_id=workspace.id,
    )
    turn = WorkspaceTurn(
        id=turn_id,
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        outcome_status="running",
    )
    db.add_all([workspace, conversation, turn])
    db.commit()
    return workspace, conversation, turn


def test_steering_persists_user_message_in_order_and_is_idempotent(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)

    first = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Priorize prazo de entrega.",
        client_message_id="user-steer-1",
        idempotency_key="user-steer-1",
    )
    duplicate = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Priorize prazo de entrega.",
        client_message_id="user-steer-1",
        idempotency_key="user-steer-1",
    )
    second = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Depois compare garantias.",
        client_message_id="user-steer-2",
        idempotency_key="user-steer-2",
    )

    assert duplicate.id == first.id
    assert [first.sequence, second.sequence] == [1, 2]
    assert db_session.query(WorkspaceTurnSteering).count() == 2
    chats = db_session.query(WorkspaceChat).order_by(WorkspaceChat.id).all()
    assert [chat.client_message_id for chat in chats] == ["user-steer-1", "user-steer-2"]
    assert [chat.content for chat in chats] == [
        "Priorize prazo de entrega.",
        "Depois compare garantias.",
    ]
    assert [row.status for row in service.list_for_turn(turn.id)] == ["pending", "pending"]


def test_late_steering_is_promoted_instead_of_rejected(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    turn.outcome_status = "completed"
    db_session.commit()

    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Inclua também o custo de manutenção.",
        client_message_id="late-message",
        idempotency_key="late-message",
    )

    assert steering.status == "promoted"
    assert steering.delivery_mode == "successor"
    assert steering.promoted_at is not None
    assert db_session.query(WorkspaceChat).filter_by(client_message_id="late-message").one().delivery_state == "successor"


def test_late_steering_reserves_durable_successor_turn_and_claims_it_after_reload(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    turn.outcome_status = "completed"
    db_session.commit()

    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Inclua também o custo de manutenção.",
        client_message_id="late-durable-successor",
        idempotency_key="late-durable-successor",
    )

    db_session.expire_all()
    message = (
        db_session.query(WorkspaceChat)
        .filter_by(client_message_id="late-durable-successor")
        .one()
    )
    assert message.turn_id != turn.id
    successor = db_session.query(WorkspaceTurn).filter_by(id=message.turn_id).one()
    assert successor.workspace_id == workspace.id
    assert successor.conversation_id == conversation.id
    assert successor.outcome_status == "queued"
    assert successor.trajectory_kind == "main"
    assert serialize_turn(successor)["outcome_status"] == "queued"

    reloaded_session = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)()
    try:
        claimed = TurnSteeringService(reloaded_session).claim_successor_turn(
            workspace.id,
            conversation.id,
            client_message_id="late-durable-successor",
            content="Inclua também o custo de manutenção.",
        )
        assert claimed is not None
        assert claimed.id == successor.id
        assert claimed.outcome_status == "running"
    finally:
        reloaded_session.close()


def test_promoted_successor_turns_are_claimed_in_user_message_order(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    turn.outcome_status = "completed"
    db_session.commit()

    service = TurnSteeringService(db_session)
    first = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Primeiro considere manutenção.",
        client_message_id="late-successor-first",
        idempotency_key="late-successor-first",
    )
    second = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Depois compare a garantia.",
        client_message_id="late-successor-second",
        idempotency_key="late-successor-second",
    )

    with pytest.raises(ValueError, match="anterior"):
        service.claim_successor_turn(
            workspace.id,
            conversation.id,
            client_message_id=second.client_message_id,
            content=second.message.content,
        )

    first_turn = service.claim_successor_turn(
        workspace.id,
        conversation.id,
        client_message_id=first.client_message_id,
        content=first.message.content,
    )
    assert first_turn is not None
    first_turn.outcome_status = "completed"
    first_turn.completed_at = first_turn.started_at
    db_session.commit()

    second_turn = service.claim_successor_turn(
        workspace.id,
        conversation.id,
        client_message_id=second.client_message_id,
        content=second.message.content,
    )
    assert second_turn is not None
    assert second_turn.outcome_status == "running"


def test_claimed_running_successor_is_idempotently_recoverable_after_connection_failure(
    db_session,
):
    workspace, conversation, turn = _seed_running_turn(db_session)
    turn.outcome_status = "completed"
    db_session.commit()

    service = TurnSteeringService(db_session)
    steering = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Recupere este sucessor após a desconexão.",
        client_message_id="late-connection-recovery-149",
        idempotency_key="late-connection-recovery-149",
    )
    claimed = service.claim_successor_turn(
        workspace.id,
        conversation.id,
        client_message_id=steering.client_message_id,
        content=steering.message.content,
    )
    assert claimed is not None
    assert claimed.outcome_status == "running"

    # The stream may fail after this durable transition. A retry must reclaim
    # the same root turn instead of creating a competing turn or losing the
    # idempotent user message.
    retry = service.claim_successor_turn(
        workspace.id,
        conversation.id,
        client_message_id=steering.client_message_id,
        content=steering.message.content,
    )
    assert retry is not None
    assert retry.id == claimed.id
    assert retry.outcome_status == "running"
    assert db_session.query(WorkspaceTurn).filter_by(
        conversation_id=conversation.id,
        trajectory_kind="main",
    ).count() == 2
    assert db_session.query(WorkspaceChat).filter_by(
        client_message_id=steering.client_message_id,
    ).count() == 1


def test_stale_history_save_preserves_server_owned_steering_and_delivery_state(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    steering = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Preserve esta orientação.",
        client_message_id="steer-preserved",
        idempotency_key="steer-preserved",
    )
    service.mark_applied([steering.id])

    saved = WorkspaceCoreService().save_workspace_chat_history(
        db_session,
        workspace.id,
        [
            {
                "role": "user",
                "content": "Preserve esta orientação.",
                "turn_id": turn.id,
                "client_message_id": "steer-preserved",
                "delivery_state": "pending",
            },
            {
                "role": "assistant",
                "content": "Resposta final.",
                "turn_id": turn.id,
            },
        ],
        conversation_id=conversation.id,
    )

    assert [row.content for row in saved] == ["Preserve esta orientação.", "Resposta final."]
    durable = next(row for row in saved if row.client_message_id == "steer-preserved")
    assert durable.delivery_state == "applied"
    assert db_session.query(WorkspaceTurnSteering).filter_by(id=steering.id).one().status == "applied"


def test_root_message_is_bound_before_steering_so_reload_keeps_conversation_order(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    service.bind_root_message(
        workspace.id,
        conversation.id,
        turn.id,
        content="Pesquise os preços.",
        client_message_id="root-message",
    )
    service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Priorize prazo de entrega.",
        client_message_id="steer-after-root",
        idempotency_key="steer-after-root",
    )

    saved = WorkspaceCoreService().save_workspace_chat_history(
        db_session,
        workspace.id,
        [
            {
                "role": "user",
                "content": "Pesquise os preços.",
                "turn_id": turn.id,
                "client_message_id": "root-message",
            },
            {
                "role": "assistant",
                "content": "Resposta final.",
                "turn_id": turn.id,
            },
        ],
        conversation_id=conversation.id,
    )

    assert [row.client_message_id for row in saved] == [
        "root-message",
        "steer-after-root",
        None,
    ]
    assert [row.content for row in saved] == [
        "Pesquise os preços.",
        "Priorize prazo de entrega.",
        "Resposta final.",
    ]


def test_promoted_message_rebinds_to_successor_root_without_duplication(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    turn.outcome_status = "completed"
    db_session.commit()
    service = TurnSteeringService(db_session)
    late = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Inclua manutenção.",
        client_message_id="late-successor",
        idempotency_key="late-successor",
    )
    successor = WorkspaceTurn(
        id="turn-successor",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        outcome_status="running",
    )
    db_session.add(successor)
    db_session.commit()

    message = service.bind_root_message(
        workspace.id,
        conversation.id,
        successor.id,
        content="Inclua manutenção.",
        client_message_id="late-successor",
    )

    assert late.status == "promoted"
    assert message.turn_id == successor.id
    assert message.delivery_state == "successor"
    assert db_session.query(WorkspaceChat).filter_by(client_message_id="late-successor").count() == 1


@pytest.mark.asyncio
async def test_terminal_boundary_closes_steering_without_losing_a_racing_message():
    control = TurnControl("workspace", "turn")

    assert await control.drain_steering(close_if_empty=True) == []
    assert control.steering_closed is True
    assert await control.queue_steering("late", 1, "Cheguei tarde") is False


@pytest.mark.asyncio
async def test_runtime_applies_steering_after_tool_boundary_without_new_root_turn(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session, turn_id="turn-runtime-steering")
    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Considere apenas propostas com entrega em 30 dias.",
        client_message_id="steer-tool-boundary",
        idempotency_key="steer-tool-boundary",
    )
    control = TurnControl(workspace.id, turn.id)

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Response:
        def __init__(self):
            self.cancelled = False

        async def cancel(self):
            self.cancelled = True

    class Conversation:
        def __init__(self, agent):
            self.agent = agent

        def receive_steps(self):
            async def steps():
                if self.agent.chat_prompts == ["pesquisar"]:
                    # Simulate user guidance arriving while the provider is in
                    # the non-interruptible step that completes at this tool
                    # boundary. The runtime must consume it only after the
                    # completed tool step, not by opening another root turn.
                    await control.queue_steering(
                        steering.id,
                        steering.sequence,
                        "Considere apenas propostas com entrega em 30 dias.",
                    )
                    yield SimpleNamespace(
                        type="TOOL_CALL",
                        status="DONE",
                        source="MODEL",
                        target="TARGET_TOOL",
                        tool_calls=[],
                        trajectory_id="main-trajectory",
                        trajectory_kind="main",
                        step_index=1,
                    )
                    return
                yield SimpleNamespace(
                    type="TEXT_RESPONSE",
                    status="DONE",
                    source="MODEL",
                    target="TARGET_USER",
                    content="Resposta final com a orientação aplicada.",
                    content_delta="",
                    trajectory_id="main-trajectory",
                    trajectory_kind="main",
                    step_index=2,
                )
            return steps()

        _connection = None

    class Agent:
        instances = []

        def __init__(self, _config):
            self.conversation_id = "c" * 32
            self.chat_prompts = []
            self.conversation = Conversation(self)
            Agent.instances.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            self.chat_prompts.append(prompt)
            return Response()

    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=Agent,
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="pesquisar",
        metadata={
            "system_prompt": "prompt",
            "turn_id": turn.id,
            "conversation_id": conversation.id,
            "steering_session_factory": factory,
        },
    )

    events = [event async for event in runtime.stream_run(context, turn_control=control)]

    assert len(Agent.instances) == 1
    assert Agent.instances[0].chat_prompts[0] == "pesquisar"
    assert "Considere apenas propostas com entrega em 30 dias." in Agent.instances[0].chat_prompts[1]
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "Resposta final com a orientação aplicada."
        for event in events
    )
    db_session.expire_all()
    applied = db_session.query(WorkspaceTurnSteering).filter_by(id=steering.id).one()
    assert applied.status == "applied"
    assert applied.applied_at is not None


@pytest.mark.asyncio
async def test_runtime_applies_pending_steering_before_new_tool_decision(db_session):
    workspace, conversation, turn = _seed_running_turn(
        db_session, turn_id="turn-pre-decision-steering"
    )
    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Não consulte fornecedores sem entrega em até 15 dias.",
        client_message_id="steer-before-tool",
        idempotency_key="steer-before-tool",
    )
    control = TurnControl(workspace.id, turn.id)
    decisions = []
    executions = []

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
                type="TEXT_RESPONSE",
                status="DONE",
                source="MODEL",
                target="TARGET_USER",
                content="Resposta ajustada antes de executar nova ferramenta.",
                content_delta="",
                trajectory_id="main-trajectory",
                trajectory_kind="main",
                step_index=2,
            )

        _connection = None

    class Agent:
        instances = []

        def __init__(self, config):
            self.config = config
            self.conversation_id = "p" * 32
            self.chat_prompts = []
            self.conversation = Conversation()
            Agent.instances.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            self.chat_prompts.append(prompt)
            await control.queue_steering(
                steering.id,
                steering.sequence,
                "Não consulte fornecedores sem entrega em até 15 dias.",
            )
            decision = await self.config.hooks[0](
                agy_types.ToolCall(
                    name="ferramenta_simples",
                    id="stale-tool-call",
                    args={},
                )
            )
            decisions.append(decision)
            if decision.allow:
                executions.append("stale-tool-call")
            return Response()

    def ferramenta_simples():
        return {"ok": True}

    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=Agent,
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="pesquisar",
        tools=[ferramenta_simples],
        metadata={
            "system_prompt": "prompt",
            "turn_id": turn.id,
            "conversation_id": conversation.id,
            "steering_session_factory": factory,
        },
    )

    events = [event async for event in runtime.stream_run(context, turn_control=control)]

    assert len(Agent.instances) == 1
    assert Agent.instances[0].chat_prompts == ["pesquisar"]
    assert executions == []
    assert len(decisions) == 1
    assert decisions[0].allow is False
    assert "Não consulte fornecedores sem entrega em até 15 dias." in decisions[0].message
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "Resposta ajustada antes de executar nova ferramenta."
        for event in events
    )
    db_session.expire_all()
    applied = db_session.query(WorkspaceTurnSteering).filter_by(id=steering.id).one()
    assert applied.status == "applied"
    assert applied.applied_at is not None


@pytest.mark.asyncio
async def test_runtime_applies_pending_steering_before_new_ask_question_decision(db_session):
    from google.antigravity import hooks as agy_hooks

    workspace, conversation, turn = _seed_running_turn(
        db_session, turn_id="turn-pre-ask-steering"
    )
    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Não peça confirmação; use o critério já informado.",
        client_message_id="steer-before-ask",
        idempotency_key="steer-before-ask",
    )
    control = TurnControl(workspace.id, turn.id)
    interaction_results = []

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
        def __init__(self, agent):
            self.agent = agent

        def receive_steps(self):
            async def steps():
                if len(self.agent.chat_prompts) == 1:
                    yield SimpleNamespace(
                        type="TEXT_RESPONSE",
                        status="DONE",
                        source="MODEL",
                        target="TARGET_USER",
                        content="Resposta obsoleta que ainda faria a pergunta.",
                        content_delta="",
                        trajectory_id="main-trajectory",
                        trajectory_kind="main",
                        step_index=1,
                    )
                    return
                yield SimpleNamespace(
                    type="TEXT_RESPONSE",
                    status="DONE",
                    source="MODEL",
                    target="TARGET_USER",
                    content="Resposta reconsiderada com a orientação.",
                    content_delta="",
                    trajectory_id="main-trajectory",
                    trajectory_kind="main",
                    step_index=2,
                )

            return steps()

        _connection = None

    class Agent:
        instances = []

        def __init__(self, config):
            self.config = config
            self.conversation_id = "q" * 32
            self.chat_prompts = []
            self.conversation = Conversation(self)
            Agent.instances.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            self.chat_prompts.append(prompt)
            if len(self.chat_prompts) == 1:
                await control.queue_steering(
                    steering.id,
                    steering.sequence,
                    "Não peça confirmação; use o critério já informado.",
                )
                interaction_hook = next(
                    hook
                    for hook in self.config.hooks
                    if isinstance(hook, agy_hooks.OnInteractionHook)
                )
                interaction_results.append(
                    await interaction_hook.run(
                        None,
                        agy_types.AskQuestionInteractionSpec(
                            questions=[
                                agy_types.AskQuestionEntry(
                                    question="Posso seguir com este critério?",
                                    options=[
                                        agy_types.AskQuestionOption(id="1", text="Sim")
                                    ],
                                )
                            ]
                        ),
                    )
                )
            return Response()

    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=Agent,
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="pesquisar",
        metadata={
            "system_prompt": "prompt",
            "turn_id": turn.id,
            "conversation_id": conversation.id,
            "steering_session_factory": factory,
        },
    )

    events = await asyncio.wait_for(
        _collect_events(runtime.stream_run(context, turn_control=control)),
        timeout=1,
    )

    assert len(Agent.instances) == 1
    assert interaction_results and interaction_results[0].cancelled is True
    assert len(Agent.instances[0].chat_prompts) == 2
    assert "Não peça confirmação; use o critério já informado." in (
        Agent.instances[0].chat_prompts[1]
    )
    assert not any(event.event_type is AgentEventType.CHECKPOINT for event in events)
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "Resposta reconsiderada com a orientação."
        for event in events
    )
    db_session.expire_all()
    applied = db_session.query(WorkspaceTurnSteering).filter_by(id=steering.id).one()
    assert applied.status == "applied"
    assert applied.applied_at is not None


@pytest.mark.asyncio
async def test_runtime_applies_steering_after_child_completion_boundary(db_session):
    workspace, conversation, turn = _seed_running_turn(
        db_session, turn_id="turn-child-boundary-steering"
    )
    steering = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Use o resultado do filho, mas descarte propostas sem garantia.",
        client_message_id="steer-child-boundary",
        idempotency_key="steer-child-boundary",
    )
    control = TurnControl(workspace.id, turn.id)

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
        def __init__(self, agent):
            self.agent = agent

        def receive_steps(self):
            async def steps():
                if self.agent.chat_prompts == ["pesquisar"]:
                    yield SimpleNamespace(
                        type="THOUGHT",
                        status="ACTIVE",
                        source="MODEL",
                        target="MODEL",
                        content="Aguardando filho.",
                        content_delta="",
                        trajectory_id="main-trajectory",
                        trajectory_kind="main",
                        step_index=1,
                    )
                    await control.queue_steering(
                        steering.id,
                        steering.sequence,
                        "Use o resultado do filho, mas descarte propostas sem garantia.",
                    )
                    yield SimpleNamespace(
                        type="FINISH",
                        status="DONE",
                        source="MODEL",
                        target="MODEL",
                        content="",
                        content_delta="",
                        trajectory_id="child-trajectory",
                        trajectory_kind="child",
                        step_index=2,
                    )
                    return
                yield SimpleNamespace(
                    type="TEXT_RESPONSE",
                    status="DONE",
                    source="MODEL",
                    target="TARGET_USER",
                    content="Resposta final após incorporar o filho e a orientação.",
                    content_delta="",
                    trajectory_id="main-trajectory",
                    trajectory_kind="main",
                    step_index=3,
                )
            return steps()

        _connection = None

    class Agent:
        instances = []

        def __init__(self, _config):
            self.conversation_id = "h" * 32
            self.chat_prompts = []
            self.conversation = Conversation(self)
            Agent.instances.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            self.chat_prompts.append(prompt)
            return Response()

    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=Agent,
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="pesquisar",
        metadata={
            "system_prompt": "prompt",
            "turn_id": turn.id,
            "conversation_id": conversation.id,
            "steering_session_factory": factory,
        },
    )

    events = [event async for event in runtime.stream_run(context, turn_control=control)]

    assert len(Agent.instances) == 1
    assert len(Agent.instances[0].chat_prompts) == 2
    assert "Use o resultado do filho, mas descarte propostas sem garantia." in (
        Agent.instances[0].chat_prompts[1]
    )
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text")
        == "Resposta final após incorporar o filho e a orientação."
        for event in events
    )
    db_session.expire_all()
    assert db_session.query(WorkspaceTurnSteering).filter_by(id=steering.id).one().status == "applied"


@pytest.mark.asyncio
async def test_runtime_applies_ordinary_steering_after_hitl_before_next_tool(db_session):
    from google.antigravity import hooks as agy_hooks

    workspace, conversation, turn = _seed_running_turn(
        db_session, turn_id="turn-hitl-boundary-steering"
    )
    control = TurnControl(workspace.id, turn.id)
    decisions = []
    executions = []
    steering_holder = {}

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
                type="TEXT_RESPONSE",
                status="DONE",
                source="MODEL",
                target="TARGET_USER",
                content="Resposta pós-HITL com steering aplicado.",
                content_delta="",
                trajectory_id="main-trajectory",
                trajectory_kind="main",
                step_index=2,
            )

        _connection = None

    class Agent:
        def __init__(self, config):
            self.config = config
            self.conversation_id = "i" * 32
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            interaction_hook = next(
                hook
                for hook in self.config.hooks
                if isinstance(hook, agy_hooks.OnInteractionHook)
            )
            interaction = agy_types.AskQuestionInteractionSpec(
                questions=[
                    agy_types.AskQuestionEntry(
                        question="Qual estratégia?",
                        options=[agy_types.AskQuestionOption(id="1", text="Conservadora")],
                    )
                ]
            )
            answer = await interaction_hook.run(None, interaction)
            assert answer.cancelled is not True
            steering = steering_holder["row"]
            await control.queue_steering(
                steering.id,
                steering.sequence,
                "Após essa escolha, limite a análise aos itens com garantia.",
            )
            decision = await self.config.hooks[0](
                agy_types.ToolCall(
                    name="ferramenta_simples",
                    id="post-hitl-stale-tool",
                    args={},
                )
            )
            decisions.append(decision)
            if decision.allow:
                executions.append("post-hitl-stale-tool")
            return Response()

    def ferramenta_simples():
        return {"ok": True}

    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=Agent,
    )
    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="pesquisar",
        tools=[ferramenta_simples],
        metadata={
            "system_prompt": "prompt",
            "turn_id": turn.id,
            "conversation_id": conversation.id,
            "steering_session_factory": factory,
        },
    )
    task = asyncio.create_task(
        _collect_events(runtime.stream_run(context, turn_control=control))
    )
    pending = await asyncio.wait_for(control.input_ready(), timeout=5)
    assert pending["question"] == "Qual estratégia?"
    assert await control.answer(pending["checkpoint_id"], selected_option_ids=["1"]) is True
    steering_holder["row"] = TurnSteeringService(db_session).enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Após essa escolha, limite a análise aos itens com garantia.",
        client_message_id="steer-after-hitl",
        idempotency_key="steer-after-hitl",
    )

    events = await task

    assert executions == []
    assert decisions and decisions[0].allow is False
    assert "limite a análise aos itens com garantia" in decisions[0].message
    assert any(
        event.event_type is AgentEventType.CHECKPOINT
        and event.payload.get("question") == "Qual estratégia?"
        for event in events
    )
    assert any(
        event.event_type is AgentEventType.MESSAGE
        and event.payload.get("text") == "Resposta pós-HITL com steering aplicado."
        for event in events
    )
    db_session.expire_all()
    assert (
        db_session.query(WorkspaceTurnSteering)
        .filter_by(id=steering_holder["row"].id)
        .one()
        .status
        == "applied"
    )


async def _collect_events(stream):
    return [event async for event in stream]
