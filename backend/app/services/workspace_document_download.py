"""Workspace-scoped document ZIP assembly behind Procurement interfaces."""

from __future__ import annotations

import io
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
import uuid
import zipfile
from typing import Optional

from sqlalchemy.orm import Session

from app.procurement import (
    DocumentSizeLimitExceeded,
    ProcurementAcquisition,
    ProcurementDocumentService,
    ProcurementFileService,
    get_procurement_acquisition,
)
from app.workspace_core.service import WorkspaceCoreService


logger = logging.getLogger(__name__)


class SelectedZipLimitExceeded(ValueError):
    """Raised when a selected-candidate package exceeds bounded preparation limits."""


class WorkspaceDocumentDownloadService:
    """Materialize candidate documents and package them without owning research policy."""

    DEFAULT_SELECTED_MAX_CANDIDATES = 50
    DEFAULT_SELECTED_MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
    DEFAULT_SELECTED_MAX_PACKAGE_BYTES = 250 * 1024 * 1024
    DEFAULT_PREPARED_TTL_SECONDS = 15 * 60

    def __init__(
        self,
        *,
        workspace_core: WorkspaceCoreService,
        procurement_acquisition: ProcurementAcquisition | None = None,
        procurement_files: ProcurementFileService | None = None,
        procurement_documents: ProcurementDocumentService | None = None,
        selected_max_candidates: int = DEFAULT_SELECTED_MAX_CANDIDATES,
        selected_max_document_bytes: int = DEFAULT_SELECTED_MAX_DOCUMENT_BYTES,
        selected_max_package_bytes: int = DEFAULT_SELECTED_MAX_PACKAGE_BYTES,
        prepared_dir: str | os.PathLike[str] | None = None,
        prepared_ttl_seconds: int = DEFAULT_PREPARED_TTL_SECONDS,
    ) -> None:
        acquisition = procurement_acquisition or get_procurement_acquisition()
        self._workspace_core = workspace_core
        self._procurement_files = procurement_files or ProcurementFileService(acquisition)
        self._procurement_documents = procurement_documents or ProcurementDocumentService()
        self._selected_max_candidates = selected_max_candidates
        self._selected_max_document_bytes = selected_max_document_bytes
        self._selected_max_package_bytes = selected_max_package_bytes
        self._prepared_dir = Path(prepared_dir) if prepared_dir else Path(tempfile.gettempdir()) / "inteligencia-licitacoes-selected-zips"
        self._prepared_ttl_seconds = prepared_ttl_seconds

    def _candidate_files(self, db: Session, candidate) -> list[dict]:
        numero_controle_pncp = candidate.numero_controle_pncp
        if db.in_transaction():
            db.rollback()
        result = self._procurement_files.list_files(
            db,
            numero_controle_pncp,
            include_related=True,
        )
        # Download routing needs the Procurement-owned internal identity tuple
        # (source_type, source_entity_id, pncp_document_id).  The public file
        # projection intentionally strips those fields and is therefore lossy.
        return [dict(item) for item in result.files]

    @staticmethod
    def _safe_name(value: object, *, fallback: str) -> str:
        text = str(value or fallback)
        return re.sub(r"[^a-zA-Z0-9_.-]", "_", text)

    def _add_files(
        self,
        db: Session,
        archive: zipfile.ZipFile,
        *,
        numero_controle_pncp: str,
        arquivos: list[dict],
        folder: str = "",
    ) -> tuple[int, list[dict]]:
        downloaded = 0
        omissions: list[dict] = []
        for item in arquivos:
            doc_id = (
                item.get("id")
                or item.get("pncp_document_id")
                or item.get("id_documento")
            )
            display_id = str(doc_id or "unknown")
            raw_name = (
                item.get("titulo")
                or item.get("tipo_documento_nome")
                or f"doc_{display_id}.pdf"
            )
            safe_filename = self._safe_name(
                raw_name, fallback=f"doc_{display_id}.pdf"
            )
            started_at = time.time()
            try:
                ref = self._procurement_files.document_ref(
                    numero_controle_pncp, item
                )
            except ValueError as exc:
                omission = self._omission(item, reason=str(exc))
                omissions.append(omission)
                logger.warning(
                    "Omitting PNCP document from ZIP because its internal identity "
                    "could not be resolved: %s",
                    omission,
                )
                continue
            if db.in_transaction():
                db.rollback()
            try:
                file_path = self._procurement_documents.materialize(db, ref)
            except Exception:
                omissions.append(self._omission(item, reason="Falha ao consultar documento no PNCP"))
                logger.warning("Omitting PNCP document from ZIP after acquisition failure")
                continue
            elapsed = time.time() - started_at
            if file_path and os.path.exists(file_path):
                relative_name = f"{display_id}_{safe_filename}"
                archive.write(
                    file_path,
                    arcname=f"{folder}/{relative_name}" if folder else relative_name,
                )
                downloaded += 1
            else:
                omission = self._omission(
                    item,
                    reason="Documento não pôde ser materializado",
                )
                omissions.append(omission)
                logger.warning("Omitting unavailable PNCP document from ZIP: %s", omission)
            if elapsed > 0.05:
                time.sleep(0.4)
        return downloaded, omissions

    def _add_files_bounded(
        self,
        db: Session,
        archive: zipfile.ZipFile,
        *,
        numero_controle_pncp: str,
        arquivos: list[dict],
        byte_budget: int,
    ) -> tuple[int, list[dict], int]:
        downloaded = 0
        omissions: list[dict] = []
        bytes_added = 0
        for item in arquivos:
            doc_id = (
                item.get("id")
                or item.get("pncp_document_id")
                or item.get("id_documento")
            )
            display_id = str(doc_id or "unknown")
            raw_name = (
                item.get("titulo")
                or item.get("tipo_documento_nome")
                or f"doc_{display_id}.pdf"
            )
            safe_filename = self._safe_name(raw_name, fallback=f"doc_{display_id}.pdf")
            remaining = byte_budget - bytes_added
            if remaining <= 0:
                omissions.append(
                    self._omission(
                        item,
                        reason="Limite total de tamanho do pacote selecionado atingido",
                    )
                )
                continue
            try:
                ref = self._procurement_files.document_ref(numero_controle_pncp, item)
            except ValueError as exc:
                omissions.append(self._omission(item, reason=str(exc)))
                continue
            if db.in_transaction():
                db.rollback()
            try:
                file_path = self._procurement_documents.materialize_bounded(
                    db,
                    ref,
                    max_bytes=min(self._selected_max_document_bytes, remaining),
                )
            except DocumentSizeLimitExceeded:
                omissions.append(
                    self._omission(
                        item,
                        reason="Documento excede o limite de tamanho permitido para o pacote selecionado",
                    )
                )
                continue
            except Exception:
                omissions.append(self._omission(item, reason="Falha ao consultar documento no PNCP"))
                logger.warning("Omitting PNCP document from selected ZIP after acquisition failure")
                continue
            if not file_path or not os.path.exists(file_path):
                omissions.append(
                    self._omission(item, reason="Documento não pôde ser materializado")
                )
                continue
            try:
                file_size = os.path.getsize(file_path)
            except OSError:
                omissions.append(
                    self._omission(item, reason="Documento não pôde ser lido para compactação")
                )
                continue
            if file_size > remaining:
                omissions.append(
                    self._omission(
                        item,
                        reason="Limite total de tamanho do pacote selecionado atingido",
                    )
                )
                continue
            archive.write(file_path, arcname=f"{display_id}_{safe_filename}")
            downloaded += 1
            bytes_added += file_size
        return downloaded, omissions, bytes_added

    @staticmethod
    def _omission(item: dict, *, reason: str) -> dict:
        return {
            "id": item.get("id"),
            "name": item.get("titulo") or item.get("nomeArquivo") or item.get("name"),
            "source_type": item.get("source_type") or item.get("source"),
            "source_entity_id": item.get("source_entity_id"),
            "pncp_document_id": item.get("pncp_document_id"),
            "reason": reason,
        }

    @staticmethod
    def _write_omissions(archive: zipfile.ZipFile, omissions: list[dict]) -> None:
        if not omissions:
            return
        archive.writestr(
            "omitted_files.json",
            json.dumps(
                {"omitted_files": omissions},
                ensure_ascii=False,
                indent=2,
            ),
        )

    def download_all_files_zip(
        self,
        db: Session,
        workspace_id: str,
        *,
        max_candidates: int = 50,
    ) -> Optional[tuple[bytes, str]]:
        if self._workspace_core.get_workspace(db, workspace_id) is None:
            return None
        candidates = self._workspace_core.get_candidates(
            db, workspace_id, limit=max_candidates
        )
        if not candidates:
            return None

        buffer = io.BytesIO()
        downloaded = 0
        omissions: list[dict] = []
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, candidate in enumerate(candidates, start=1):
                candidate_ncp = candidate.numero_controle_pncp
                arquivos = self._candidate_files(db, candidate)
                if not arquivos:
                    continue
                safe_pncp = self._safe_name(
                    candidate_ncp, fallback=str(candidate.id)
                )
                added, candidate_omissions = self._add_files(
                    db,
                    archive,
                    numero_controle_pncp=candidate_ncp,
                    arquivos=arquivos,
                    folder=f"cand_{index}_{safe_pncp}",
                )
                downloaded += added
                omissions.extend(
                    {
                        **item,
                        "candidate_id": candidate.id,
                        "numero_controle_pncp": candidate_ncp,
                    }
                    for item in candidate_omissions
                )
            self._write_omissions(archive, omissions)
        if downloaded == 0 and not omissions:
            return None
        buffer.seek(0)
        return buffer.getvalue(), f"workspace_{workspace_id[:8]}_arquivos.zip"

    def download_candidate_files_zip(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[tuple[bytes, str]]:
        candidate = self._workspace_core.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return None
        numero_controle_pncp = candidate.numero_controle_pncp
        arquivos = self._candidate_files(db, candidate)
        if not arquivos:
            return None
        safe_pncp = self._safe_name(numero_controle_pncp, fallback=str(candidate_id))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            downloaded, omissions = self._add_files(
                db,
                archive,
                numero_controle_pncp=numero_controle_pncp,
                arquivos=arquivos,
            )
            self._write_omissions(archive, omissions)
        if downloaded == 0 and not omissions:
            return None
        buffer.seek(0)
        return buffer.getvalue(), f"contratacao_{safe_pncp}_arquivos.zip"

    def _cleanup_stale_prepared(self) -> None:
        if not self._prepared_dir.exists():
            return
        cutoff = time.time() - self._prepared_ttl_seconds
        for path in self._prepared_dir.glob("selected-*.zip"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:
                continue

    def _prepared_selected_path(self, workspace_id: str, token: str) -> Path | None:
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            return None
        safe_workspace = self._safe_name(workspace_id, fallback="workspace")
        return self._prepared_dir / f"selected-{safe_workspace}-{token}.zip"

    def prepare_selected_files_zip(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: list[int],
    ) -> Optional[tuple[str, str]]:
        if self._workspace_core.get_workspace(db, workspace_id) is None:
            return None
        unique_ids = list(dict.fromkeys(candidate_ids))
        if not unique_ids:
            return None
        if len(unique_ids) > self._selected_max_candidates:
            raise SelectedZipLimitExceeded(
                f"Selecione no máximo {self._selected_max_candidates} contratações por pacote."
            )

        self._cleanup_stale_prepared()
        self._prepared_dir.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex
        outer_path = self._prepared_selected_path(workspace_id, token)
        assert outer_path is not None
        packaged = 0
        source_bytes = 0
        try:
            with zipfile.ZipFile(outer_path, "w", zipfile.ZIP_STORED) as outer_archive:
                for candidate_id in unique_ids:
                    candidate = self._workspace_core.get_candidate(db, workspace_id, candidate_id)
                    if candidate is None:
                        continue
                    numero_controle_pncp = candidate.numero_controle_pncp
                    arquivos = self._candidate_files(db, candidate)
                    if not arquivos:
                        continue

                    inner_tmp = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".zip",
                        dir=self._prepared_dir,
                    )
                    inner_path = Path(inner_tmp.name)
                    inner_tmp.close()
                    try:
                        with zipfile.ZipFile(inner_path, "w", zipfile.ZIP_DEFLATED) as candidate_archive:
                            downloaded, omissions, added_bytes = self._add_files_bounded(
                                db,
                                candidate_archive,
                                numero_controle_pncp=numero_controle_pncp,
                                arquivos=arquivos,
                                byte_budget=self._selected_max_package_bytes - source_bytes,
                            )
                            self._write_omissions(candidate_archive, omissions)
                        if downloaded == 0 and not omissions:
                            continue
                        source_bytes += added_bytes
                        inner_size = inner_path.stat().st_size
                        if outer_path.exists() and outer_path.stat().st_size + inner_size > self._selected_max_package_bytes:
                            raise SelectedZipLimitExceeded(
                                "O pacote das contratações selecionadas excede o limite de tamanho permitido."
                            )
                        safe_pncp = self._safe_name(
                            numero_controle_pncp,
                            fallback=str(candidate_id),
                        )
                        outer_archive.write(
                            inner_path,
                            arcname=f"{candidate_id}_contratacao_{safe_pncp}_arquivos.zip",
                        )
                        packaged += 1
                    finally:
                        inner_path.unlink(missing_ok=True)

            if packaged == 0:
                outer_path.unlink(missing_ok=True)
                return None
            if outer_path.stat().st_size > self._selected_max_package_bytes:
                outer_path.unlink(missing_ok=True)
                raise SelectedZipLimitExceeded(
                    "O pacote das contratações selecionadas excede o limite de tamanho permitido."
                )
            return token, f"workspace_{workspace_id[:8]}_contratacoes_selecionadas.zip"
        except Exception:
            outer_path.unlink(missing_ok=True)
            raise

    def resolve_prepared_selected_zip(self, workspace_id: str, token: str) -> Optional[str]:
        self._cleanup_stale_prepared()
        path = self._prepared_selected_path(workspace_id, token)
        if path is None or not path.exists():
            return None
        try:
            if path.stat().st_mtime < time.time() - self._prepared_ttl_seconds:
                path.unlink(missing_ok=True)
                return None
        except OSError:
            return None
        return str(path)
