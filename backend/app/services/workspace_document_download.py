"""Workspace-scoped document ZIP assembly behind Procurement interfaces."""

from __future__ import annotations

import io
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
from app.services.candidate_detail import CandidateDetailService
from app.workspace_core.service import WorkspaceCoreService


class WorkspaceDocumentDownloadService:
    """Materialize candidate documents and package them without owning research policy."""

    def __init__(
        self,
        *,
        workspace_core: WorkspaceCoreService,
        procurement_acquisition: ProcurementAcquisition | None = None,
        procurement_files: ProcurementFileService | None = None,
        procurement_documents: ProcurementDocumentService | None = None,
        candidate_detail: CandidateDetailService | None = None,
    ) -> None:
        acquisition = procurement_acquisition or get_procurement_acquisition()
        self._workspace_core = workspace_core
        self._candidate_detail = candidate_detail or CandidateDetailService(
            procurement=acquisition
        )
        self._procurement_files = procurement_files or ProcurementFileService(acquisition)
        self._procurement_documents = procurement_documents or ProcurementDocumentService()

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
    ) -> int:
        downloaded = 0
        for item in arquivos:
            doc_id = item.get("id") or item.get("id_documento")
            if not doc_id:
                continue
            raw_name = (
                item.get("titulo")
                or item.get("tipo_documento_nome")
                or f"doc_{doc_id}.pdf"
            )
            safe_filename = self._safe_name(raw_name, fallback=f"doc_{doc_id}.pdf")
            started_at = time.time()
            try:
                ref = self._procurement_files.resolve_document_ref(
                    numero_controle_pncp, arquivos, doc_id
                )
            except ValueError:
                continue
            file_path = self._procurement_documents.materialize(db, ref)
            elapsed = time.time() - started_at
            if file_path and os.path.exists(file_path):
                relative_name = f"{doc_id}_{safe_filename}"
                archive.write(
                    file_path,
                    arcname=f"{folder}/{relative_name}" if folder else relative_name,
                )
                downloaded += 1
            if elapsed > 0.05:
                time.sleep(0.4)
        return downloaded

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
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, candidate in enumerate(candidates, start=1):
                detail = self._candidate_detail.get_candidate_detail(
                    db, workspace_id, candidate.id, fetch_files=True
                )
                arquivos = detail.get("arquivos", []) if detail else []
                if not arquivos:
                    continue
                safe_pncp = self._safe_name(
                    candidate.numero_controle_pncp, fallback=str(candidate.id)
                )
                downloaded += self._add_files(
                    db,
                    archive,
                    numero_controle_pncp=candidate.numero_controle_pncp,
                    arquivos=arquivos,
                    folder=f"cand_{index}_{safe_pncp}",
                )
        if downloaded == 0:
            return None
        buffer.seek(0)
        return buffer.getvalue(), f"workspace_{workspace_id[:8]}_arquivos.zip"

    def download_candidate_files_zip(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[tuple[bytes, str]]:
        detail = self._candidate_detail.get_candidate_detail(
            db, workspace_id, candidate_id, fetch_files=True
        )
        if not detail or not detail.get("candidate"):
            return None
        candidate = detail["candidate"]
        arquivos = detail.get("arquivos", [])
        if not arquivos:
            return None
        numero_controle_pncp = candidate["numero_controle_pncp"]
        safe_pncp = self._safe_name(numero_controle_pncp, fallback=str(candidate_id))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            downloaded = self._add_files(
                db,
                archive,
                numero_controle_pncp=numero_controle_pncp,
                arquivos=arquivos,
            )
        if downloaded == 0:
            return None
        buffer.seek(0)
        return buffer.getvalue(), f"contratacao_{safe_pncp}_arquivos.zip"
