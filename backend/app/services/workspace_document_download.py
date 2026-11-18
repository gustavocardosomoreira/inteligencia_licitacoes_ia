"""Workspace-scoped document ZIP assembly behind Procurement interfaces."""

from __future__ import annotations

import io
import os
import re
import tempfile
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
        include_related = bool(candidate.tem_resultado)
        if db.in_transaction():
            db.rollback()
        result = self._procurement_files.list_files(
            db,
            numero_controle_pncp,
            include_related=include_related,
        )
        return result.public_files()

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
        stream_to_disk: bool = False,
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
            if db.in_transaction():
                db.rollback()
            materialize = (
                self._procurement_documents.materialize_streaming
                if stream_to_disk
                else self._procurement_documents.materialize
            )
            file_path = materialize(db, ref)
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
                candidate_ncp = candidate.numero_controle_pncp
                arquivos = self._candidate_files(db, candidate)
                if not arquivos:
                    continue
                safe_pncp = self._safe_name(
                    candidate_ncp, fallback=str(candidate.id)
                )
                downloaded += self._add_files(
                    db,
                    archive,
                    numero_controle_pncp=candidate_ncp,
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

    def download_selected_files_zip(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: list[int],
    ) -> Optional[tuple[str, str]]:
        """Package one candidate ZIP per selection using disk-backed temp files."""
        if self._workspace_core.get_workspace(db, workspace_id) is None:
            return None

        unique_ids = list(dict.fromkeys(candidate_ids))
        if not unique_ids:
            return None

        outer_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
        outer_path = outer_tmp.name
        outer_tmp.close()
        packaged = 0
        try:
            # Candidate archives are already compressed. ZIP_STORED keeps the
            # outer package cheap while archive.write() copies from disk.
            with zipfile.ZipFile(outer_path, "w", zipfile.ZIP_STORED) as outer_archive:
                for candidate_id in unique_ids:
                    candidate = self._workspace_core.get_candidate(
                        db, workspace_id, candidate_id
                    )
                    if candidate is None:
                        continue

                    numero_controle_pncp = candidate.numero_controle_pncp
                    arquivos = self._candidate_files(db, candidate)
                    if not arquivos:
                        continue

                    inner_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
                    inner_path = inner_tmp.name
                    inner_tmp.close()
                    try:
                        with zipfile.ZipFile(
                            inner_path, "w", zipfile.ZIP_DEFLATED
                        ) as candidate_archive:
                            downloaded = self._add_files(
                                db,
                                candidate_archive,
                                numero_controle_pncp=numero_controle_pncp,
                                arquivos=arquivos,
                                stream_to_disk=True,
                            )
                        if downloaded == 0:
                            continue

                        safe_pncp = self._safe_name(
                            numero_controle_pncp, fallback=str(candidate_id)
                        )
                        filename = f"contratacao_{safe_pncp}_arquivos.zip"
                        outer_archive.write(
                            inner_path,
                            arcname=f"{candidate_id}_{filename}",
                        )
                        packaged += 1
                    finally:
                        try:
                            os.unlink(inner_path)
                        except FileNotFoundError:
                            pass

            if packaged == 0:
                os.unlink(outer_path)
                return None
            return (
                outer_path,
                f"workspace_{workspace_id[:8]}_contratacoes_selecionadas.zip",
            )
        except Exception:
            try:
                os.unlink(outer_path)
            except FileNotFoundError:
                pass
            raise
