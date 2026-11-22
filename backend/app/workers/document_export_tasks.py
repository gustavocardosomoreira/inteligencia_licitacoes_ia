"""Worker implementation for collective Workspace document ZIP exports."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

import zipstream

from app.core.config import settings
from app.db.base import _utcnow, as_utc
from app.db.session import SessionLocal
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.db.workspace_models import WorkspaceCandidate
from app.procurement import DocumentSizeLimitExceeded, ProcurementFileService
from app.procurement.acquisition import ExecutionClass
from app.procurement.documents import PNCPDocumentTransport
from app.services.workspace_document_export import WorkspaceDocumentExportService
from app.workers.document_export_queue import huey


logger = logging.getLogger(__name__)

DEFAULT_MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_PACKAGE_BYTES = 250 * 1024 * 1024


class ExportPackageLimitExceeded(RuntimeError):
    """Source material or final ZIP exceeded the package budget."""


class ExportRemoteUnavailable(RuntimeError):
    """The PNCP could not supply enough source data to build the export."""


def document_export_storage_root() -> Path:
    configured = settings.DOWNLOAD_EXPORT_STORAGE_DIR
    if configured:
        return Path(configured)
    return Path(tempfile.gettempdir()) / "inteligencia-licitacoes-document-exports"


def artifact_path(artifact_key: str, *, storage_root: Path | None = None) -> Path:
    # artifact_key is worker-owned and intentionally contains no path separator.
    if not re.fullmatch(r"[0-9a-fA-F-]{36}\.zip", str(artifact_key or "")):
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


class WorkerDocumentStager:
    """Stream PNCP bytes to worker-local disk without touching CacheArquivo."""

    def __init__(self, transport: PNCPDocumentTransport | None = None) -> None:
        self._transport = transport or PNCPDocumentTransport()

    def materialize(
        self,
        ref,
        *,
        directory: Path,
        max_bytes: int,
    ) -> tuple[Path | None, int]:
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
                        raise DocumentSizeLimitExceeded(
                            f"document exceeds byte limit ({max_bytes})"
                        )
                    staged.write(chunk)
            if total == 0:
                staged_path.unlink(missing_ok=True)
                return None, 0
            return staged_path, total
        except Exception:
            if staged_path is not None:
                staged_path.unlink(missing_ok=True)
            raise


def _cleanup_expired_artifacts(db, storage_root: Path) -> None:
    now = _utcnow()
    jobs = (
        db.query(WorkspaceDocumentExport)
        .filter(
            WorkspaceDocumentExport.status.in_(("completed", "completed_partial", "expired")),
            WorkspaceDocumentExport.expires_at.isnot(None),
        )
        .all()
    )
    changed = False
    for job in jobs:
        if job.expires_at is None or as_utc(job.expires_at) > now:
            continue
        if job.artifact_key:
            try:
                artifact_path(job.artifact_key, storage_root=storage_root).unlink(missing_ok=True)
            except (OSError, ValueError):
                logger.warning("Could not delete expired document-export artifact %s", job.id)
        if job.status != "expired":
            job.status = "expired"
            changed = True
    if changed:
        db.commit()


def _mark_failed(db, job_id: str, message: str) -> None:
    job = db.get(WorkspaceDocumentExport, job_id)
    if job is None or job.status in {"completed", "completed_partial", "expired"}:
        return
    job.status = "failed"
    job.error = message
    job.completed_at = _utcnow()
    job.expires_at = None
    job.artifact_key = None
    db.commit()


def process_document_export(
    job_id: str,
    *,
    file_service: ProcurementFileService | None = None,
    stager: WorkerDocumentStager | None = None,
    storage_root: Path | None = None,
    max_document_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES,
    max_package_bytes: int = DEFAULT_MAX_PACKAGE_BYTES,
) -> None:
    """Build one flat ZIP with a folder per candidate using bounded disk I/O."""
    root = storage_root or document_export_storage_root()
    root.mkdir(parents=True, exist_ok=True)
    source_root = root / "staging" / job_id
    artifact_root = root / "artifacts"
    artifact_root.mkdir(parents=True, exist_ok=True)
    source_root.mkdir(parents=True, exist_ok=True)

    file_service = file_service or ProcurementFileService()
    stager = stager or WorkerDocumentStager()
    db = SessionLocal()
    partial_path: Path | None = None
    try:
        _cleanup_expired_artifacts(db, root)
        job = db.get(WorkspaceDocumentExport, job_id)
        if job is None or job.status in {"completed", "completed_partial", "expired"}:
            return

        try:
            candidate_ids = [int(value) for value in json.loads(job.candidate_ids_json)]
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("A exportação possui uma seleção de candidatos inválida.") from exc

        candidates = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.workspace_id == job.workspace_id,
                WorkspaceCandidate.id.in_(candidate_ids),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .all()
        )
        by_id = {candidate.id: candidate for candidate in candidates}
        if len(by_id) != len(candidate_ids):
            raise RuntimeError("A seleção da exportação deixou de ser válida neste Workspace.")

        job.status = "running"
        job.started_at = job.started_at or _utcnow()
        job.error = None
        job.candidate_completed = 0
        job.file_total = 0
        job.file_completed = 0
        job.bytes_processed = 0
        job.omitted_count = 0
        db.commit()

        archive = zipstream.ZipStream(compress_type=zipstream.ZIP_DEFLATED)
        omissions: list[dict[str, Any]] = []
        staged_paths: list[Path] = []
        source_bytes = 0
        successful_files = 0
        remote_failures = 0

        for index, candidate_id in enumerate(candidate_ids, start=1):
            candidate = by_id[candidate_id]
            numero_controle_pncp = candidate.numero_controle_pncp
            if db.in_transaction():
                db.rollback()
            result = file_service.list_files(
                db,
                numero_controle_pncp,
                include_related=True,
                execution_class=ExecutionClass.BACKGROUND,
            )
            if result.state == "failed":
                raise ExportRemoteUnavailable(
                    "O PNCP não respondeu à consulta dos documentos após as tentativas previstas."
                )
            if result.errors:
                for resource in sorted(result.errors):
                    omissions.append(
                        _omission(
                            None,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Uma fonte de documentos do PNCP não pôde ser consultada.",
                            resource=resource,
                        )
                    )

            files = [dict(item) for item in result.files]
            job = db.get(WorkspaceDocumentExport, job_id)
            if job is None:
                return
            job.file_total = int(job.file_total or 0) + len(files)
            job.omitted_count = len(omissions)
            db.commit()

            safe_pncp = _safe_name(numero_controle_pncp, fallback=str(candidate_id))
            folder = f"cand_{index}_{safe_pncp}"
            candidate_source_dir = source_root / str(candidate_id)

            for item in files:
                job = db.get(WorkspaceDocumentExport, job_id)
                if job is None:
                    return
                try:
                    ref = file_service.document_ref(numero_controle_pncp, item)
                except ValueError as exc:
                    omissions.append(
                        _omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason=str(exc),
                        )
                    )
                    job.file_completed = int(job.file_completed or 0) + 1
                    job.omitted_count = len(omissions)
                    db.commit()
                    continue

                remaining = max_package_bytes - source_bytes
                if remaining <= 0:
                    raise ExportPackageLimitExceeded(
                        "O conjunto de documentos excede o limite de 250 MiB por pacote."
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
                            "O conjunto de documentos excede o limite de 250 MiB por pacote."
                        )
                    omissions.append(
                        _omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Documento excede o limite individual de 25 MiB.",
                        )
                    )
                    job.file_completed = int(job.file_completed or 0) + 1
                    job.omitted_count = len(omissions)
                    db.commit()
                    continue
                except Exception:
                    remote_failures += 1
                    omissions.append(
                        _omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Falha ao consultar documento no PNCP após as tentativas previstas.",
                        )
                    )
                    job.file_completed = int(job.file_completed or 0) + 1
                    job.omitted_count = len(omissions)
                    db.commit()
                    continue

                if staged_path is None:
                    omissions.append(
                        _omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Documento não está disponível no PNCP.",
                        )
                    )
                else:
                    source_bytes += file_size
                    if source_bytes > max_package_bytes:
                        staged_path.unlink(missing_ok=True)
                        raise ExportPackageLimitExceeded(
                            "O conjunto de documentos excede o limite de 250 MiB por pacote."
                        )
                    staged_paths.append(staged_path)
                    archive.add_path(
                        staged_path,
                        arcname=f"{folder}/{_document_arcname(item)}",
                    )
                    successful_files += 1
                    job.bytes_processed = source_bytes

                job.file_completed = int(job.file_completed or 0) + 1
                job.omitted_count = len(omissions)
                db.commit()

            job = db.get(WorkspaceDocumentExport, job_id)
            if job is None:
                return
            job.candidate_completed = index
            job.omitted_count = len(omissions)
            db.commit()

        if successful_files == 0:
            if remote_failures or omissions:
                raise ExportRemoteUnavailable(
                    "Nenhum documento pôde ser obtido do PNCP após as tentativas previstas."
                )
            raise RuntimeError("Nenhum documento foi encontrado para as contratações da exportação.")

        if omissions:
            archive.add(
                json.dumps(
                    {"omitted_files": omissions},
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8"),
                "omitted_files.json",
            )

        artifact_key = f"{job_id}.zip"
        final_path = artifact_path(artifact_key, storage_root=root)
        partial_path = final_path.with_suffix(".zip.partial")
        bytes_written = 0
        with partial_path.open("wb") as destination:
            for chunk in archive:
                bytes_written += len(chunk)
                if bytes_written > max_package_bytes:
                    raise ExportPackageLimitExceeded(
                        "O arquivo ZIP excede o limite de 250 MiB por pacote."
                    )
                destination.write(chunk)
        os.replace(partial_path, final_path)
        partial_path = None

        job = db.get(WorkspaceDocumentExport, job_id)
        if job is None:
            final_path.unlink(missing_ok=True)
            return
        filename = (
            f"workspace_{job.workspace_id[:8]}_analisados.zip"
            if job.scope == "analyzed"
            else f"workspace_{job.workspace_id[:8]}_contratacoes_selecionadas.zip"
        )
        WorkspaceDocumentExportService().mark_ready(
            job,
            partial=bool(omissions),
            artifact_key=artifact_key,
            filename=filename,
        )
        job.bytes_processed = source_bytes
        job.omitted_count = len(omissions)
        db.commit()
    except ExportPackageLimitExceeded as exc:
        db.rollback()
        _mark_failed(db, job_id, str(exc))
    except ExportRemoteUnavailable as exc:
        db.rollback()
        _mark_failed(db, job_id, str(exc))
    except Exception:
        db.rollback()
        logger.exception("Workspace document export %s failed", job_id)
        _mark_failed(db, job_id, "Não foi possível concluir a exportação de documentos.")
    finally:
        if partial_path is not None:
            partial_path.unlink(missing_ok=True)
        db.close()
        shutil.rmtree(source_root, ignore_errors=True)


@huey.task(retries=1, retry_delay=5)
def run_document_export(job_id: str) -> None:
    process_document_export(job_id)
