from app.workspace_core import WorkspaceCoreService
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.workspace_models import (
    Workspace,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.db.models import Base
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.services.turn_activity import (
    TurnActivityService,
    public_agent_event_payload,
    project_agent_event,
    serialize_activity,
    serialize_turn,
)
from app.services.workspace_trajectory import WorkspaceTrajectoryService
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
    try:
        yield session
    finally:
        session.close()


@pytest.mark.parametrize("lease_minutes,expected", [(5, 0), (-1, 1)])
def test_reconcile_orphaned_turns_after_process_restart(db_session, lease_minutes, expected):
    workspace = Workspace(
        id="restart-recovery-workspace",
        descricao_necessidade="Teste de recuperação após reinício",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(
        id="restart-recovery-conversation",
        workspace_id=workspace.id,
        title="Pesquisa interrompida",
    )
    started_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    turn = WorkspaceTurn(
        id="restart-recovery-turn",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        trajectory_id="restart-recovery-turn",
        trajectory_kind="main",
        started_at=started_at,
        outcome_status="running",
    )
    lease = WorkspaceConversationLease(
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        lease_token=turn.id,
        acquired_at=started_at,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=lease_minutes),
    )
    db_session.add_all([workspace, conversation, turn, lease])
    db_session.commit()

    reconciled = TurnActivityService(db_session).reconcile_orphaned_turns()

    persisted = db_session.query(WorkspaceTurn).filter_by(id=turn.id).one()
    assert reconciled == expected
    if not expected:
        assert persisted.outcome_status == "running"
        assert db_session.query(WorkspaceConversationLease).count() == 1
        return
    assert persisted.outcome_status == "failed"
    assert persisted.completed_at is not None
    assert (
        db_session.query(WorkspaceConversationLease)
        .filter_by(workspace_id=workspace.id, conversation_id=conversation.id)
        .one_or_none()
        is None
    )


@pytest.mark.parametrize("status", ["running", "awaiting_input", "waiting_for_input"])
def test_new_lease_owner_can_start_after_restart_and_old_lease_expiry(db_session, status):
    workspace = Workspace(id="restart-ws", descricao_necessidade="objeto", criterios_json="{}")
    conversation = WorkspaceConversation(id="restart-chat", workspace=workspace)
    other_conversation = WorkspaceConversation(id="other-chat", workspace=workspace)
    db_session.add_all([workspace, conversation, other_conversation])
    db_session.commit()
    core = WorkspaceCoreService()
    service = TurnActivityService(db_session)
    assert core.acquire_conversation_lease(db_session, workspace.id, "old-owner", conversation.id)
    old_turn = service.start_turn(workspace.id, conversation_id=conversation.id, turn_id="old-owner")
    db_session.get(WorkspaceTurn, old_turn).outcome_status = status
    db_session.commit()

    # A quick restart must preserve the still-valid lease, including a live HITL wait.
    assert service.reconcile_orphaned_turns() == 0
    assert not core.acquire_conversation_lease(db_session, workspace.id, "new-owner", conversation.id)
    with pytest.raises(ValueError, match="turno ativo"):
        service.start_turn(workspace.id, conversation_id=conversation.id, turn_id="unowned-token")
    other_turn = service.start_turn(workspace.id, conversation_id=other_conversation.id)
    lease = db_session.query(WorkspaceConversationLease).filter_by(conversation_id=conversation.id).one()
    lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()

    assert core.acquire_conversation_lease(db_session, workspace.id, "new-owner", conversation.id)
    new_turn = service.start_turn(workspace.id, conversation_id=conversation.id, turn_id="new-owner")

    turns = {turn.id: turn for turn in service.list_turns(workspace.id)}
    assert turns[old_turn].outcome_status == "failed"
    assert turns[old_turn].completed_at is not None
    assert turns[new_turn].outcome_status == "running"
    assert turns[other_turn].outcome_status == "running"
    assert db_session.query(WorkspaceConversationLease).filter_by(lease_token="new-owner").count() == 1


def test_release_readiness_is_scoped_to_the_finalized_root_turn(db_session):
    workspace = Workspace(id="readiness-ws", descricao_necessidade="objeto", criterios_json="{}")
    conversation = WorkspaceConversation(id="readiness-chat", workspace=workspace)
    db_session.add_all([workspace, conversation])
    db_session.commit()

    core = WorkspaceCoreService()
    activity = TurnActivityService(db_session)
    assert core.acquire_conversation_lease(
        db_session, workspace.id, "root-owner", conversation.id
    )
    root_id = activity.start_turn(
        workspace.id, conversation_id=conversation.id, turn_id="root-owner"
    )
    activity.finish_turn(workspace.id, root_id, status="completed")

    assert core.release_conversation_lease(
        db_session,
        workspace.id,
        root_id,
        conversation.id,
        confirm_readiness=True,
    )
    root = db_session.query(WorkspaceTurn).filter_by(id=root_id).one()
    assert root.execution_ready_at is not None

    now = datetime.now(timezone.utc)
    child = WorkspaceTurn(
        id="child-turn",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        trajectory_id="sdk-child-turn",
        trajectory_kind="child",
        parent_turn_id=root_id,
        started_at=now,
        completed_at=now,
        outcome_status="completed",
    )
    child_lease = WorkspaceConversationLease(
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        lease_token=child.id,
        acquired_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    db_session.add_all([child, child_lease])
    db_session.commit()

    assert not core.release_conversation_lease(
        db_session,
        workspace.id,
        child.id,
        conversation.id,
        confirm_readiness=True,
    )
    assert db_session.query(WorkspaceTurn).filter_by(id=child.id).one().execution_ready_at is None
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        lease_token=child.id,
    ).one_or_none() is not None
    assert not core.acquire_conversation_lease(
        db_session,
        workspace.id,
        "successor-owner",
        conversation.id,
    )


@pytest.mark.parametrize("lease_live", [True, False])
def test_restart_reconciliation_preserves_children_of_a_live_root_owner(db_session, lease_live):
    workspace = Workspace(id="child-ws", descricao_necessidade="objeto", criterios_json="{}")
    conversation = WorkspaceConversation(id="child-chat", workspace=workspace)
    db_session.add_all([workspace, conversation])
    db_session.commit()
    core = WorkspaceCoreService()
    service = TurnActivityService(db_session)
    assert core.acquire_conversation_lease(db_session, workspace.id, "root-owner", conversation.id)
    root_id = service.start_turn(workspace.id, conversation_id=conversation.id, turn_id="root-owner")
    child = WorkspaceTrajectoryService(db_session).ensure_child(
        workspace.id, root_id, conversation.id, sdk_trajectory_id="sdk-child",
    )
    if not lease_live:
        lease = db_session.query(WorkspaceConversationLease).one()
        lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db_session.commit()

    reconciled = service.reconcile_orphaned_turns()
    turns = {turn.id: turn for turn in service.list_turns(workspace.id)}
    assert reconciled == (0 if lease_live else 2)
    assert turns[root_id].outcome_status == ("running" if lease_live else "failed")
    assert turns[child.id].outcome_status == ("running" if lease_live else "failed")
    assert turns[root_id].execution_ready_at is None
    assert turns[child.id].execution_ready_at is None
    if lease_live:
        service.finish_turn(workspace.id, root_id, status="completed")
        assert {turn.outcome_status for turn in service.list_turns(workspace.id)} == {"completed"}


def test_activity_projection_never_persists_hidden_reasoning_or_provider_payload():
    thought = project_agent_event(
        AgentEvent(
            AgentEventType.THOUGHT,
            {"text": "secret chain of thought", "provider_payload": {"api_key": "secret"}},
        )
    )
    tool_call = project_agent_event(
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {
                "tool_name": "buscar_pncp",
                "call_id": "provider-signature",
                "arguments": {"query": "private query", "api_key": "secret"},
            },
        )
    )

    assert thought == {
        "event_type": "reasoning",
        "step_id": "reasoning",
        "status": "progress",
        "summary": "O agente atualizou o raciocínio.",
        "metadata": {},
    }
    assert tool_call["event_type"] == "tool"
    assert tool_call["status"] == "started"
    assert tool_call["metadata"] == {"tool_name": "buscar_pncp"}
    assert "secret" not in json.dumps(thought)
    assert "private query" not in json.dumps(tool_call)
    assert "provider-signature" not in json.dumps(tool_call)


@pytest.mark.parametrize(
    ("event_type", "payload", "expected_status"),
    [
        (
            AgentEventType.TOOL_CALL,
            {"tool_name": "buscar_pncp", "step_id": "agy:sdk-main:2"},
            "started",
        ),
        (
            AgentEventType.TOOL_RESULT,
            {"tool_name": "buscar_pncp", "step_id": "agy:sdk-main:2", "status": "completed"},
            "completed",
        ),
    ],
)
def test_live_tool_projection_keeps_sdk_step_ids_internal(event_type, payload, expected_status):
    safe = public_agent_event_payload(AgentEvent(event_type, payload))

    assert safe == {"status": expected_status, "tool_name": "buscar_pncp"}
    assert "agy:sdk-main:2" not in json.dumps(safe)


def test_repeated_same_tool_calls_keep_distinct_safe_activity_rows(db_session):
    workspace = Workspace(
        id="repeated-tool-workspace",
        descricao_necessidade="sedans",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn("repeated-tool-workspace", conversation_id=WorkspaceCoreService().list_conversations(db_session, "repeated-tool-workspace")[0].id)

    for call_id in ("provider-call-one", "provider-call-two"):
        service.record_event(
            "repeated-tool-workspace",
            turn_id,
            AgentEvent(
                AgentEventType.TOOL_CALL,
                {
                    "tool_name": "obter_detalhes_candidato",
                    "call_id": call_id,
                },
            ),
        )
        service.record_event(
            "repeated-tool-workspace",
            turn_id,
            AgentEvent(
                AgentEventType.TOOL_RESULT,
                {
                    "tool_name": "obter_detalhes_candidato",
                    "call_id": call_id,
                    "status": "completed",
                },
            ),
        )

    rows = service.list_activity("repeated-tool-workspace", turn_id=turn_id)
    tool_rows = [row for row in rows if row.event_type == "tool"]

    assert len(tool_rows) == 2
    assert [row.sequence for row in tool_rows] == [0, 1]
    assert len({row.step_id for row in tool_rows}) == 2
    assert [row.status for row in tool_rows] == ["completed", "completed"]
    assert all(
        json.loads(row.metadata_json) == {"tool_name": "obter_detalhes_candidato"}
        for row in tool_rows
    )
    serialized = json.dumps(
        [serialize_activity(row) for row in tool_rows],
        ensure_ascii=False,
        default=str,
    )
    assert "provider-call-one" not in serialized
    assert "provider-call-two" not in serialized
    serialized_rows = [serialize_activity(row) for row in tool_rows]
    assert len({row["id"] for row in serialized_rows}) == 2
    assert all("step_id" not in row for row in serialized_rows)


def test_live_checkpoint_projection_keeps_only_safe_application_handle():
    safe = public_agent_event_payload(
        AgentEvent(
            AgentEventType.CHECKPOINT,
            {
                "checkpoint_id": "input-abc123",
                "pergunta": "Qual escopo?",
                "opcoes": [{"id": "full", "label": "Completo", "secret": "x"}],
                "interaction": {"provider_payload": "must not leak"},
            },
        )
    )
    assert safe == {
        "checkpoint_id": "input-abc123",
        "pergunta": "Qual escopo?",
        "opcoes": [{"id": "full", "label": "Completo"}],
    }
    assert "provider_payload" not in json.dumps(safe)
    assert public_agent_event_payload(
        AgentEvent(AgentEventType.CHECKPOINT, {"checkpoint_id": "unsafe/id"})
    ) == {
        "pergunta": "O agente aguarda uma decisão.",
        "opcoes": [],
    }


def test_checkpoint_activity_keeps_safe_resume_handle_and_options(db_session):
    workspace = Workspace(
        id="checkpoint-activity-workspace",
        descricao_necessidade="notebooks",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("checkpoint-activity-workspace", conversation_id=WorkspaceCoreService().list_conversations(db_session, "checkpoint-activity-workspace")[0].id)

    row = service.record_event(
        "checkpoint-activity-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.CHECKPOINT,
            {
                "checkpoint_id": "input-safe-1",
                "pergunta": "Qual escopo?",
                "opcoes": [{"id": "full", "label": "Completo", "secret": "omit"}],
                "interaction": {"provider_payload": "omit"},
            },
        ),
    )

    assert json.loads(row.metadata_json) == {
        "checkpoint_id": "input-safe-1",
        "options": [{"id": "full", "label": "Completo"}],
    }
    serialized = serialize_activity(row)
    assert serialized["metadata"] == json.loads(row.metadata_json)
    assert "provider_payload" not in json.dumps(serialized, default=str)


def test_distinct_checkpoints_in_one_turn_keep_distinct_ordered_activity_rows(db_session):
    workspace = Workspace(
        id="multi-checkpoint-workspace",
        descricao_necessidade="notebooks",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("multi-checkpoint-workspace", conversation_id=WorkspaceCoreService().list_conversations(db_session, "multi-checkpoint-workspace")[0].id)

    for checkpoint_id, question in (
        ("input-priority", "Qual prioridade?"),
        ("input-format", "Qual formato?"),
    ):
        service.record_event(
            "multi-checkpoint-workspace",
            turn_id,
            AgentEvent(
                AgentEventType.CHECKPOINT,
                {
                    "checkpoint_id": checkpoint_id,
                    "pergunta": question,
                    "opcoes": [{"id": "1", "label": "Primeira"}],
                },
            ),
        )

    rows = [
        row
        for row in service.list_activity("multi-checkpoint-workspace", turn_id=turn_id)
        if row.event_type == "checkpoint"
    ]
    assert len(rows) == 2
    assert [row.sequence for row in rows] == [0, 1]
    assert len({row.step_id for row in rows}) == 2
    assert all(row.step_id.startswith("checkpoint:") for row in rows)
    assert [json.loads(row.metadata_json)["checkpoint_id"] for row in rows] == [
        "input-priority",
        "input-format",
    ]

    # Replaying the same application checkpoint remains idempotent.
    service.record_event(
        "multi-checkpoint-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.CHECKPOINT,
            {
                "checkpoint_id": "input-format",
                "pergunta": "Qual formato?",
                "opcoes": [{"id": "1", "label": "Primeira"}],
            },
        ),
    )
    replayed = [
        row
        for row in service.list_activity("multi-checkpoint-workspace", turn_id=turn_id)
        if row.event_type == "checkpoint"
    ]
    assert len(replayed) == 2
    assert [row.sequence for row in replayed] == [0, 1]


def test_activity_service_assigns_ordered_turn_events_and_safe_metadata(db_session):
    workspace = Workspace(
        id="activity-workspace",
        descricao_necessidade="notebooks",
        criterios_json="{}",
        sdk_conversation_id="c" * 32,
    )
    db_session.add(workspace)
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn("activity-workspace", conversation_id=WorkspaceCoreService().list_conversations(db_session, "activity-workspace")[0].id)
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "listar_candidatos", "arguments": {"secret": "x"}},
            timestamp=datetime(2030, 1, 1, tzinfo=timezone.utc),
        ),
    )
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_RESULT,
            {"tool_name": "listar_candidatos", "status": "completed"},
            timestamp=datetime(2020, 1, 1, tzinfo=timezone.utc),
        ),
    )
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(AgentEventType.MESSAGE, {"text": "Encontrei opções."}),
    )
    service.finish_turn("activity-workspace", turn_id, status="completed")

    rows = service.list_activity("activity-workspace", turn_id=turn_id)
    assert [row.sequence for row in rows] == [0, 1]
    assert rows[0].event_type == "tool"
    assert rows[0].metadata_json == '{"tool_name": "listar_candidatos"}'
    assert rows[0].status == "completed"
    assert rows[1].event_type == "message"
    assert rows[1].status == "updated"
    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "completed"
    assert turn.started_at is not None
    assert turn.completed_at is not None
    assert all("secret" not in (row.summary or "") for row in rows)
    assert all("arguments" not in (row.metadata_json or "") for row in rows)
    assert all(row.turn_id == turn_id for row in rows)


def test_activity_rows_are_scoped_by_workspace_and_turn(db_session):
    for workspace_id in ("activity-a", "activity-b"):
        db_session.add(
            Workspace(
                id=workspace_id,
                descricao_necessidade="objeto",
                criterios_json="{}",
                sdk_conversation_id="d" * 32,
            )
        )
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_a = service.start_turn("activity-a", conversation_id=WorkspaceCoreService().list_conversations(db_session, "activity-a")[0].id)
    turn_b = service.start_turn("activity-b", conversation_id=WorkspaceCoreService().list_conversations(db_session, "activity-b")[0].id)
    service.record_event("activity-a", turn_a, AgentEvent(AgentEventType.MESSAGE, {"text": "A"}))
    service.record_event("activity-b", turn_b, AgentEvent(AgentEventType.MESSAGE, {"text": "B"}))

    assert [row.summary for row in service.list_activity("activity-a")] == ["Resposta atualizada."]
    assert [row.summary for row in service.list_activity("activity-a", turn_id=turn_b)] == []
    assert db_session.query(WorkspaceTurnActivity).count() == 2


def test_activity_turns_are_owned_by_conversation_and_cascade_on_delete(db_session):
    workspace = Workspace(
        id="conversation-activity-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(
        id="conversation-activity",
        workspace=workspace,
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn(
        workspace.id,
        conversation_id=conversation.id,
    )
    service.record_event(
        workspace.id,
        turn_id,
        AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "search", "status": "started"}),
    )

    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.conversation_id == conversation.id
    assert turn.activities[0].conversation_id == conversation.id

    db_session.delete(conversation)
    db_session.commit()
    assert db_session.query(WorkspaceTurn).filter_by(id=turn_id).one_or_none() is None
    assert db_session.query(WorkspaceTurnActivity).filter_by(turn_id=turn_id).one_or_none() is None


def test_active_turn_conflicts_only_with_the_same_conversation(db_session):
    workspace = Workspace(
        id="conversation-concurrency-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    conversation_a = WorkspaceConversation(
        id="conversation-concurrency-a",
        workspace=workspace,
        title="Conversa A",
    )
    conversation_b = WorkspaceConversation(
        id="conversation-concurrency-b",
        workspace=workspace,
        title="Conversa B",
    )
    db_session.add_all([workspace, conversation_a, conversation_b])
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_a = service.start_turn(workspace.id, conversation_id=conversation_a.id)

    with pytest.raises(ValueError, match="conversa já possui um turno ativo"):
        service.start_turn(workspace.id, conversation_id=conversation_a.id)

    turn_b = service.start_turn(workspace.id, conversation_id=conversation_b.id)
    assert turn_a != turn_b
    assert db_session.query(WorkspaceTurn).filter_by(
        workspace_id=workspace.id,
        outcome_status="running",
    ).count() == 2


def test_mark_awaiting_input_keeps_turn_open_until_answered(db_session):
    workspace = Workspace(
        id="awaiting-input-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(id="awaiting-input-conversation", workspace=workspace)
    db_session.add_all([workspace, conversation])
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn(workspace.id, conversation_id=conversation.id)
    service.mark_awaiting_input(workspace.id, turn_id, conversation_id=conversation.id)

    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "awaiting_input"
    assert turn.completed_at is None

    service.finish_turn(workspace.id, turn_id, status="completed")
    assert db_session.query(WorkspaceTurn).filter_by(id=turn_id).one().outcome_status == "completed"


def test_activity_serialization_is_defensive_against_unsafe_legacy_rows(db_session):
    workspace = Workspace(
        id="legacy-activity-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.add(
        WorkspaceTurn(
            id="legacy-turn",
            workspace_id=workspace.id,
            started_at=datetime.now(timezone.utc),
            outcome_status="provider-payload",
        )
    )
    db_session.flush()
    row = WorkspaceTurnActivity(
        workspace_id=workspace.id,
        turn_id="legacy-turn",
        sequence=0,
        step_id="provider-signature",
        event_type="reasoning",
        status="progress",
        summary="secret chain of thought",
        metadata_json=json.dumps({"arguments": {"api_key": "secret"}}),
    )
    db_session.add(row)
    db_session.commit()

    payload = serialize_activity(row)
    assert payload["summary"] == "O agente atualizou o raciocínio."
    assert payload["metadata"] == {}
    assert payload["event_type"] == "reasoning"
    legacy_turn = db_session.query(WorkspaceTurn).filter_by(id="legacy-turn").one()
    assert serialize_turn(legacy_turn)["outcome_status"] == "failed"
    assert "secret" not in json.dumps(payload, default=str)
