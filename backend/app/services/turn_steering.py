from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceChat, WorkspaceTurn, WorkspaceTurnSteering


_QUEUE_STATUSES = ("pending", "paused")


def _canonical_envelope(envelope: dict[str, Any] | None) -> str | None:
    if envelope is None:
        return None
    return json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class TurnSteeringService:
    """Persist the historical ledger and durable NORMAL queue admissions.

    This service deliberately never schedules or drains work. The browser's
    assistant-ui Message Queue owns dispatch after T09; these rows only retain
    accepted envelopes, order and pause/consumption state across reloads.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _assert_idempotent_replay_matches(
        existing: WorkspaceTurnSteering,
        *,
        workspace_id: str,
        content: str,
        client_message_id: str,
        investigation_id: str | None,
        envelope_json: str | None,
    ) -> None:
        if (
            existing.workspace_id != workspace_id
            or existing.client_message_id != client_message_id
            or existing.message.content != content
            or existing.investigation_id != investigation_id
            or existing.envelope_json != envelope_json
        ):
            raise ValueError("A chave idempotente já foi usada por outra mensagem.")

    def bind_root_message(
        self,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        *,
        content: str,
        client_message_id: str,
    ) -> WorkspaceChat:
        """Bind one idempotent user message to the root turn that consumes it."""
        turn = (
            self.db.query(WorkspaceTurn)
            .filter_by(id=turn_id, workspace_id=workspace_id, conversation_id=conversation_id)
            .one_or_none()
        )
        if turn is None:
            raise ValueError("Turn não encontrado")

        message = (
            self.db.query(WorkspaceChat)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                client_message_id=client_message_id,
            )
            .one_or_none()
        )
        if message is None:
            message = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                turn_id=turn_id,
                role="user",
                content=content,
                client_message_id=client_message_id,
            )
            self.db.add(message)
            self.db.flush()
        else:
            if message.role != "user" or message.content != content:
                raise ValueError("A identidade da mensagem já existe com conteúdo diferente.")
            message.turn_id = turn_id

        queued_rows = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(
                conversation_id=conversation_id,
                client_message_id=client_message_id,
                status="pending",
            )
            .order_by(WorkspaceTurnSteering.sequence.asc())
            .all()
        )
        now = datetime.now(timezone.utc)
        for row in queued_rows:
            row.status = "applied"
            row.delivery_mode = "queued"
            row.applied_at = now
        if queued_rows:
            message.delivery_state = "applied"
        self.db.commit()
        self.db.refresh(message)
        return message

    def enqueue(
        self,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        *,
        content: str,
        client_message_id: str,
        idempotency_key: str,
        investigation_id: str | None = None,
        envelope: dict[str, Any] | None = None,
    ) -> WorkspaceTurnSteering:
        envelope_json = _canonical_envelope(envelope)
        existing = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(conversation_id=conversation_id, idempotency_key=idempotency_key)
            .one_or_none()
        )
        if existing is not None:
            self._assert_idempotent_replay_matches(
                existing,
                workspace_id=workspace_id,
                content=content,
                client_message_id=client_message_id,
                investigation_id=investigation_id,
                envelope_json=envelope_json,
            )
            return existing

        turn = (
            self.db.query(WorkspaceTurn)
            .filter_by(id=turn_id, workspace_id=workspace_id, conversation_id=conversation_id)
            .with_for_update()
            .one_or_none()
        )
        if turn is None:
            raise ValueError("Turn não encontrado")

        # A genuinely new NORMAL is the only operation that reactivates a
        # queue paused by CANCEL. Idempotent retries return above and cannot
        # accidentally release it.
        self._reactivate_paused(conversation_id)

        message = (
            self.db.query(WorkspaceChat)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                client_message_id=client_message_id,
            )
            .one_or_none()
        )
        if message is None:
            message = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                turn_id=turn_id,
                role="user",
                content=content,
                client_message_id=client_message_id,
                delivery_state="pending",
            )
            self.db.add(message)
            self.db.flush()
        elif message.role != "user" or message.content != content:
            raise ValueError("A identidade da mensagem já existe com conteúdo diferente.")

        next_sequence = int(
            self.db.query(func.coalesce(func.max(WorkspaceTurnSteering.sequence), 0))
            .filter(WorkspaceTurnSteering.turn_id == turn_id)
            .scalar()
        ) + 1
        admission = WorkspaceTurnSteering(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            investigation_id=investigation_id,
            message_id=message.id,
            client_message_id=client_message_id,
            sequence=next_sequence,
            idempotency_key=idempotency_key,
            requested_delivery_policy="normal_fifo",
            delivery_mode="queued",
            status="pending",
            envelope_json=envelope_json,
        )
        self.db.add(admission)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = (
                self.db.query(WorkspaceTurnSteering)
                .filter_by(conversation_id=conversation_id, idempotency_key=idempotency_key)
                .one_or_none()
            )
            if existing is not None:
                self._assert_idempotent_replay_matches(
                    existing,
                    workspace_id=workspace_id,
                    content=content,
                    client_message_id=client_message_id,
                    investigation_id=investigation_id,
                    envelope_json=envelope_json,
                )
                return existing
            raise
        self.db.refresh(admission)
        return admission

    def _reactivate_paused(self, conversation_id: str) -> list[WorkspaceTurnSteering]:
        rows = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(conversation_id=conversation_id, status="paused")
            .order_by(WorkspaceTurnSteering.requested_at.asc(), WorkspaceTurnSteering.sequence.asc())
            .all()
        )
        for row in rows:
            row.status = "pending"
            row.delivery_mode = "queued"
            row.message.delivery_state = "pending"
        return rows

    def pause_pending(self, conversation_id: str) -> list[WorkspaceTurnSteering]:
        rows = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(conversation_id=conversation_id, status="pending")
            .order_by(WorkspaceTurnSteering.requested_at.asc(), WorkspaceTurnSteering.sequence.asc())
            .all()
        )
        for row in rows:
            row.status = "paused"
            row.delivery_mode = "queued"
            row.message.delivery_state = "paused"
        if rows:
            self.db.commit()
        return rows

    def list_pending_for_conversation(self, conversation_id: str) -> list[WorkspaceTurnSteering]:
        return (
            self.db.query(WorkspaceTurnSteering)
            .filter(
                WorkspaceTurnSteering.conversation_id == conversation_id,
                WorkspaceTurnSteering.status.in_(_QUEUE_STATUSES),
            )
            .order_by(WorkspaceTurnSteering.requested_at.asc(), WorkspaceTurnSteering.sequence.asc())
            .all()
        )

    def list_for_turn(
        self,
        turn_id: str,
        *,
        statuses: Iterable[str] | None = None,
    ) -> list[WorkspaceTurnSteering]:
        query = self.db.query(WorkspaceTurnSteering).filter_by(turn_id=turn_id)
        if statuses is not None:
            query = query.filter(WorkspaceTurnSteering.status.in_(tuple(statuses)))
        return query.order_by(WorkspaceTurnSteering.sequence.asc()).all()

    def mark_applied(self, admission_ids: Iterable[str]) -> list[WorkspaceTurnSteering]:
        ids = [item for item in admission_ids if item]
        if not ids:
            return []
        rows = (
            self.db.query(WorkspaceTurnSteering)
            .filter(WorkspaceTurnSteering.id.in_(ids))
            .order_by(WorkspaceTurnSteering.requested_at.asc(), WorkspaceTurnSteering.sequence.asc())
            .all()
        )
        now = datetime.now(timezone.utc)
        for row in rows:
            if row.status == "applied":
                continue
            row.status = "applied"
            row.delivery_mode = row.delivery_mode or "queued"
            row.applied_at = now
            row.message.delivery_state = "applied"
        self.db.commit()
        return rows


def serialize_queue_admission(row: WorkspaceTurnSteering) -> dict[str, Any]:
    envelope = None
    if row.envelope_json:
        try:
            decoded = json.loads(row.envelope_json)
            envelope = decoded if isinstance(decoded, dict) else None
        except (TypeError, ValueError):
            envelope = None
    return {
        "id": row.id,
        "turn_id": row.turn_id,
        "client_message_id": row.client_message_id,
        "sequence": row.sequence,
        "status": row.status,
        "delivery_mode": row.delivery_mode,
        "envelope": envelope,
        "requested_at": row.requested_at.isoformat() if row.requested_at else None,
        "applied_at": row.applied_at.isoformat() if row.applied_at else None,
        "promoted_at": row.promoted_at.isoformat() if row.promoted_at else None,
    }


# Historical readers may still use the legacy name. It is read-only
# compatibility; there is no same-root scheduler behind it after T09.
serialize_steering = serialize_queue_admission
