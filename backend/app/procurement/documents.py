from __future__ import annotations

from datetime import datetime, timezone
import os
import re
import tempfile
from pathlib import Path
from typing import Iterable, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.db.models import CacheArquivo
from app.procurement.identity import DocumentRef
from app.procurement.transport import get_procurement_pncp_client


DEFAULT_DOCUMENT_STORAGE = Path(__file__).resolve().parents[2] / "storage" / "downloads"


class DocumentSizeLimitExceeded(ValueError):
    """Raised when a streamed document exceeds the caller's byte budget."""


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

    def stream(self, ref: DocumentRef, *, chunk_size: int = 64 * 1024):
        streamer = getattr(self._pncp_client, "iterar_arquivo", None)
        if callable(streamer):
            yield from streamer(
                ref.materialization_ncp,
                ref.document_id,
                source_type=ref.source.value,
                url_direta=ref.url,
                chunk_size=chunk_size,
            )
            return
        content = self.download(ref)
        if content:
            yield content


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

    @staticmethod
    def _detected_extension(header: bytes) -> str:
        try:
            from app.services.pdf_extraction import detectar_formato_by_bytes

            formato = detectar_formato_by_bytes(header)
            return f".{formato}" if formato != "desconhecido" else ".pdf"
        except ImportError:
            return ".pdf"

    def _destination(self, ref: DocumentRef, header: bytes) -> tuple[Path, str]:
        safe_pncp = re.sub(r"[^a-zA-Z0-9_-]", "_", ref.materialization_ncp)
        folder = self._storage_dir / safe_pncp
        folder.mkdir(parents=True, exist_ok=True)
        ext = self._detected_extension(header)
        safe_base = (
            re.sub(r"[^a-zA-Z0-9_.-]", "_", ref.name)
            if ref.name
            else f"doc_{ref.document_id}"
        )
        safe_name = safe_base if safe_base.lower().endswith(ext) else f"{safe_base}{ext}"
        return folder / f"{ref.document_id}_{safe_name}", safe_name

    def _record_path(self, db: Session, ref: DocumentRef, path: Path, safe_name: str) -> str:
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
                entry.nome_arquivo = safe_name
                entry.caminho_disco = str(path)
                entry.download_date = datetime.now(timezone.utc)
            local_db.commit()
        finally:
            local_db.close()
        return str(path)

    def persist(self, db: Session, ref: DocumentRef, content: bytes) -> Optional[str]:
        path, safe_name = self._destination(ref, content[:8])
        try:
            path.write_bytes(content)
        except OSError:
            return None
        return self._record_path(db, ref, path, safe_name)

    def persist_stream(
        self,
        db: Session,
        ref: DocumentRef,
        chunks: Iterable[bytes],
        *,
        max_bytes: Optional[int] = None,
    ) -> Optional[str]:
        if max_bytes is not None and max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        staged_path: Optional[Path] = None
        total = 0
        header = bytearray()
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self._storage_dir,
                prefix=".download-",
                delete=False,
            ) as staged:
                staged_path = Path(staged.name)
                for chunk in chunks:
                    if not chunk:
                        continue
                    total += len(chunk)
                    if max_bytes is not None and total > max_bytes:
                        raise DocumentSizeLimitExceeded(
                            f"document exceeds byte limit ({max_bytes})"
                        )
                    if len(header) < 8:
                        header.extend(chunk[: 8 - len(header)])
                    staged.write(chunk)
            if total == 0:
                staged_path.unlink(missing_ok=True)
                return None
            path, safe_name = self._destination(ref, bytes(header))
            os.replace(staged_path, path)
            staged_path = None
            return self._record_path(db, ref, path, safe_name)
        finally:
            if staged_path is not None:
                staged_path.unlink(missing_ok=True)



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

    def materialize_streaming(self, db: Session, ref: DocumentRef) -> Optional[str]:
        """Materialize a remote document to disk without buffering its full body."""
        cached = self._store.cached_path(db, ref)
        if cached:
            return cached

        def remote_chunks():
            chunks = iter(self._transport.stream(ref))
            while True:
                if db.in_transaction():
                    raise RuntimeError(
                        "streaming remote document materialization requires an idle caller transaction"
                    )
                try:
                    yield next(chunks)
                except StopIteration:
                    return

        return self._store.persist_stream(db, ref, remote_chunks())

    def cached_path(self, db: Session, ref: DocumentRef) -> Optional[str]:
        return self._store.cached_path(db, ref)

    def materialize_bounded(
        self,
        db: Session,
        ref: DocumentRef,
        *,
        max_bytes: int,
    ) -> Optional[str]:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        cached = self._store.cached_path(db, ref)
        if cached:
            try:
                cached_size = Path(cached).stat().st_size
            except OSError:
                cached_size = None
            if cached_size is not None and cached_size > max_bytes:
                raise DocumentSizeLimitExceeded(
                    f"cached document exceeds byte limit ({max_bytes})"
                )
            return cached

        def remote_chunks():
            chunks = iter(self._transport.stream(ref))
            while True:
                if db.in_transaction():
                    raise RuntimeError(
                        "bounded remote document materialization requires an idle caller transaction"
                    )
                try:
                    yield next(chunks)
                except StopIteration:
                    return

        return self._store.persist_stream(
            db,
            ref,
            remote_chunks(),
            max_bytes=max_bytes,
        )
