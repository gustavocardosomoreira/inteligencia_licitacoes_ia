"""Durable orchestration for collective Workspace document exports."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS
from app.db.base import _utcnow, as_utc
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import Workspace, WorkspaceCandidate


DocumentExportScope = Literal["analyzed", "selected"]

ACTIVE_EXPORT_STATUSES = frozenset({"queued", "running"})
READY_EXPORT_STATUSES = frozenset({"completed", "completed_partial"})
TERMINAL_EXPORT_STATUSES = frozenset({
    "completed",
    "completed_partial",
    "failed",
    "expired",
})


def dispatch_pending_export(
    db: Session,
    job_id: str,
    *,
    enqueue: Callable[[str], Any],
    claim_seconds: int,
) -> bool:
    """Send a bounded wake for durable queued work without holding a transaction."""
    now = _utcnow()
    retry_before = now - timedelta(seconds=claim_seconds)
    claimed = (
        db.query(WorkspaceDocumentExport)
        .filter(
            WorkspaceDocumentExport.id == job_id,
            WorkspaceDocumentExport.status == "queued",
            (WorkspaceDocumentExport.last_enqueued_at.is_(None))
            | (WorkspaceDocumentExport.last_enqueued_at <= retry_before),
        )
        .update(
            {WorkspaceDocumentExport.last_enqueued_at: now},
            synchronize_session=False,
        )
    )
    db.commit()
    if claimed != 1:
        return False

    enqueue(job_id)
    return True


class DocumentExportError(RuntimeError):
    """Base exception for public document-export failures."""


class DocumentExportLimitExceeded(DocumentExportError):
    """The requested export is larger than the explicit package limit."""


class DocumentExportSelectionInvalid(DocumentExportError):
    """One or more selected candidates do not belong to the Workspace."""


class DocumentExportEmpty(DocumentExportError):
    """No candidate is eligible for the requested scope."""


class WorkspaceDocumentExportService:
    DEFAULT_MAX_CANDIDATES = 50
    DEFAULT_ARTIFACT_TTL_SECONDS = DEFAULT_DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS

    def __init__(
        self,
        *,
        max_candidates: int = DEFAULT_MAX_CANDIDATES,
        artifact_ttl_seconds: int = DEFAULT_ARTIFACT_TTL_SECONDS,
        dispatch_claim_seconds: int = 3 * 60,
        enqueue: Callable[[str], Any] | None = None,
    ) -> None:
        self._max_candidates = max_candidates
        self._artifact_ttl_seconds = artifact_ttl_seconds
        self._dispatch_claim_seconds = dispatch_claim_seconds
        self._enqueue = enqueue

    @staticmethod
    def _signature(candidate_ids: Sequence[int]) -> str:
        canonical = ",".join(str(value) for value in sorted(candidate_ids))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _resolve_selected(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Sequence[int] | None,
    ) -> list[int]:
        unique_ids = list(dict.fromkeys(int(value) for value in (candidate_ids or [])))
        if not unique_ids:
            raise DocumentExportEmpty("Selecione ao menos uma contratação para exportar.")
        if len(unique_ids) > self._max_candidates:
            raise DocumentExportLimitExceeded(
                f"Selecione no máximo {self._max_candidates} contratações por pacote."
            )

        rows = (
            db.query(WorkspaceCandidate.id)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id.in_(unique_ids),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .all()
        )
        found = {int(row[0]) for row in rows}
        missing = [candidate_id for candidate_id in unique_ids if candidate_id not in found]
        if missing:
            raise DocumentExportSelectionInvalid(
                "A seleção contém contratação inexistente, mesclada ou de outro Workspace."
            )
        return unique_ids

    def _resolve_analyzed(self, db: Session, workspace_id: str) -> list[int]:
        rows = (
            db.query(WorkspaceCandidate.id)
            .join(
                CandidateDecisionState,
                (CandidateDecisionState.candidate_id == WorkspaceCandidate.id)
                & (CandidateDecisionState.workspace_id == WorkspaceCandidate.workspace_id),
            )
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
                CandidateDecisionState.analysis_lifecycle == "completed",
            )
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        candidate_ids = [int(row[0]) for row in rows]
        if not candidate_ids:
            raise DocumentExportEmpty(
                "Nenhuma contratação com análise concluída está disponível para exportação."
            )
        if len(candidate_ids) > self._max_candidates:
            raise DocumentExportLimitExceeded(
                "Há mais contratações analisadas do que o limite atual de "
                f"{self._max_candidates} por pacote. Refine o conjunto antes de exportar."
            )
        return candidate_ids

    def resolve_candidate_ids(
        self,
        db: Session,
        workspace_id: str,
        scope: DocumentExportScope,
        candidate_ids: Sequence[int] | None = None,
    ) -> list[int]:
        if db.query(Workspace.id).filter(Workspace.id == workspace_id, Workspace.deleted_at.is_(None)).first() is None:
            raise DocumentExportSelectionInvalid("Workspace não encontrado.")
        if scope == "selected":
            return self._resolve_selected(db, workspace_id, candidate_ids)
        if scope == "analyzed":
            return self._resolve_analyzed(db, workspace_id)
        raise DocumentExportSelectionInvalid("Escopo de exportação inválido.")

    def _enqueue_job(self, job_id: str) -> None:
        if self._enqueue is not None:
            self._enqueue(job_id)
            return
        from app.services.document_export_artifact_client import DocumentExportArtifactClient

        del job_id
        DocumentExportArtifactClient().wake()

    def _wake_if_pending(self, db: Session, job: WorkspaceDocumentExport) -> bool:
        if job.status == "running":
            now = _utcnow()
            lease_expires_at = as_utc(job.lease_expires_at) if job.lease_expires_at is not None else None
            if lease_expires_at is not None and lease_expires_at > now:
                return False
            retry_before = now - timedelta(seconds=self._dispatch_claim_seconds)
            claimed = (
                db.query(WorkspaceDocumentExport)
                .filter(
                    WorkspaceDocumentExport.id == job.id,
                    WorkspaceDocumentExport.status == "running",
                    (WorkspaceDocumentExport.lease_expires_at.is_(None))
                    | (WorkspaceDocumentExport.lease_expires_at <= now),
                    (WorkspaceDocumentExport.last_enqueued_at.is_(None))
                    | (WorkspaceDocumentExport.last_enqueued_at <= retry_before),
                )
                .update(
                    {WorkspaceDocumentExport.last_enqueued_at: now},
                    synchronize_session=False,
                )
            )
            db.commit()
            if claimed != 1:
                return False
            try:
                self._enqueue_job(job.id)
            except Exception:
                return False
            return True

        if job.status != "queued":
            return False
        try:
            return dispatch_pending_export(
                db,
                job.id,
                enqueue=self._enqueue_job,
                claim_seconds=self._dispatch_claim_seconds,
            )
        except Exception:
            return False

    def create_export(
        self,
        db: Session,
        workspace_id: str,
        *,
        scope: DocumentExportScope,
        candidate_ids: Sequence[int] | None = None,
    ) -> tuple[WorkspaceDocumentExport, bool]:
        workspace = db.query(Workspace).filter_by(id=workspace_id).with_for_update().first()
        if workspace is None or workspace.deleted_at is not None:
            raise DocumentExportSelectionInvalid("Workspace não encontrado.")
        resolved_ids = self.resolve_candidate_ids(db, workspace_id, scope, candidate_ids)
        signature = self._signature(resolved_ids)
        active = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.workspace_id == workspace_id,
                WorkspaceDocumentExport.candidate_signature == signature,
                WorkspaceDocumentExport.status.in_(ACTIVE_EXPORT_STATUSES),
            )
            .order_by(WorkspaceDocumentExport.created_at.desc())
            .first()
        )
        if active is not None:
            self._wake_if_pending(db, active)
            return active, False

        job = WorkspaceDocumentExport(
            workspace_id=workspace_id,
            scope=scope,
            candidate_ids_json=json.dumps(resolved_ids),
            candidate_signature=signature,
            status="queued",
            candidate_total=len(resolved_ids),
            candidate_completed=0,
            file_total=0,
            file_completed=0,
            bytes_processed=0,
            omitted_count=0,
            recovery_count=0,
        )
        db.add(job)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            active = (
                db.query(WorkspaceDocumentExport)
                .filter(
                    WorkspaceDocumentExport.workspace_id == workspace_id,
                    WorkspaceDocumentExport.candidate_signature == signature,
                    WorkspaceDocumentExport.status.in_(ACTIVE_EXPORT_STATUSES),
                )
                .order_by(WorkspaceDocumentExport.created_at.desc())
                .first()
            )
            if active is not None:
                return active, False
            raise
        db.refresh(job)

        self._wake_if_pending(db, job)
        return job, True

    @staticmethod
    def expire_if_needed(db: Session, job: WorkspaceDocumentExport) -> bool:
        if job.expires_at is None or as_utc(job.expires_at) > _utcnow():
            return False
        if job.status in READY_EXPORT_STATUSES:
            job.status = "expired"
            db.commit()
            db.refresh(job)
            return True
        return job.status == "expired"

    def get_export(
        self,
        db: Session,
        workspace_id: str,
        export_id: str,
    ) -> WorkspaceDocumentExport | None:
        job = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == export_id,
                WorkspaceDocumentExport.workspace_id == workspace_id,
            )
            .first()
        )
        if job is not None:
            self.expire_if_needed(db, job)
            self._wake_if_pending(db, job)
        return job

    def mark_ready(
        self,
        job: WorkspaceDocumentExport,
        *,
        partial: bool,
        artifact_key: str,
        filename: str,
    ) -> None:
        now = _utcnow()
        job.status = "completed_partial" if partial else "completed"
        job.artifact_key = artifact_key
        job.filename = filename
        job.completed_at = now
        job.expires_at = now + timedelta(seconds=self._artifact_ttl_seconds)

    @staticmethod
    def serialize(job: WorkspaceDocumentExport, *, reused: bool | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": job.id,
            "workspace_id": job.workspace_id,
            "scope": job.scope,
            "status": job.status,
            "candidate_total": int(job.candidate_total or 0),
            "candidate_completed": int(job.candidate_completed or 0),
            "file_total": int(job.file_total or 0),
            "file_completed": int(job.file_completed or 0),
            "bytes_processed": int(job.bytes_processed or 0),
            "omitted_count": int(job.omitted_count or 0),
            "filename": job.filename,
            "error": job.error,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            "expires_at": job.expires_at.isoformat() if job.expires_at else None,
            "download_ready": job.status in READY_EXPORT_STATUSES and bool(job.artifact_key),
        }
        if reused is not None:
            payload["reused"] = reused
        return payload
