"""Workspace-owned read projections consumed by cross-module cases.

The concrete adapter is the only place in this module that knows the
Workspace ORM for the Investigation read surface.  Consumers receive detached
snapshots, so Investigation can validate scope and runtime identity without
becoming a second owner of Workspace persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol, Sequence

from sqlalchemy.orm import Session

from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversation,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService


@dataclass(frozen=True)
class WorkspaceReadSnapshot:
    id: str
    modo_operacao: str
    active_referential_revision: Optional[str]
    experiential_memory_json: Optional[str]


@dataclass(frozen=True)
class CandidateReadSnapshot:
    id: int
    workspace_id: str
    numero_controle_pncp: str
    title: Optional[str] = None
    orgao_nome: Optional[str] = None
    uf: Optional[str] = None


@dataclass(frozen=True)
class ConversationReadSnapshot:
    id: str
    workspace_id: str


@dataclass(frozen=True)
class RuntimeTurnReadSnapshot:
    id: str
    workspace_id: str
    conversation_id: Optional[str]
    parent_turn_id: Optional[str]
    trajectory_kind: Optional[str]
    trajectory_id: Optional[str]
    sdk_trajectory_id: Optional[str]
    started_at: Optional[datetime]
    outcome_status: Optional[str]


class WorkspaceReadPort(Protocol):
    """Authorized, detached Workspace projections for application consumers."""

    def workspace_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str
    ) -> Optional[WorkspaceReadSnapshot]: ...

    def candidate_snapshots(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_ids: Sequence[int],
    ) -> list[CandidateReadSnapshot]: ...

    def conversation_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str, conversation_id: str
    ) -> Optional[ConversationReadSnapshot]: ...

    def runtime_turn_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str, turn_id: str
    ) -> Optional[RuntimeTurnReadSnapshot]: ...

    def child_runtime_turns(
        self, db: Session, context: ExecutionContext, workspace_id: str, root_turn_id: str
    ) -> list[RuntimeTurnReadSnapshot]: ...

    def activity_summaries(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        turn_ids: Sequence[str],
        *,
        after: Optional[datetime] = None,
    ) -> tuple[str, ...]: ...


class WorkspaceCoreReadPort:
    """Default Workspace owner adapter for Investigation and retention reads."""

    def __init__(
        self,
        policy: AuthorizationPolicy,
        *,
        service: Optional[WorkspaceCoreService] = None,
        referentials: Optional[ReferentialRevisionService] = None,
    ) -> None:
        self._policy = policy
        self._service = service or WorkspaceCoreService()
        self._referentials = referentials or ReferentialRevisionService(CandidateDecisionService())

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: str,
        resource_kind: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind=resource_kind,
            resource_id=resource_id,
        )

    def workspace_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str
    ) -> Optional[WorkspaceReadSnapshot]:
        self._authorize(context, action="workspace.read", workspace_id=workspace_id)
        workspace = self._service.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        return WorkspaceReadSnapshot(
            id=str(workspace.id),
            modo_operacao=str(workspace.modo_operacao or "pesquisa_precos"),
            active_referential_revision=self._referentials.active_revision_id(db, workspace_id),
            experiential_memory_json=workspace.experiential_memory_json,
        )

    def candidate_snapshots(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_ids: Sequence[int],
    ) -> list[CandidateReadSnapshot]:
        normalized_ids = tuple(sorted({int(candidate_id) for candidate_id in candidate_ids}))
        if not normalized_ids:
            return []
        self._authorize(context, action="workspace.candidates.read", workspace_id=workspace_id)
        rows = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id.in_(normalized_ids),
            )
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        found_ids = {int(row.id) for row in rows}
        missing = set(normalized_ids) - found_ids
        if missing:
            raise ValueError(
                "Candidato não pertence ao workspace solicitado: "
                + ", ".join(str(candidate_id) for candidate_id in sorted(missing))
            )
        return [
            CandidateReadSnapshot(
                id=int(row.id),
                workspace_id=str(row.workspace_id),
                numero_controle_pncp=str(row.numero_controle_pncp),
                title=row.title,
                orgao_nome=row.orgao_nome,
                uf=row.uf,
            )
            for row in rows
        ]

    def conversation_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str, conversation_id: str
    ) -> Optional[ConversationReadSnapshot]:
        self._authorize(
            context,
            action="conversation.read",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        row = (
            db.query(WorkspaceConversation.id)
            .filter_by(id=conversation_id, workspace_id=workspace_id)
            .first()
        )
        if row is None:
            return None
        return ConversationReadSnapshot(id=str(row.id), workspace_id=workspace_id)

    def runtime_turn_snapshot(
        self, db: Session, context: ExecutionContext, workspace_id: str, turn_id: str
    ) -> Optional[RuntimeTurnReadSnapshot]:
        self._authorize(
            context,
            action="agent_turn.control.read",
            workspace_id=workspace_id,
            resource_kind="turn",
            resource_id=turn_id,
        )
        row = (
            db.query(WorkspaceTurn)
            .filter_by(id=turn_id, workspace_id=workspace_id)
            .first()
        )
        return self._turn_snapshot(row) if row is not None else None

    def child_runtime_turns(
        self, db: Session, context: ExecutionContext, workspace_id: str, root_turn_id: str
    ) -> list[RuntimeTurnReadSnapshot]:
        self._authorize(
            context,
            action="agent_turn.control.read",
            workspace_id=workspace_id,
            resource_kind="turn",
            resource_id=root_turn_id,
        )
        rows = (
            db.query(WorkspaceTurn)
            .filter_by(
                workspace_id=workspace_id,
                parent_turn_id=root_turn_id,
                trajectory_kind="child",
            )
            .order_by(WorkspaceTurn.started_at.asc(), WorkspaceTurn.id.asc())
            .all()
        )
        return [self._turn_snapshot(row) for row in rows]

    def activity_summaries(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        turn_ids: Sequence[str],
        *,
        after: Optional[datetime] = None,
    ) -> tuple[str, ...]:
        self._authorize(context, action="agent_turn.activity.read", workspace_id=workspace_id)
        normalized_ids = tuple(sorted({str(turn_id) for turn_id in turn_ids if str(turn_id)}))
        if not normalized_ids:
            return ()
        query = db.query(WorkspaceTurnActivity).filter(
            WorkspaceTurnActivity.workspace_id == workspace_id,
            WorkspaceTurnActivity.turn_id.in_(normalized_ids),
        )
        if after is not None:
            query = query.filter(WorkspaceTurnActivity.created_at > after)
        rows = query.order_by(
            WorkspaceTurnActivity.created_at.asc(),
            WorkspaceTurnActivity.turn_id.asc(),
            WorkspaceTurnActivity.sequence.asc(),
            WorkspaceTurnActivity.id.asc(),
        ).all()
        return tuple(row.summary.strip() for row in rows if row.summary and row.summary.strip())

    @staticmethod
    def _turn_snapshot(row: WorkspaceTurn) -> RuntimeTurnReadSnapshot:
        return RuntimeTurnReadSnapshot(
            id=str(row.id),
            workspace_id=str(row.workspace_id),
            conversation_id=row.conversation_id,
            parent_turn_id=row.parent_turn_id,
            trajectory_kind=row.trajectory_kind,
            trajectory_id=row.trajectory_id,
            sdk_trajectory_id=row.sdk_trajectory_id,
            started_at=row.started_at,
            outcome_status=row.outcome_status,
        )


__all__ = ["WorkspaceCoreReadPort", "WorkspaceReadPort"]
