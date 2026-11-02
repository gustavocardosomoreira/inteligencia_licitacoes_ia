"""Workspace-scoped document ZIP assembly behind Procurement interfaces."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import time
import zipfile
from typing import Optional

from sqlalchemy.orm import Session

from app.procurement import (
    ProcurementAcquisition,
    ProcurementDocumentService,
    ProcurementFileService,
    get_procurement_acquisition,
)
from app.workspace_core.service import WorkspaceCoreService


logger = logging.getLogger(__name__)


class WorkspaceDocumentDownloadService:
    """Materialize candidate documents and package them without owning research policy."""

    def __init__(
        self,
        *,
        workspace_core: WorkspaceCoreService,
        procurement_acquisition: ProcurementAcquisition | None = None,
        procurement_files: ProcurementFileService | None = None,
        procurement_documents: ProcurementDocumentService | None = None,
    ) -> None:
        acquisition = procurement_acquisition or get_procurement_acquisition()
        self._workspace_core = workspace_core
        self._procurement_files = procurement_files or ProcurementFileService(acquisition)
        self._procurement_documents = procurement_documents or ProcurementDocumentService()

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
