"""Worker implementation for collective Workspace document ZIP exports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from typing import Any
import uuid

import zipstream

from app.core.config import settings
from app.db.base import _utcnow, as_utc
from app.db.session import SessionLocal
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import WorkspaceCandidate
from app.procurement import DocumentSizeLimitExceeded, ProcurementFileService
from app.procurement.acquisition import ExecutionClass
from app.procurement.documents import PNCPDocumentTransport
from app.services.workspace_document_export import READY_EXPORT_STATUSES, dispatch_pending_export
from app.workers.document_export_queue import enqueue_document_export, huey


logger = logging.getLogger(__name__)

MAX_RECOVERY_ATTEMPTS = 5
MAX_HEARTBEAT_LIFETIME_SECONDS = 60 * 60


class ExportPackageLimitExceeded(RuntimeError):
    """Source material or final ZIP exceeded the package budget."""


class ExportRemoteUnavailable(RuntimeError):
    """The PNCP could not supply enough source data to build the export."""


class ExportAttemptLost(RuntimeError):
    """A newer attempt owns the durable job."""


@dataclass(frozen=True)
class ExportAttempt:
    job_id: str
    run_token: str
    workspace_id: str
    scope: str
    candidate_ids: tuple[int, ...]
    candidates: dict[int, str]


def document_export_storage_root() -> Path:
    configured = settings.DOWNLOAD_EXPORT_STORAGE_DIR
    if configured:
        return Path(configured)
    return Path(tempfile.gettempdir()) / "inteligencia-licitacoes-document-exports"


def artifact_path(artifact_key: str, *, storage_root: Path | None = None) -> Path:
    # New artifacts include the run token. Keep the legacy shape readable until
    # already-prepared local artifacts have naturally expired.
    if not re.fullmatch(
        r"[0-9a-fA-F-]{36}(?:_[0-9a-fA-F-]{36})?\.zip",
        str(artifact_key or ""),
    ):
        raise ValueError("Invalid document-export artifact key")
    root = storage_root or document_export_storage_root()
    return root / "artifacts" / artifact_key


def _safe_name(value: object, *, fallback: str) -> str:
    text = str(value or fallback).strip() or fallback
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", text)


def _display_document_id(item: dict[str, Any]) -> str:
    value = item.get("id") or item.get("pncp_document_id") or item.get("id_documento")
    return str(value or "unknown")


def _document_arcname(item: dict[str, Any]) -> str:
    display_id = _display_document_id(item)
    name = (
        item.get("titulo")
        or item.get("nomeArquivo")
        or item.get("name")
        or f"doc_{display_id}.pdf"
    )
    return f"{display_id}_{_safe_name(name, fallback=f'doc_{display_id}.pdf')}"


def _omission(
    item: dict[str, Any] | None,
    *,
    candidate_id: int,
    numero_controle_pncp: str,
    reason: str,
    resource: str | None = None,
) -> dict[str, Any]:
    item = item or {}
    result = {
        "candidate_id": candidate_id,
        "numero_controle_pncp": numero_controle_pncp,
        "id": item.get("id"),
        "name": item.get("titulo") or item.get("nomeArquivo") or item.get("name"),
        "source_type": item.get("source_type") or item.get("source"),
        "source_entity_id": item.get("source_entity_id"),
        "pncp_document_id": item.get("pncp_document_id"),
        "reason": reason,
    }
    if resource:
        result["resource"] = resource
    return result


def _byte_limit_label(value: int) -> str:
    mib = value / (1024 * 1024)
    return f"{mib:g} MiB" if mib >= 1 else f"{value} bytes"


class WorkerDocumentStager:
    """Stream PNCP bytes to worker-local disk without touching CacheArquivo."""

    def __init__(self, transport: PNCPDocumentTransport | None = None) -> None:
        self._transport = transport or PNCPDocumentTransport()

    def materialize(self, ref, *, directory: Path, max_bytes: int) -> tuple[Path | None, int]:
        directory.mkdir(parents=True, exist_ok=True)
        staged_path: Path | None = None
        total = 0
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=directory,
                prefix="document-",
                suffix=".source",
                delete=False,
            ) as staged:
                staged_path = Path(staged.name)
                for chunk in self._transport.stream(ref):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise DocumentSizeLimitExceeded(f"document exceeds byte limit ({max_bytes})")
                    staged.write(chunk)
            if total == 0:
                staged_path.unlink(missing_ok=True)
                return None, 0
            return staged_path, total
        except Exception:
            if staged_path is not None:
                staged_path.unlink(missing_ok=True)
            raise


def _claim_job(job_id: str, *, lease_seconds: int) -> ExportAttempt | None:
    run_token = str(uuid.uuid4())
    now = _utcnow()
    db = SessionLocal()
    try:
        claimed = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.status == "queued",
            )
            .update(
                {
                    WorkspaceDocumentExport.status: "running",
                    WorkspaceDocumentExport.run_token: run_token,
                    WorkspaceDocumentExport.lease_expires_at: now + timedelta(seconds=lease_seconds),
                    WorkspaceDocumentExport.started_at: now,
                    WorkspaceDocumentExport.error: None,
                    WorkspaceDocumentExport.candidate_completed: 0,
                    WorkspaceDocumentExport.file_total: 0,
                    WorkspaceDocumentExport.file_completed: 0,
                    WorkspaceDocumentExport.bytes_processed: 0,
                    WorkspaceDocumentExport.omitted_count: 0,
                },
                synchronize_session=False,
            )
        )
        if claimed != 1:
            db.rollback()
            return None
        db.commit()

        row = (
            db.query(
                WorkspaceDocumentExport.workspace_id,
                WorkspaceDocumentExport.scope,
                WorkspaceDocumentExport.candidate_ids_json,
            )
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.run_token == run_token,
            )
            .one()
        )
        try:
            candidate_ids = tuple(int(value) for value in json.loads(row.candidate_ids_json))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("A exportação possui uma seleção de candidatos inválida.") from exc
        candidate_rows = (
            db.query(WorkspaceCandidate.id, WorkspaceCandidate.numero_controle_pncp)
            .filter(
                WorkspaceCandidate.workspace_id == row.workspace_id,
                WorkspaceCandidate.id.in_(candidate_ids),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .all()
        )
        candidates = {int(candidate_id): str(numero) for candidate_id, numero in candidate_rows}
        if len(candidates) != len(candidate_ids):
            raise RuntimeError("A seleção da exportação deixou de ser válida neste Workspace.")
        db.rollback()
        return ExportAttempt(
            job_id=job_id,
            run_token=run_token,
            workspace_id=str(row.workspace_id),
            scope=str(row.scope),
            candidate_ids=candidate_ids,
            candidates=candidates,
        )
    except Exception:
        db.rollback()
        _mark_failed(job_id, run_token, "A seleção da exportação deixou de ser válida neste Workspace.")
        return None
    finally:
        db.close()


def _renew_lease(job_id: str, run_token: str, lease_seconds: int) -> bool:
    now = _utcnow()
    db = SessionLocal()
    try:
        updated = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.status == "running",
                WorkspaceDocumentExport.run_token == run_token,
                WorkspaceDocumentExport.lease_expires_at > now,
            )
            .update(
                {WorkspaceDocumentExport.lease_expires_at: now + timedelta(seconds=lease_seconds)},
                synchronize_session=False,
            )
        )
        db.commit()
        return updated == 1
    finally:
        db.close()


class LeaseHeartbeat:
    """Renew one attempt with short independent sessions for a bounded lifetime."""

    def __init__(
        self,
        job_id: str,
        run_token: str,
        lease_seconds: int,
        *,
        max_lifetime_seconds: int = MAX_HEARTBEAT_LIFETIME_SECONDS,
    ) -> None:
        self.job_id = job_id
        self.run_token = run_token
        self.lease_seconds = lease_seconds
        self.max_lifetime_seconds = max_lifetime_seconds
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"export-lease-{job_id[:8]}")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=max(1.0, min(5.0, self.lease_seconds)))

    def assert_current(self) -> None:
        if self._lost.is_set():
            raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")

    def _run(self) -> None:
        started = time.monotonic()
        interval = max(0.2, self.lease_seconds / 3)
        while not self._stop.wait(interval):
            if time.monotonic() - started >= self.max_lifetime_seconds:
                self._lost.set()
                return
            try:
                if not _renew_lease(self.job_id, self.run_token, self.lease_seconds):
                    self._lost.set()
                    return
            except Exception:
                logger.exception("Could not renew document-export lease %s", self.job_id)
                self._lost.set()
                return


def _update_attempt(job_id: str, run_token: str, lease_seconds: int, **values) -> None:
    now = _utcnow()
    db = SessionLocal()
    try:
        values[WorkspaceDocumentExport.lease_expires_at] = now + timedelta(seconds=lease_seconds)
        updated = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.status == "running",
                WorkspaceDocumentExport.run_token == run_token,
                WorkspaceDocumentExport.lease_expires_at > now,
            )
            .update(values, synchronize_session=False)
        )
        db.commit()
        if updated != 1:
            raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")
    finally:
        db.close()


def _mark_failed(job_id: str, run_token: str, message: str) -> bool:
    now = _utcnow()
    db = SessionLocal()
    try:
        updated = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.status == "running",
                WorkspaceDocumentExport.run_token == run_token,
                WorkspaceDocumentExport.lease_expires_at > now,
            )
            .update(
                {
                    WorkspaceDocumentExport.status: "failed",
                    WorkspaceDocumentExport.error: message,
                    WorkspaceDocumentExport.completed_at: now,
                    WorkspaceDocumentExport.expires_at: None,
                    WorkspaceDocumentExport.artifact_key: None,
                    WorkspaceDocumentExport.run_token: None,
                    WorkspaceDocumentExport.lease_expires_at: None,
                },
                synchronize_session=False,
            )
        )
        db.commit()
        return updated == 1
    finally:
        db.close()


def _publish_ready(
    attempt: ExportAttempt,
    *,
    partial: bool,
    artifact_key: str,
    filename: str,
    source_bytes: int,
    omitted_count: int,
    artifact_ttl_seconds: int,
) -> bool:
    now = _utcnow()
    db = SessionLocal()
    try:
        updated = (
            db.query(WorkspaceDocumentExport)
            .filter(
                WorkspaceDocumentExport.id == attempt.job_id,
                WorkspaceDocumentExport.status == "running",
                WorkspaceDocumentExport.run_token == attempt.run_token,
                WorkspaceDocumentExport.lease_expires_at > now,
            )
            .update(
                {
                    WorkspaceDocumentExport.status: "completed_partial" if partial else "completed",
                    WorkspaceDocumentExport.artifact_key: artifact_key,
                    WorkspaceDocumentExport.filename: filename,
                    WorkspaceDocumentExport.completed_at: now,
                    WorkspaceDocumentExport.expires_at: now + timedelta(seconds=artifact_ttl_seconds),
                    WorkspaceDocumentExport.bytes_processed: source_bytes,
                    WorkspaceDocumentExport.omitted_count: omitted_count,
                    WorkspaceDocumentExport.run_token: None,
                    WorkspaceDocumentExport.lease_expires_at: None,
                },
                synchronize_session=False,
            )
        )
        db.commit()
        return updated == 1
    finally:
        db.close()


def _cleanup_orphaned_attempts(root: Path, *, now) -> int:
    # Attempt tokens are never reused. A grace period also protects files
    # created shortly before publication or while maintenance takes a snapshot.
    cutoff = now.timestamp() - settings.DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS
    uuid_pattern = r"[0-9a-fA-F-]{36}"
    candidates = []
    for path in (root / "artifacts").glob("*"):
        match = re.fullmatch(rf"({uuid_pattern})(?:_({uuid_pattern}))?\.zip(?:\.partial)?", path.name)
        if match and not path.is_symlink() and path.is_file():
            candidates.append((path, match[1], match[2], path.name))
    for path in (root / "staging").glob("*/*"):
        if (re.fullmatch(uuid_pattern, path.parent.name)
                and re.fullmatch(uuid_pattern, path.name)
                and not path.parent.is_symlink() and not path.is_symlink() and path.is_dir()):
            candidates.append((path, path.parent.name, path.name, None))

    cleaned = 0
    for path, job_id, token, artifact_name in candidates:
        try:
            if path.stat().st_mtime > cutoff:
                continue
        except FileNotFoundError:
            continue
        with SessionLocal() as db:
            job = db.get(WorkspaceDocumentExport, job_id)
            protected = job is not None and (
                (job.status == "running" and (token is None or job.run_token == token))
                or (artifact_name is not None and job.artifact_key == artifact_name)
            )
        if protected:
            continue
        try:
            if artifact_name is None:
                shutil.rmtree(path)
                try:
                    path.parent.rmdir()
                except OSError:
                    pass
            else:
                path.unlink()
            cleaned += 1
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("Could not delete orphaned document-export path %s", path)
    return cleaned


def cleanup_expired_artifacts(*, storage_root: Path | None = None) -> int:
    """Remove due artifacts even when the row was already marked expired."""
    root = storage_root or document_export_storage_root()
    now = _utcnow()
    db = SessionLocal()
    try:
        rows = (
            db.query(
                WorkspaceDocumentExport.id,
                WorkspaceDocumentExport.expires_at,
                WorkspaceDocumentExport.artifact_key,
            )
            .filter(
                WorkspaceDocumentExport.status.in_((*READY_EXPORT_STATUSES, "expired")),
                WorkspaceDocumentExport.expires_at.isnot(None),
                WorkspaceDocumentExport.expires_at <= now,
                (WorkspaceDocumentExport.status != "expired")
                | (WorkspaceDocumentExport.artifact_key.isnot(None)),
            )
            .all()
        )
        db.rollback()
    finally:
        db.close()

    cleaned = 0
    for job_id, _expires_at, artifact_key in rows:
        artifact_removed = True
        if artifact_key:
            try:
                artifact_path(artifact_key, storage_root=root).unlink(missing_ok=True)
            except (OSError, ValueError):
                artifact_removed = False
                logger.warning("Could not delete expired document-export artifact %s", job_id)
        short = SessionLocal()
        try:
            short.query(WorkspaceDocumentExport).filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.expires_at.isnot(None),
                WorkspaceDocumentExport.expires_at <= now,
                WorkspaceDocumentExport.status.in_((*READY_EXPORT_STATUSES, "expired")),
            ).update(
                {
                    WorkspaceDocumentExport.status: "expired",
                    WorkspaceDocumentExport.artifact_key: None if artifact_removed else artifact_key,
                },
                synchronize_session=False,
            )
            short.commit()
            cleaned += 1
        finally:
            short.close()
    return cleaned + _cleanup_orphaned_attempts(root, now=now)


def _dispatch_pending_job(job_id: str) -> bool:
    db = SessionLocal()
    try:
        return dispatch_pending_export(
            db,
            job_id,
            enqueue=enqueue_document_export,
            claim_seconds=settings.DOWNLOAD_EXPORT_LEASE_SECONDS,
        )
    except Exception:
        logger.exception("Could not enqueue pending document export %s", job_id)
        return False
    finally:
        db.close()


def _recover_stale_running_job(job_id: str, *, now) -> bool:
    db = SessionLocal()
    try:
        snapshot = (
            db.query(
                WorkspaceDocumentExport.run_token,
                WorkspaceDocumentExport.lease_expires_at,
                WorkspaceDocumentExport.recovery_count,
            )
            .filter(
                WorkspaceDocumentExport.id == job_id,
                WorkspaceDocumentExport.status == "running",
            )
            .first()
        )
        if snapshot is None:
            return False
        if snapshot.lease_expires_at is not None and as_utc(snapshot.lease_expires_at) > now:
            return False

        recovery_count = int(snapshot.recovery_count or 0)
        base = db.query(WorkspaceDocumentExport).filter(
            WorkspaceDocumentExport.id == job_id,
            WorkspaceDocumentExport.status == "running",
            WorkspaceDocumentExport.run_token == snapshot.run_token,
            WorkspaceDocumentExport.recovery_count == recovery_count,
            (WorkspaceDocumentExport.lease_expires_at.is_(None))
            | (WorkspaceDocumentExport.lease_expires_at <= now),
        )
        if recovery_count >= MAX_RECOVERY_ATTEMPTS:
            base.update(
                {
                    WorkspaceDocumentExport.status: "failed",
                    WorkspaceDocumentExport.error: "A exportação não conseguiu progredir após as tentativas de recuperação.",
                    WorkspaceDocumentExport.completed_at: now,
                    WorkspaceDocumentExport.run_token: None,
                    WorkspaceDocumentExport.lease_expires_at: None,
                },
                synchronize_session=False,
            )
            db.commit()
            return False

        updated = base.update(
            {
                WorkspaceDocumentExport.status: "queued",
                WorkspaceDocumentExport.run_token: None,
                WorkspaceDocumentExport.lease_expires_at: None,
                WorkspaceDocumentExport.recovery_count: recovery_count + 1,
                WorkspaceDocumentExport.last_enqueued_at: None,
            },
            synchronize_session=False,
        )
        db.commit()
        if updated != 1:
            return False
    finally:
        db.close()
    return _dispatch_pending_job(job_id)


def reconcile_document_exports(*, startup: bool = False) -> int:
    """Recover stale running attempts and queued rows with unconfirmed delivery."""
    del startup  # Startup follows the same durable delivery rules as periodic maintenance.
    now = _utcnow()
    db = SessionLocal()
    try:
        running_ids = [
            row[0]
            for row in db.query(WorkspaceDocumentExport.id)
            .filter(
                WorkspaceDocumentExport.status == "running",
                (WorkspaceDocumentExport.lease_expires_at.is_(None))
                | (WorkspaceDocumentExport.lease_expires_at <= now),
            )
            .all()
        ]
        queued_ids = [
            row[0]
            for row in db.query(WorkspaceDocumentExport.id).filter(
                WorkspaceDocumentExport.status == "queued",
                WorkspaceDocumentExport.last_enqueued_at.is_(None),
                (WorkspaceDocumentExport.lease_expires_at.is_(None))
                | (WorkspaceDocumentExport.lease_expires_at <= now),
            )
            .all()
        ]
        db.rollback()
    finally:
        db.close()

    recovered = 0
    for job_id in running_ids:
        recovered += int(_recover_stale_running_job(job_id, now=now))
    for job_id in queued_ids:
        recovered += int(_dispatch_pending_job(job_id))
    return recovered


def process_document_export(
    job_id: str,
    *,
    file_service: ProcurementFileService | None = None,
    stager: WorkerDocumentStager | None = None,
    storage_root: Path | None = None,
    max_document_bytes: int | None = None,
    max_package_bytes: int | None = None,
    artifact_ttl_seconds: int | None = None,
    lease_seconds: int | None = None,
    heartbeat_max_seconds: int = MAX_HEARTBEAT_LIFETIME_SECONDS,
) -> None:
    """Build one ZIP using one fenced attempt and bounded worker-local disk I/O."""
    max_document_bytes = max_document_bytes or settings.DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES
    max_package_bytes = max_package_bytes or settings.DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES
    artifact_ttl_seconds = artifact_ttl_seconds or settings.DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS
    lease_seconds = lease_seconds or settings.DOWNLOAD_EXPORT_LEASE_SECONDS

    attempt = _claim_job(job_id, lease_seconds=lease_seconds)
    if attempt is None:
        return

    root = storage_root or document_export_storage_root()
    source_root = root / "staging" / job_id / attempt.run_token
    artifact_root = root / "artifacts"
    source_root.mkdir(parents=True, exist_ok=True)
    artifact_root.mkdir(parents=True, exist_ok=True)
    file_service = file_service or ProcurementFileService()
    stager = stager or WorkerDocumentStager()
    heartbeat = LeaseHeartbeat(
        job_id,
        attempt.run_token,
        lease_seconds,
        max_lifetime_seconds=heartbeat_max_seconds,
    )
    partial_path: Path | None = None
    final_path: Path | None = None
    published = False
    heartbeat.start()
    try:
        archive = zipstream.ZipStream(compress_type=zipstream.ZIP_DEFLATED)
        omissions: list[dict[str, Any]] = []
        source_bytes = 0
        successful_files = 0
        remote_failures = 0
        file_total = 0
        file_completed = 0

        for index, candidate_id in enumerate(attempt.candidate_ids, start=1):
            heartbeat.assert_current()
            numero_controle_pncp = attempt.candidates[candidate_id]
            discovery_db = SessionLocal()
            try:
                result = file_service.list_files(
                    discovery_db,
                    numero_controle_pncp,
                    include_related=True,
                    execution_class=ExecutionClass.BACKGROUND,
                )
            finally:
                if discovery_db.in_transaction():
                    discovery_db.rollback()
                discovery_db.close()
            heartbeat.assert_current()
            if result.state == "failed":
                raise ExportRemoteUnavailable(
                    "O PNCP não respondeu à consulta dos documentos após as tentativas previstas."
                )
            if result.errors:
                for resource in sorted(result.errors):
                    omissions.append(_omission(
                        None,
                        candidate_id=candidate_id,
                        numero_controle_pncp=numero_controle_pncp,
                        reason="Uma fonte de documentos do PNCP não pôde ser consultada.",
                        resource=resource,
                    ))

            files = [dict(item) for item in result.files]
            file_total += len(files)
            _update_attempt(
                job_id,
                attempt.run_token,
                lease_seconds,
                file_total=file_total,
                omitted_count=len(omissions),
            )
            safe_pncp = _safe_name(numero_controle_pncp, fallback=str(candidate_id))
            folder = f"cand_{index}_{safe_pncp}"
            candidate_source_dir = source_root / str(candidate_id)

            for item in files:
                heartbeat.assert_current()
                try:
                    ref = file_service.document_ref(numero_controle_pncp, item)
                except ValueError as exc:
                    omissions.append(_omission(
                        item,
                        candidate_id=candidate_id,
                        numero_controle_pncp=numero_controle_pncp,
                        reason=str(exc),
                    ))
                    file_completed += 1
                    _update_attempt(
                        job_id, attempt.run_token, lease_seconds,
                        file_completed=file_completed, omitted_count=len(omissions),
                    )
                    continue

                remaining = max_package_bytes - source_bytes
                if remaining <= 0:
                    raise ExportPackageLimitExceeded(
                        f"O conjunto de documentos excede o limite de {_byte_limit_label(max_package_bytes)} por pacote."
                    )
                try:
                    staged_path, file_size = stager.materialize(
                        ref,
                        directory=candidate_source_dir,
                        max_bytes=min(max_document_bytes, remaining),
                    )
                except DocumentSizeLimitExceeded:
                    if remaining < max_document_bytes:
                        raise ExportPackageLimitExceeded(
                            f"O conjunto de documentos excede o limite de {_byte_limit_label(max_package_bytes)} por pacote."
                        )
                    omissions.append(_omission(
                        item,
                        candidate_id=candidate_id,
                        numero_controle_pncp=numero_controle_pncp,
                        reason=f"Documento excede o limite individual de {_byte_limit_label(max_document_bytes)}.",
                    ))
                    file_completed += 1
                    _update_attempt(
                        job_id, attempt.run_token, lease_seconds,
                        file_completed=file_completed, omitted_count=len(omissions),
                    )
                    continue
                except Exception:
                    remote_failures += 1
                    omissions.append(_omission(
                        item,
                        candidate_id=candidate_id,
                        numero_controle_pncp=numero_controle_pncp,
                        reason="Falha ao consultar documento no PNCP após as tentativas previstas.",
                    ))
                    file_completed += 1
                    _update_attempt(
                        job_id, attempt.run_token, lease_seconds,
                        file_completed=file_completed, omitted_count=len(omissions),
                    )
                    continue

                heartbeat.assert_current()
                if staged_path is None:
                    omissions.append(_omission(
                        item,
                        candidate_id=candidate_id,
                        numero_controle_pncp=numero_controle_pncp,
                        reason="Documento não está disponível no PNCP.",
                    ))
                else:
                    source_bytes += file_size
                    if source_bytes > max_package_bytes:
                        staged_path.unlink(missing_ok=True)
                        raise ExportPackageLimitExceeded(
                            f"O conjunto de documentos excede o limite de {_byte_limit_label(max_package_bytes)} por pacote."
                        )
                    archive.add_path(staged_path, arcname=f"{folder}/{_document_arcname(item)}")
                    successful_files += 1
                file_completed += 1
                _update_attempt(
                    job_id,
                    attempt.run_token,
                    lease_seconds,
                    file_completed=file_completed,
                    bytes_processed=source_bytes,
                    omitted_count=len(omissions),
                )

            _update_attempt(
                job_id,
                attempt.run_token,
                lease_seconds,
                candidate_completed=index,
                omitted_count=len(omissions),
            )

        if successful_files == 0:
            if remote_failures or omissions:
                raise ExportRemoteUnavailable(
                    "Nenhum documento pôde ser obtido do PNCP após as tentativas previstas."
                )
            raise RuntimeError("Nenhum documento foi encontrado para as contratações da exportação.")

        if omissions:
            archive.add(
                json.dumps({"omitted_files": omissions}, ensure_ascii=False, indent=2).encode("utf-8"),
                "omitted_files.json",
            )

        artifact_key = f"{job_id}_{attempt.run_token}.zip"
        final_path = artifact_path(artifact_key, storage_root=root)
        partial_path = final_path.with_suffix(".zip.partial")
        bytes_written = 0
        with partial_path.open("wb") as destination:
            for chunk in archive:
                heartbeat.assert_current()
                bytes_written += len(chunk)
                if bytes_written > max_package_bytes:
                    raise ExportPackageLimitExceeded(
                        f"O arquivo ZIP excede o limite de {_byte_limit_label(max_package_bytes)} por pacote."
                    )
                destination.write(chunk)
        os.replace(partial_path, final_path)
        partial_path = None
        heartbeat.assert_current()
        filename = f"workspace_{attempt.workspace_id[:8]}_documentos.zip"
        published = _publish_ready(
            attempt,
            partial=bool(omissions),
            artifact_key=artifact_key,
            filename=filename,
            source_bytes=source_bytes,
            omitted_count=len(omissions),
            artifact_ttl_seconds=artifact_ttl_seconds,
        )
        if not published:
            raise ExportAttemptLost("A tentativa perdeu o lease antes de publicar o artefato.")
    except ExportAttemptLost:
        logger.info("Workspace document export attempt lost lease: %s", job_id)
    except ExportPackageLimitExceeded as exc:
        _mark_failed(job_id, attempt.run_token, str(exc))
    except ExportRemoteUnavailable as exc:
        _mark_failed(job_id, attempt.run_token, str(exc))
    except Exception:
        logger.exception("Workspace document export %s failed", job_id)
        _mark_failed(job_id, attempt.run_token, "Não foi possível concluir a exportação de documentos.")
    finally:
        heartbeat.stop()
        if partial_path is not None:
            partial_path.unlink(missing_ok=True)
        if final_path is not None and not published:
            final_path.unlink(missing_ok=True)
        shutil.rmtree(source_root, ignore_errors=True)
        try:
            source_root.parent.rmdir()
        except OSError:
            pass


def _maintenance_due(timestamp) -> bool:
    interval = max(1, int(settings.DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS))
    return int(timestamp.timestamp()) % interval == 0


@huey.periodic_task(_maintenance_due)
def maintain_document_exports() -> None:
    reconcile_document_exports()
    cleanup_expired_artifacts()


@huey.task(retries=0)
def run_document_export(job_id: str) -> None:
    process_document_export(job_id)
