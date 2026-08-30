"""Application-owned parent/child trajectory lifecycle.

The AGY SDK can expose a trajectory identifier on a low-level step, but that
identifier is only an input to this module.  The UI and database use the
generated ``trajectory_id`` below, so no private SDK object or inferred parent
relationship crosses the platform boundary.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.workspace_models import WorkspaceConversation, WorkspaceTurn


_SAFE_TRAJECTORY_ID = re.compile(r"^[a-zA-Z0-9_.:-]{1,120}$")
_SAFE_TRAJECTORY_LABEL = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 .:_-]{0,119}$")
_OUTCOMES = {
    "running",
    "completed",
    "failed",
    "stopped",
    "cancelled",
    "awaiting_input",
}


def normalize_sdk_trajectory_id(value: Any) -> Optional[str]:
    """Return an SDK trajectory id only when it is a bounded public string."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if _SAFE_TRAJECTORY_ID.fullmatch(value) else None


def normalize_trajectory_label(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if _SAFE_TRAJECTORY_LABEL.fullmatch(value) else None


def event_sdk_trajectory_id(event: Any) -> Optional[str]:
    """Read the SDK's public trajectory field without parsing protocol data."""
    payload = getattr(event, "payload", None)
    if not isinstance(payload, dict):
        payload = {}
    return normalize_sdk_trajectory_id(payload.get("trajectory_id"))


class WorkspaceTrajectoryService:
    """Own child trajectory identity and its relation to a parent turn."""

    def __init__(self, db: Session):
        self.db = db

    def _parent(
        self,
        workspace_id: str,
        parent_turn_id: str,
        conversation_id: Optional[str],
    ) -> WorkspaceTurn:
        parent = self.db.query(WorkspaceTurn).filter_by(
            id=parent_turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if parent is None:
            raise ValueError("O turno pai da trajetória não foi encontrado.")
        if parent.parent_turn_id is not None:
            raise ValueError("Subagentes aninhados não são suportados.")
        if conversation_id and parent.conversation_id != conversation_id:
            raise ValueError("A trajetória não pertence à conversa do turno pai.")
        return parent

    def ensure_child(
        self,
        workspace_id: str,
        parent_turn_id: str,
        conversation_id: Optional[str],
        *,
        sdk_trajectory_id: Optional[str],
        label: Optional[str] = None,
    ) -> WorkspaceTurn:
        """Return one child row for an SDK trajectory, creating it once.

        Invalid/unsupported SDK identifiers are deliberately rejected by the
        caller rather than converted into a guessed child name or relation.
        """
        sdk_id = normalize_sdk_trajectory_id(sdk_trajectory_id)
        if sdk_id is None:
            raise ValueError("Identificador público de trajetória inválido.")

        parent = self._parent(workspace_id, parent_turn_id, conversation_id)
        existing = self.db.query(WorkspaceTurn).filter_by(
            parent_turn_id=parent.id,
            sdk_trajectory_id=sdk_id,
        ).one_or_none()
        if existing is not None:
            return existing

        now = datetime.now(timezone.utc)
        public_id = f"child-{uuid.uuid4().hex}"
        child = WorkspaceTurn(
            id=uuid.uuid4().hex,
            workspace_id=workspace_id,
            conversation_id=parent.conversation_id,
            parent_turn_id=parent.id,
            trajectory_id=public_id,
            trajectory_kind="child",
            sdk_trajectory_id=sdk_id,
            trajectory_label=normalize_trajectory_label(label),
            started_at=now,
            outcome_status="running",
        )
        self.db.add(child)
        try:
            self.db.commit()
        except IntegrityError:
            # Two concurrent child updates may race between the lookup and
            # insert. The unique parent/SDK pair makes the loser reuse the
            # winner instead of exposing duplicate public trajectories.
            self.db.rollback()
            existing = self.db.query(WorkspaceTurn).filter_by(
                parent_turn_id=parent.id,
                sdk_trajectory_id=sdk_id,
            ).one_or_none()
            if existing is None:
                raise
            return existing
        self.db.refresh(child)
        return child

    def turn_for_event(
        self,
        workspace_id: str,
        parent_turn_id: str,
        event: Any,
        *,
        conversation_id: Optional[str] = None,
    ) -> WorkspaceTurn:
        """Resolve an event to its parent or a verified child trajectory.

        The first public trajectory id observed belongs to the parent.  A
        later distinct id is a child candidate and is materialized through the
        explicit parent turn, never through an inferred protocol relationship.
        """
        parent = self._parent(workspace_id, parent_turn_id, conversation_id)
        sdk_id = event_sdk_trajectory_id(event)
        if sdk_id is None:
            return parent
        if parent.sdk_trajectory_id is None:
            parent.sdk_trajectory_id = sdk_id
            self.db.commit()
            return parent
        if parent.sdk_trajectory_id == sdk_id:
            return parent
        return self.ensure_child(
            workspace_id,
            parent_turn_id,
            conversation_id,
            sdk_trajectory_id=sdk_id,
        )

    def finish_children(
        self,
        workspace_id: str,
        parent_turn_id: str,
        *,
        status: str,
    ) -> list[WorkspaceTurn]:
        """Settle all child rows still running when their parent stream ends."""
        safe_status = status if status in _OUTCOMES else "completed"
        children = self.db.query(WorkspaceTurn).filter_by(
            workspace_id=workspace_id,
            parent_turn_id=parent_turn_id,
        ).all()
        now = datetime.now(timezone.utc)
        for child in children:
            if child.outcome_status == "running":
                child.outcome_status = safe_status
                child.completed_at = now
        self.db.commit()
        return children


__all__ = [
    "WorkspaceTrajectoryService",
    "event_sdk_trajectory_id",
    "normalize_sdk_trajectory_id",
    "normalize_trajectory_label",
]
