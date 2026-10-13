"""Workspace-owned immutable Research Referential revisions."""

from __future__ import annotations

import json
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.workspace_models import ResearchReferentialRevision, Workspace
from app.services.candidate_decision_service import CandidateDecisionService


class ReferentialRevisionService:
    def __init__(self, decision_service: CandidateDecisionService) -> None:
        self._decisions = decision_service

    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    def active_revision_id(self, db: Session, workspace_id: str) -> Optional[str]:
        workspace = self._workspace(db, workspace_id)
        if workspace.active_referential_revision:
            return workspace.active_referential_revision
        latest = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                ResearchReferentialRevision.sequence.desc(),
                ResearchReferentialRevision.confirmed_at.desc(),
            )
            .first()
        )
        return latest.revision_id if latest is not None else None

    def list_revisions(
        self, db: Session, workspace_id: str
    ) -> list[ResearchReferentialRevision]:
        self._workspace(db, workspace_id)
        return (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .order_by(ResearchReferentialRevision.sequence.asc())
            .all()
        )

    def get_revision(
        self,
        db: Session,
        workspace_id: str,
        revision_id: str,
    ) -> Optional[ResearchReferentialRevision]:
        """Return one immutable Workspace-owned Referential Revision."""
        self._workspace(db, workspace_id)
        return (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=revision_id)
            .first()
        )

    def _next_sequence(self, db: Session, workspace_id: str) -> int:
        current = (
            db.query(func.max(ResearchReferentialRevision.sequence))
            .filter_by(workspace_id=workspace_id)
            .scalar()
        )
        return int(current or 0) + 1

    @staticmethod
    def _criteria_payload(raw: str):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return raw

    def _matches_workspace_snapshot(
        self,
        workspace: Workspace,
        revision: ResearchReferentialRevision,
    ) -> bool:
        return (
            workspace.descricao_necessidade == revision.descricao_necessidade
            and self._criteria_payload(workspace.criterios_json)
            == self._criteria_payload(revision.criterios_json)
        )

    def confirm_revision(
        self,
        db: Session,
        workspace_id: str,
        revision_id: str,
        *,
        actor: str,
        commit: bool = True,
    ) -> ResearchReferentialRevision:
        clean_revision = " ".join(str(revision_id or "").split())
        if not clean_revision:
            raise ValueError("referential revision é obrigatória")
        workspace = self._workspace(db, workspace_id)
        existing = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=clean_revision)
            .first()
        )
        if existing is not None:
            active = self.active_revision_id(db, workspace_id)
            if active not in (None, clean_revision):
                raise ValueError(
                    f"Referential revision {clean_revision} já é histórica; revisão ativa é {active}"
                )
            workspace.active_referential_revision = clean_revision
            if commit:
                db.commit()
            else:
                db.flush()
            return existing

        active = self.active_revision_id(db, workspace_id)
        if active is not None:
            active_revision = (
                db.query(ResearchReferentialRevision)
                .filter_by(workspace_id=workspace_id, revision_id=active)
                .one()
            )
            if self._matches_workspace_snapshot(workspace, active_revision):
                raise ValueError(
                    "Nenhuma mudança material do referencial foi confirmada"
                )

        revision = ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id=clean_revision,
            sequence=self._next_sequence(db, workspace_id),
            descricao_necessidade=workspace.descricao_necessidade,
            criterios_json=workspace.criterios_json,
            confirmed_by=actor,
        )
        db.add(revision)
        workspace.active_referential_revision = clean_revision
        db.flush()
        # The decision projection owns staleness semantics. Its commit also
        # atomically commits the new immutable referential row and active pointer.
        self._decisions.advance_referential_revision(
            db,
            workspace_id,
            clean_revision,
            commit=commit,
        )
        if commit:
            db.refresh(revision)
        return revision

    def confirm_initial(
        self,
        db: Session,
        workspace_id: str,
        *,
        actor: str,
        commit: bool = True,
    ) -> ResearchReferentialRevision:
        active = self.active_revision_id(db, workspace_id)
        if active:
            return (
                db.query(ResearchReferentialRevision)
                .filter_by(workspace_id=workspace_id, revision_id=active)
                .one()
            )
        return self.confirm_revision(
            db,
            workspace_id,
            "rev-1",
            actor=actor,
            commit=commit,
        )

    def confirm_successor(
        self,
        db: Session,
        workspace_id: str,
        *,
        actor: str,
    ) -> ResearchReferentialRevision:
        sequence = self._next_sequence(db, workspace_id)
        return self.confirm_revision(
            db,
            workspace_id,
            f"rev-{sequence}",
            actor=actor,
        )

    def require_active(
        self,
        db: Session,
        workspace_id: str,
        requested_revision: str,
        *,
        actor: str,
    ) -> str:
        requested = " ".join(str(requested_revision or "").split())
        if not requested:
            raise ValueError("referential revision é obrigatória")
        active = self.active_revision_id(db, workspace_id)
        if active is None:
            self.confirm_revision(db, workspace_id, requested, actor=actor)
            return requested
        if active != requested:
            raise ValueError(
                f"Referential revision {requested} não é a revisão ativa {active}"
            )
        return requested
