from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable
import uuid

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceChat, WorkspaceTurn, WorkspaceTurnSteering


ACTIVE_TURN_STATUSES = {"running", "awaiting_input", "waiting_for_input"}


class TurnSteeringService:
    """Persist and transition ordered guidance for one durable root turn."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _reserve_successor_turn(
        self,
        steering: WorkspaceTurnSteering,
        *,
        now: datetime | None = None,
    ) -> WorkspaceTurn:
        """Persist the normal root turn that will consume promoted guidance."""
        message = steering.message
        if message.turn_id and message.turn_id != steering.turn_id:
            existing = self.db.query(WorkspaceTurn).filter_by(id=message.turn_id).one_or_none()
            if existing is not None:
                return existing

        successor_id = uuid.uuid4().hex
        successor = WorkspaceTurn(
            id=successor_id,
            workspace_id=steering.workspace_id,
            conversation_id=steering.conversation_id,
            trajectory_id=successor_id,
            trajectory_kind="main",
            started_at=now or datetime.now(timezone.utc),
            outcome_status="queued",
        )
        self.db.add(successor)
        self.db.flush()
        message.turn_id = successor.id
        return successor

    def bind_root_message(
        self,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        *,
        content: str,
        client_message_id: str,
    ) -> WorkspaceChat:
        """Bind one idempotent user message to the durable root turn that consumes it."""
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
        else:
            if message.role != "user" or message.content != content:
                raise ValueError("A identidade da mensagem já existe com conteúdo diferente.")
            message.turn_id = turn_id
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
    ) -> WorkspaceTurnSteering:
        existing = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(conversation_id=conversation_id, idempotency_key=idempotency_key)
            .one_or_none()
        )
        if existing is not None:
            if (
                existing.turn_id != turn_id
                or existing.client_message_id != client_message_id
                or existing.message.content != content
            ):
                raise ValueError("A chave idempotente já foi usada por outra orientação.")
            return existing

        turn = (
            self.db.query(WorkspaceTurn)
            .filter_by(id=turn_id, workspace_id=workspace_id, conversation_id=conversation_id)
            .with_for_update()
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
        active = turn.outcome_status in ACTIVE_TURN_STATUSES
        if message is None:
            message = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                turn_id=turn_id,
                role="user",
                content=content,
                client_message_id=client_message_id,
                delivery_state="pending" if active else "successor",
            )
            self.db.add(message)
            self.db.flush()
        elif message.content != content:
            raise ValueError("A identidade da mensagem já existe com conteúdo diferente.")

        next_sequence = int(
            self.db.query(func.coalesce(func.max(WorkspaceTurnSteering.sequence), 0))
            .filter(WorkspaceTurnSteering.turn_id == turn_id)
            .scalar()
        ) + 1
        now = datetime.now(timezone.utc)
        steering = WorkspaceTurnSteering(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            investigation_id=investigation_id,
            message_id=message.id,
            client_message_id=client_message_id,
            sequence=next_sequence,
            idempotency_key=idempotency_key,
            requested_delivery_policy="auto",
            delivery_mode="queued" if active else "successor",
            status="pending" if active else "promoted",
            promoted_at=None if active else now,
        )
        self.db.add(steering)
        try:
            if not active:
                self.db.flush()
                self._reserve_successor_turn(steering, now=now)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = (
                self.db.query(WorkspaceTurnSteering)
                .filter_by(conversation_id=conversation_id, idempotency_key=idempotency_key)
                .one_or_none()
            )
            if existing is not None:
                return existing
            raise
        self.db.refresh(steering)
        return steering

    def claim_successor_turn(
        self,
        workspace_id: str,
        conversation_id: str,
        *,
        client_message_id: str,
        content: str,
    ) -> WorkspaceTurn | None:
        """Claim a previously promoted normal turn after reload/retry."""
        steering = (
            self.db.query(WorkspaceTurnSteering)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                client_message_id=client_message_id,
                status="promoted",
                delivery_mode="successor",
            )
            .with_for_update()
            .order_by(WorkspaceTurnSteering.sequence.asc())
            .first()
        )
        if steering is None:
            return None
        if steering.message.role != "user" or steering.message.content != content:
            raise ValueError("A mensagem sucessora não corresponde à orientação persistida.")

        active = (
            self.db.query(WorkspaceTurn)
            .filter(
                WorkspaceTurn.workspace_id == workspace_id,
                WorkspaceTurn.conversation_id == conversation_id,
                WorkspaceTurn.id != steering.message.turn_id,
                WorkspaceTurn.outcome_status.in_(tuple(ACTIVE_TURN_STATUSES)),
            )
            .first()
        )
        if active is not None:
            raise ValueError("Esta conversa já possui um turno ativo.")

        predecessors = (
            self.db.query(WorkspaceTurnSteering)
            .filter(
                WorkspaceTurnSteering.workspace_id == workspace_id,
                WorkspaceTurnSteering.conversation_id == conversation_id,
                WorkspaceTurnSteering.turn_id == steering.turn_id,
                WorkspaceTurnSteering.delivery_mode == "successor",
                WorkspaceTurnSteering.status == "promoted",
                WorkspaceTurnSteering.sequence < steering.sequence,
            )
            .order_by(WorkspaceTurnSteering.sequence.asc())
            .all()
        )
        for predecessor in predecessors:
            predecessor_turn = self._reserve_successor_turn(predecessor)
            if (
                predecessor_turn.outcome_status == "queued"
                or predecessor_turn.outcome_status in ACTIVE_TURN_STATUSES
            ):
                raise ValueError("Há uma orientação sucessora anterior ainda pendente.")

        successor = self._reserve_successor_turn(steering)
        if successor.outcome_status == "queued":
            successor.outcome_status = "running"
            successor.started_at = datetime.now(timezone.utc)
            successor.completed_at = None
            self.db.commit()
            self.db.refresh(successor)
            return successor
        if successor.outcome_status == "running":
            return successor
        raise ValueError("A orientação sucessora já foi consumida.")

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

    def mark_applied(self, steering_ids: Iterable[str]) -> list[WorkspaceTurnSteering]:
        ids = [item for item in steering_ids if item]
        if not ids:
            return []
        rows = (
            self.db.query(WorkspaceTurnSteering)
            .filter(WorkspaceTurnSteering.id.in_(ids))
            .order_by(WorkspaceTurnSteering.sequence.asc())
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

    def promote_pending(
        self,
        turn_id: str,
        *,
        steering_ids: Iterable[str] | None = None,
    ) -> list[WorkspaceTurnSteering]:
        query = self.db.query(WorkspaceTurnSteering).filter_by(
            turn_id=turn_id,
            status="pending",
        )
        if steering_ids is not None:
            ids = [item for item in steering_ids if item]
            if not ids:
                return []
            query = query.filter(WorkspaceTurnSteering.id.in_(ids))
        rows = query.order_by(WorkspaceTurnSteering.sequence.asc()).all()
        now = datetime.now(timezone.utc)
        for row in rows:
            row.status = "promoted"
            row.delivery_mode = "successor"
            row.promoted_at = now
            row.message.delivery_state = "successor"
            self._reserve_successor_turn(row, now=now)
        if rows:
            self.db.commit()
        return rows


def serialize_steering(row: WorkspaceTurnSteering) -> dict:
    payload = {
        "id": row.id,
        "turn_id": row.turn_id,
        "client_message_id": row.client_message_id,
        "sequence": row.sequence,
        "status": row.status,
        "delivery_mode": row.delivery_mode,
        "requested_at": row.requested_at.isoformat() if row.requested_at else None,
        "applied_at": row.applied_at.isoformat() if row.applied_at else None,
        "promoted_at": row.promoted_at.isoformat() if row.promoted_at else None,
    }
    if row.delivery_mode == "successor" and row.message.turn_id != row.turn_id:
        payload["successor_turn_id"] = row.message.turn_id
    return payload
