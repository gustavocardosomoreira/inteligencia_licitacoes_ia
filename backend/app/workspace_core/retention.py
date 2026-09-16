"""Conversation-deletion retention seam owned by Workspace Core."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from .execution import ExecutionContext


class ConversationRetentionPort(Protocol):
    """Make durable cross-conversation state safe before a conversation is deleted."""

    def preserve_before_delete(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ) -> None: ...
