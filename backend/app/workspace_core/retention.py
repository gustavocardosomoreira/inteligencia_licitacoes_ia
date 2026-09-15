"""Conversation-deletion retention seam owned by Workspace Core."""

from __future__ import annotations

from dataclasses import dataclass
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


@dataclass(frozen=True)
class AdmittedCapabilityState:
    """Provider-neutral durable evidence admitted by a Workspace capability."""

    admitted_evidence_refs: tuple[str, ...] = ()
    important_source_refs: tuple[str, ...] = ()


class AdmittedCapabilityStatePort(Protocol):
    """Read capability-owned admitted state without exposing its persistence."""

    def read(
        self,
        db: Session,
        *,
        workspace_id: str,
        primary_capability: str,
        candidate_ids: tuple[int, ...],
    ) -> AdmittedCapabilityState: ...
