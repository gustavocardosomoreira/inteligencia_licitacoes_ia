from __future__ import annotations

from datetime import datetime, timezone
import os
import re
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.db.models import CacheArquivo
from app.procurement.identity import DocumentRef
from app.procurement.transport import get_procurement_pncp_client


DEFAULT_DOCUMENT_STORAGE = Path(__file__).resolve().parents[2] / "storage" / "downloads"


class PNCPDocumentTransport:
    """Remote-only PNCP document transport."""

    def __init__(self, pncp_client=None):
        self._pncp_client = pncp_client or get_procurement_pncp_client()

    def download(self, ref: DocumentRef) -> Optional[bytes]:
        return self._pncp_client.baixar_arquivo(
            ref.materialization_ncp,
            ref.document_id,
            source_type=ref.source.value,
            url_direta=ref.url,
        )


class ProcurementDocumentStore:
    """Local-only CacheArquivo/filesystem adapter for Procurement documents."""

    def __init__(self, storage_dir: str | os.PathLike[str] | None = None):
        self._storage_dir = Path(storage_dir) if storage_dir else DEFAULT_DOCUMENT_STORAGE

    @staticmethod
    def _session(db: Session):
        return sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())()

    def cached_path(self, db: Session, ref: DocumentRef) -> Optional[str]:
        local_db = self._session(db)
        try:
            entry = (
                local_db.query(CacheArquivo)
                .filter(
                    CacheArquivo.numero_controle_pncp == ref.materialization_ncp,
                    CacheArquivo.id_documento == ref.document_id,
                )
                .first()
            )
            path = entry.caminho_disco if entry else None
        finally:
            local_db.close()
        return path if path and os.path.exists(path) else None

    def persist(self, db: Session, ref: DocumentRef, content: bytes) -> Optional[str]:
        safe_pncp = re.sub(r"[^a-zA-Z0-9_-]", "_", ref.materialization_ncp)
        folder = self._storage_dir / safe_pncp
        folder.mkdir(parents=True, exist_ok=True)

        try:
            from app.services.pdf_extraction import detectar_formato_by_bytes

            formato = detectar_formato_by_bytes(content)
            ext = f".{formato}" if formato != "desconhecido" else ".pdf"
        except ImportError:
            ext = ".pdf"

        safe_base = (
            re.sub(r"[^a-zA-Z0-9_.-]", "_", ref.name)
            if ref.name
            else f"doc_{ref.document_id}"
        )
        safe_name = safe_base if safe_base.lower().endswith(ext) else f"{safe_base}{ext}"
        path = folder / f"{ref.document_id}_{safe_name}"
        try:
            path.write_bytes(content)
        except OSError:
            return None

        local_db = self._session(db)
        try:
            entry = (
                local_db.query(CacheArquivo)
                .filter(
                    CacheArquivo.numero_controle_pncp == ref.materialization_ncp,
                    CacheArquivo.id_documento == ref.document_id,
                )
                .first()
            )
            if entry is None:
                entry = CacheArquivo(
                    numero_controle_pncp=ref.materialization_ncp,
                    id_documento=ref.document_id,
                    nome_arquivo=safe_name,
                    caminho_disco=str(path),
                    download_date=datetime.now(timezone.utc),
                )
                local_db.add(entry)
            else:
                entry.caminho_disco = str(path)
                entry.download_date = datetime.now(timezone.utc)
            local_db.commit()
        finally:
            local_db.close()
        return str(path)



class ProcurementDocumentService:
    """Coordinate document cache lookup, remote download and local persistence."""

    def __init__(
        self,
        transport: PNCPDocumentTransport | None = None,
        store: ProcurementDocumentStore | None = None,
    ):
        self._transport = transport or PNCPDocumentTransport()
        self._store = store or ProcurementDocumentStore()

    def materialize(self, db: Session, ref: DocumentRef) -> Optional[str]:
        cached = self._store.cached_path(db, ref)
        if cached:
            return cached
        content = self._transport.download(ref)
        if not content:
            return None
        return self._store.persist(db, ref, content)
