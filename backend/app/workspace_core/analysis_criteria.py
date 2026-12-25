"""Read and replace the Workspace's short, durable price analysis criteria."""

from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.base import _utcnow, as_utc
from app.db.workspace_models import Workspace, WorkspaceAnalysisCriteriaVersion

from .cases import _ScopedCases
from .errors import AnalysisCriteriaConflict, AnalysisCriteriaNotFound
from .execution import AuthorizationPolicy, ExecutionContext
from .referential import ReferentialRevisionService


MAX_ANALYSIS_CRITERIA_LENGTH = 1200


@dataclass(frozen=True)
class AnalysisCriteria:
    version: int = 0
    text: str = ""
    referential_revision: str | None = None
    updated_at: str | None = None


class AnalysisCriteriaCases(_ScopedCases):
    def __init__(self, policy: AuthorizationPolicy, referentials: ReferentialRevisionService):
        super().__init__(policy)
        self._referentials = referentials

    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.get(Workspace, workspace_id)
        if workspace is None:
            raise AnalysisCriteriaNotFound("Workspace não encontrado")
        return workspace

    @staticmethod
    def _read(db: Session, workspace_id: str, version: int) -> AnalysisCriteria:
        if version == 0:
            return AnalysisCriteria()
        row = db.get(WorkspaceAnalysisCriteriaVersion, (workspace_id, version))
        if row is None:
            raise AnalysisCriteriaNotFound("Versão dos critérios não encontrada no Workspace")
        return AnalysisCriteria(row.version, row.text, row.referential_revision, as_utc(row.updated_at).isoformat())

    def get(
        self, db: Session, context: ExecutionContext, workspace_id: str, *, version: int | None = None,
    ) -> AnalysisCriteria:
        self._authorize(context, action="workspace.analysis_criteria.read", workspace_id=workspace_id)
        workspace = self._workspace(db, workspace_id)
        return self._read(db, workspace_id, workspace.analysis_criteria_version if version is None else version)

    def save(
        self, db: Session, context: ExecutionContext, workspace_id: str, *,
        text: str, expected_version: int, turn_referential_revision: str | None = None,
    ) -> tuple[AnalysisCriteria, bool]:
        self._authorize(context, action="workspace.analysis_criteria.write", workspace_id=workspace_id)
        current = self.get(db, context, workspace_id)
        text = text.strip()
        if len(text) > MAX_ANALYSIS_CRITERIA_LENGTH:
            raise ValueError("Resuma os critérios de análise em até 1200 caracteres.")
        workspace = self._workspace(db, workspace_id)
        active_pointer = workspace.active_referential_revision
        revision = self._referentials.active_revision_id(db, workspace_id)
        if not revision:
            raise ValueError("Critérios de análise exigem um referencial confirmado.")
        if turn_referential_revision is not None and turn_referential_revision != revision:
            raise AnalysisCriteriaConflict("referencial_alterado", current)
        same_basis = current.version == 0 or current.referential_revision == revision
        same_text = text == current.text and same_basis
        is_retry = current.version > 0 and expected_version == current.version - 1
        if same_text and (expected_version == current.version or is_retry):
            return current, False
        if expected_version != current.version:
            raise AnalysisCriteriaConflict("versao_criterios_desatualizada", current)

        next_version = expected_version + 1
        now = _utcnow()
        # Claim the next version and append its immutable snapshot in one transaction.
        claim = db.execute(
            update(Workspace)
            .where(
                Workspace.id == workspace_id,
                Workspace.analysis_criteria_version == expected_version,
                Workspace.active_referential_revision.is_not_distinct_from(active_pointer),
            )
            .values(analysis_criteria_version=next_version)
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            db.rollback()
            latest = self.get(db, context, workspace_id)
            if self._referentials.active_revision_id(db, workspace_id) != revision:
                raise AnalysisCriteriaConflict("referencial_alterado", latest)
            if latest.version == next_version and latest.text == text and latest.referential_revision == revision:
                return latest, False
            raise AnalysisCriteriaConflict("versao_criterios_desatualizada", latest)
        db.add(WorkspaceAnalysisCriteriaVersion(
            workspace_id=workspace_id, version=next_version, text=text,
            referential_revision=revision, updated_at=now,
        ))
        db.commit()
        db.expire(workspace, ["analysis_criteria_version"])
        return AnalysisCriteria(next_version, text, revision, now.isoformat()), True
