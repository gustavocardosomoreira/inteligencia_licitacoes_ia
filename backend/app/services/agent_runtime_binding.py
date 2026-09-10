"""Short-session application adapter for AGY conversation persistence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.workspace_core import AgentTurnCases, ExecutionContext


@dataclass(frozen=True)
class AgentRuntimeBindingState:
    sdk_conversation_id: Optional[str]
    sdk_storage_path: Optional[str]
    conversation_record_id: Optional[str]


class ScopedAgentRuntimeBinding:
    """Keep runtime persistence behind scoped cases and short ORM sessions."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        cases: AgentTurnCases,
        context: ExecutionContext,
        workspace_id: str,
        conversation_record_id: Optional[str] = None,
    ) -> None:
        self._session_factory = session_factory
        self._cases = cases
        self._context = context
        self._workspace_id = workspace_id
        self._conversation_record_id = conversation_record_id

    def load(self) -> Optional[AgentRuntimeBindingState]:
        with self._session_factory() as db:
            payload = self._cases.runtime_binding(
                db,
                self._context,
                self._workspace_id,
                self._conversation_record_id,
            )
        if payload is None:
            return None
        return AgentRuntimeBindingState(
            sdk_conversation_id=payload.get("sdk_conversation_id"),
            sdk_storage_path=payload.get("sdk_storage_path"),
            conversation_record_id=payload.get("conversation_record_id"),
        )

    def persist_identity(self, sdk_conversation_id: str) -> bool:
        with self._session_factory() as db:
            return self._cases.save_runtime_identity(
                db,
                self._context,
                self._workspace_id,
                sdk_conversation_id,
                self._conversation_record_id,
            )

    def save_checkpoint(self, checkpoint_json: str) -> bool:
        with self._session_factory() as db:
            return self._cases.save_checkpoint(
                db,
                self._context,
                self._workspace_id,
                checkpoint_json,
            )

    def consume_checkpoint(self) -> Optional[str]:
        with self._session_factory() as db:
            return self._cases.consume_checkpoint(
                db,
                self._context,
                self._workspace_id,
            )
