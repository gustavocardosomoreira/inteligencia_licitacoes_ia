import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from app.db.workspace_models import WorkspaceConversation, WorkspaceTurn, WorkspaceTurnSteering
from app.services.turn_activity import TurnActivityService
from app.services.turn_control import turn_execution_registry
from app.services.turn_steering import TurnSteeringService
from tests.test_workspace_endpoints import client, db_session, mock_ingestion  # noqa: F401


def _workspace_and_conversation(client, db_session):
    workspace_id = client.post("/api/workspace", json={
        "descricao_necessidade": "Aquisição de Camisetas",
        "criterios": {"objeto": "camisetas"},
        "max_pncp_results": 10,
    }).json()["id"]
    client.get(f"/api/workspace/{workspace_id}/conversations")
    conversation = db_session.query(WorkspaceConversation).filter_by(workspace_id=workspace_id).one()
    return workspace_id, conversation


def _start_root(db_session, workspace_id, conversation_id, *, turn_id="turn-a"):
    return TurnActivityService(db_session).start_turn(
        workspace_id,
        conversation_id=conversation_id,
        turn_id=turn_id,
    )


def test_queue_admission_is_durable_without_backend_scheduler_or_second_root(client, db_session):
    workspace_id, conversation = _workspace_and_conversation(client, db_session)
    turn_id = _start_root(db_session, workspace_id, conversation.id)
    db_session.commit()

    response = client.post(
        f"/api/workspace/{workspace_id}/conversations/{conversation.id}/queue",
        json={
            "message": "Compare as referências.",
            "client_message_id": "normal-b-http",
            "idempotency_key": "normal-b-http",
            "candidate_ids": [3, 7],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "pending"
    assert payload["delivery_mode"] == "queued"
    assert payload["turn_id"] == turn_id
    assert payload["envelope"] == {
        "message": "Compare as referências.",
        "candidate_ids": [3, 7],
    }
    assert db_session.query(WorkspaceTurn).filter_by(conversation_id=conversation.id).count() == 1
    assert turn_execution_registry.get(turn_id) is None


def test_cancel_pauses_durable_queue_and_terminal_state_does_not_consume_b(client, db_session):
    workspace_id, conversation = _workspace_and_conversation(client, db_session)
    turn_id = _start_root(db_session, workspace_id, conversation.id)
    db_session.commit()
    service = TurnSteeringService(db_session)
    service.enqueue(
        workspace_id,
        conversation.id,
        turn_id,
        content="B pendente",
        client_message_id="normal-b-cancel",
        idempotency_key="normal-b-cancel",
        envelope={"message": "B pendente", "candidate_ids": []},
    )
    control = turn_execution_registry.register(workspace_id, turn_id)
    try:
        response = client.post(f"/api/workspace/{workspace_id}/turns/{turn_id}/cancel")
        assert response.status_code == 202
        db_session.expire_all()
        row = db_session.query(WorkspaceTurnSteering).filter_by(client_message_id="normal-b-cancel").one()
        assert row.status == "paused"

        TurnActivityService(db_session).finish_turn(
            workspace_id,
            turn_id,
            status="stopped",
            conversation_id=conversation.id,
        )
        db_session.expire_all()
        row = db_session.query(WorkspaceTurnSteering).filter_by(client_message_id="normal-b-cancel").one()
        assert row.status == "paused"
        assert row.applied_at is None
        assert control.cancel_requested is True
    finally:
        turn_execution_registry.unregister(turn_id)


def test_next_normal_c_reactivates_fifo_b_before_c_in_durable_projection(client, db_session):
    workspace_id, conversation = _workspace_and_conversation(client, db_session)
    turn_id = _start_root(db_session, workspace_id, conversation.id)
    service = TurnSteeringService(db_session)
    service.enqueue(
        workspace_id,
        conversation.id,
        turn_id,
        content="B",
        client_message_id="normal-b-fifo",
        idempotency_key="normal-b-fifo",
        envelope={"message": "B", "candidate_ids": [2]},
    )
    service.pause_pending(conversation.id)

    response = client.post(
        f"/api/workspace/{workspace_id}/conversations/{conversation.id}/queue",
        json={
            "message": "C",
            "client_message_id": "normal-c-fifo",
            "idempotency_key": "normal-c-fifo",
            "candidate_ids": [5],
        },
    )

    assert response.status_code == 200
    recovery = client.get(
        f"/api/workspace/{workspace_id}/conversations/{conversation.id}/queue"
    )
    assert recovery.status_code == 200
    assert [(item["client_message_id"], item["status"]) for item in recovery.json()["items"]] == [
        ("normal-b-fifo", "pending"),
        ("normal-c-fifo", "pending"),
    ]
    assert [item["envelope"]["candidate_ids"] for item in recovery.json()["items"]] == [[2], [5]]


def test_reload_endpoint_preserves_paused_state_envelope_and_blocking_turn(client, db_session):
    workspace_id, conversation = _workspace_and_conversation(client, db_session)
    turn_id = _start_root(db_session, workspace_id, conversation.id)
    service = TurnSteeringService(db_session)
    service.enqueue(
        workspace_id,
        conversation.id,
        turn_id,
        content="B com refs",
        client_message_id="normal-b-reload",
        idempotency_key="normal-b-reload",
        envelope={"message": "B com refs", "candidate_ids": [8, 13]},
    )
    service.pause_pending(conversation.id)

    response = client.get(f"/api/workspace/{workspace_id}/conversations/{conversation.id}/queue")

    assert response.status_code == 200
    payload = response.json()
    assert payload["paused"] is True
    assert payload["blocking_turn"]["id"] == turn_id
    assert payload["blocking_turn"]["ready_for_next_run"] is False
    assert payload["items"][0]["envelope"] == {"message": "B com refs", "candidate_ids": [8, 13]}


def test_hitl_input_does_not_reactivate_paused_normal_queue(client, db_session):
    workspace_id, conversation = _workspace_and_conversation(client, db_session)
    turn = WorkspaceTurn(
        id="turn-hitl-t09",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="awaiting_input",
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(turn)
    db_session.commit()
    service = TurnSteeringService(db_session)
    service.enqueue(
        workspace_id,
        conversation.id,
        turn.id,
        content="B pausada",
        client_message_id="normal-b-hitl",
        idempotency_key="normal-b-hitl",
        envelope={"message": "B pausada", "candidate_ids": []},
    )
    service.pause_pending(conversation.id)
    control = turn_execution_registry.register(workspace_id, turn.id)
    control.answer = AsyncMock(return_value=True)
    try:
        response = client.post(
            f"/api/workspace/{workspace_id}/turns/{turn.id}/input",
            json={"checkpoint_id": "input-live", "answer": "continuar"},
        )
        assert response.status_code == 200
        control.answer.assert_awaited_once()
        db_session.expire_all()
        row = db_session.query(WorkspaceTurnSteering).filter_by(client_message_id="normal-b-hitl").one()
        assert row.status == "paused"
    finally:
        turn_execution_registry.unregister(turn.id)
