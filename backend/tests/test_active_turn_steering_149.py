import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.investigation  # noqa: F401
from app.db.models import Base
from app.db.workspace_models import (
    Workspace,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceTurn,
    WorkspaceTurnSteering,
)
from app.services.turn_steering import TurnSteeringService, serialize_queue_admission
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


def _seed_running_turn(db, *, turn_id="turn-a"):
    workspace = Workspace(
        id="workspace-queue",
        descricao_necessidade="objeto",
        criterios_json="{}",
        status="ready",
    )
    conversation = WorkspaceConversation(
        id="conversation-queue",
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


def test_normal_queue_admissions_are_durable_fifo_with_full_envelope_and_idempotency(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)

    envelope_b = {"message": "Compare @candidate-7 e @candidate-9.", "candidate_ids": [7, 9]}
    b = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content=envelope_b["message"],
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope=envelope_b,
    )
    duplicate_b = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content=envelope_b["message"],
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope=envelope_b,
    )
    c = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Depois avalie a garantia.",
        client_message_id="normal-c",
        idempotency_key="normal-c",
        envelope={"message": "Depois avalie a garantia.", "candidate_ids": []},
    )

    assert duplicate_b.id == b.id
    assert [row.client_message_id for row in service.list_pending_for_conversation(conversation.id)] == [
        "normal-b",
        "normal-c",
    ]
    assert [b.sequence, c.sequence] == [1, 2]
    assert [row.status for row in service.list_pending_for_conversation(conversation.id)] == [
        "pending",
        "pending",
    ]
    serialized = serialize_queue_admission(b)
    assert serialized["envelope"] == envelope_b
    assert serialized["delivery_mode"] == "queued"
    assert serialized["status"] == "pending"
    assert db_session.query(WorkspaceTurnSteering).count() == 2


def test_cancel_pauses_pending_normal_queue_durably_without_consuming_it(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    b = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="B pendente",
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope={"message": "B pendente", "candidate_ids": [3]},
    )

    paused = service.pause_pending(conversation.id)

    assert [row.id for row in paused] == [b.id]
    db_session.expire_all()
    pending = service.list_pending_for_conversation(conversation.id)
    assert [(row.client_message_id, row.status) for row in pending] == [("normal-b", "paused")]
    chat = db_session.query(WorkspaceChat).filter_by(client_message_id="normal-b").one()
    assert chat.delivery_state == "paused"


def test_next_new_normal_reactivates_paused_fifo_before_appending_c(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="B pendente",
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope={"message": "B pendente", "candidate_ids": []},
    )
    service.pause_pending(conversation.id)

    c = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="C reativa",
        client_message_id="normal-c",
        idempotency_key="normal-c",
        envelope={"message": "C reativa", "candidate_ids": []},
    )

    rows = service.list_pending_for_conversation(conversation.id)
    assert [(row.client_message_id, row.status) for row in rows] == [
        ("normal-b", "pending"),
        ("normal-c", "pending"),
    ]
    assert c.sequence == 2


def test_idempotent_replay_does_not_reactivate_a_paused_queue(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    b = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="B pendente",
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope={"message": "B pendente", "candidate_ids": []},
    )
    service.pause_pending(conversation.id)

    replay = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="B pendente",
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope={"message": "B pendente", "candidate_ids": []},
    )

    assert replay.id == b.id
    assert service.list_pending_for_conversation(conversation.id)[0].status == "paused"


def test_idempotent_replay_survives_blocking_turn_change(db_session):
    workspace, conversation, turn_a = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    envelope = {"message": "B pendente", "candidate_ids": [7]}
    b = service.enqueue(
        workspace.id,
        conversation.id,
        turn_a.id,
        content=envelope["message"],
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope=envelope,
    )
    turn_b = WorkspaceTurn(
        id="turn-b",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        outcome_status="running",
    )
    db_session.add(turn_b)
    db_session.commit()

    replay = service.enqueue(
        workspace.id,
        conversation.id,
        turn_b.id,
        content=envelope["message"],
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope=envelope,
    )

    assert replay.id == b.id
    assert replay.turn_id == turn_a.id
    assert db_session.query(WorkspaceTurnSteering).count() == 1


def test_root_binding_consumes_only_matching_pending_envelope_without_duplication(db_session):
    workspace, conversation, turn_a = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    queued = service.enqueue(
        workspace.id,
        conversation.id,
        turn_a.id,
        content="B será o próximo root",
        client_message_id="normal-b",
        idempotency_key="normal-b",
        envelope={"message": "B será o próximo root", "candidate_ids": [11]},
    )
    turn_b = WorkspaceTurn(
        id="turn-b",
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        outcome_status="running",
    )
    db_session.add(turn_b)
    db_session.commit()

    message = service.bind_root_message(
        workspace.id,
        conversation.id,
        turn_b.id,
        content="B será o próximo root",
        client_message_id="normal-b",
    )

    db_session.expire_all()
    row = db_session.query(WorkspaceTurnSteering).filter_by(id=queued.id).one()
    assert row.status == "applied"
    assert row.delivery_mode == "queued"
    assert row.applied_at is not None
    assert row.promoted_at is None
    assert message.turn_id == turn_b.id
    assert message.delivery_state == "applied"
    assert db_session.query(WorkspaceChat).filter_by(client_message_id="normal-b").count() == 1
    assert service.list_pending_for_conversation(conversation.id) == []


def test_stale_history_save_cannot_downgrade_server_owned_queue_state(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    service = TurnSteeringService(db_session)
    queued = service.enqueue(
        workspace.id,
        conversation.id,
        turn.id,
        content="Preserve esta fila.",
        client_message_id="normal-preserved",
        idempotency_key="normal-preserved",
        envelope={"message": "Preserve esta fila.", "candidate_ids": []},
    )
    service.mark_applied([queued.id])

    saved = WorkspaceCoreService().save_workspace_chat_history(
        db_session,
        workspace.id,
        [{
            "role": "user",
            "content": "Preserve esta fila.",
            "turn_id": turn.id,
            "client_message_id": "normal-preserved",
            "delivery_state": "pending",
        }],
        conversation_id=conversation.id,
    )

    assert saved[0].delivery_state == "applied"
    assert db_session.query(WorkspaceTurnSteering).filter_by(id=queued.id).one().status == "applied"


def test_historical_legacy_steering_row_remains_readable(db_session):
    workspace, conversation, turn = _seed_running_turn(db_session)
    message = WorkspaceChat(
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        turn_id=turn.id,
        role="user",
        content="Histórico legado",
        client_message_id="legacy-steering",
        delivery_state="successor",
    )
    db_session.add(message)
    db_session.flush()
    row = WorkspaceTurnSteering(
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        turn_id=turn.id,
        message_id=message.id,
        client_message_id="legacy-steering",
        sequence=1,
        idempotency_key="legacy-steering",
        requested_delivery_policy="auto",
        delivery_mode="successor",
        status="promoted",
    )
    db_session.add(row)
    db_session.commit()

    payload = serialize_queue_admission(row)
    assert payload["status"] == "promoted"
    assert payload["delivery_mode"] == "successor"
    assert payload["envelope"] is None
