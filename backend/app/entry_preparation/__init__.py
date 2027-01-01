from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import hmac
import json
import os
import re
import secrets
import shutil
import tempfile
from threading import RLock
from typing import Any, Literal
import zipfile

PreparationMode = Literal["pesquisa_precos", "benchmarking"]


def detectar_formato(*args, **kwargs):
    """Compatibility seam that loads document extraction only on first real use."""
    from app.services.pdf_extraction import detectar_formato as _detectar_formato

    return _detectar_formato(*args, **kwargs)


def extrair_de_arquivo(*args, **kwargs):
    """Compatibility seam that loads document extraction only on first real use."""
    from app.services.pdf_extraction import extrair_de_arquivo as _extrair_de_arquivo

    return _extrair_de_arquivo(*args, **kwargs)

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_SESSION_BYTES = 100 * 1024 * 1024
MAX_SESSION_FILES = 20
DOCUMENT_CONTEXT_CHARS = 100_000
PREPARATION_IDLE_TTL_SECONDS = 2 * 60 * 60
_PREPARATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32}$")


class PreparationNotFound(LookupError):
    pass


class PreparationAccessDenied(PermissionError):
    pass


class PreparationExpired(LookupError):
    pass


class PreparationUploadLimitError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class PreparationUnsupportedFormat(ValueError):
    pass


class PreparationSourceNotFound(LookupError):
    pass


class PreparationSourceNotFailed(ValueError):
    pass


@dataclass
class PreparationSource:
    source_id: str
    name: str
    sha256: str
    type: str
    state: str
    size_bytes: int
    path: Path
    extraction: dict[str, Any] = field(default_factory=dict)
    context: str = ""
    coverage: dict[str, Any] | None = None
    warning: str | None = None
    error: str | None = None
    role: str = "document"
    reviewed_items: list[dict[str, Any]] | None = None

    def public_snapshot(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "name": self.name,
            "sha256": self.sha256,
            "type": self.type,
            "state": self.state,
            "size_bytes": self.size_bytes,
            "coverage": self.coverage,
            "warning": self.warning,
            "error": self.error,
            "role": self.role,
        }


@dataclass
class EntryPreparation:
    preparation_id: str
    token_hash: str
    mode: PreparationMode
    text: str
    root_dir: Path
    version: int = 1
    state: str = "ready"
    sources: list[PreparationSource] = field(default_factory=list)
    proposal: dict[str, Any] | None = None
    _retained_proposal: dict[str, Any] | None = field(default=None, repr=False)
    proposal_confirmable: bool = True
    terms_need_review: bool = False
    sdk_conversation_id: str | None = None
    table_required: bool = False
    active_task: Any | None = field(default=None, repr=False)
    mutation_lock: Any = field(default_factory=RLock, repr=False, compare=False)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def public_snapshot(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "preparation_id": self.preparation_id,
            "modo_operacao": self.mode,
            "texto": self.text,
            "version": self.version,
            "state": self.state,
            "sources": [source.public_snapshot() for source in self.sources],
            "proposal": self.public_proposal(),
            "proposal_confirmable": self.proposal is not None and self.proposal_confirmable,
            "terms_need_review": self.terms_need_review,
            "table_required": self.table_required,
        }

    @property
    def review_context(self) -> dict[str, Any] | None:
        # A changed input invalidates the public proposal, not its reviewed context.
        return self.proposal if self.proposal is not None else self._retained_proposal

    def set_review_context(self, proposal: dict[str, Any] | None, *, visible: bool) -> None:
        # One proposal in either slot; no collection of prior versions.
        self.proposal = proposal if visible else None
        self._retained_proposal = None if visible else proposal

    @property
    def item_table(self) -> PreparationSource | None:
        return next((source for source in self.sources if source.role == "items"), None)

    @property
    def table_items(self) -> list[dict[str, Any]]:
        table = self.item_table
        if table is None:
            return []
        if self.proposal is not None:
            return self.proposal["itens"]
        if table.reviewed_items is not None:
            return table.reviewed_items
        return table.extraction["items"]

    def public_proposal(self) -> dict[str, Any] | None:
        if self.proposal is None:
            return None
        return {**self.proposal, "version": self.version}


class EntryPreparationStore:
    """Process-local owner for volatile pre-Workspace preparations."""

    def __init__(
        self,
        *,
        root_dir: Path | None = None,
        max_file_bytes: int = MAX_FILE_BYTES,
        max_session_bytes: int = MAX_SESSION_BYTES,
        max_session_files: int = MAX_SESSION_FILES,
        idle_ttl_seconds: float = PREPARATION_IDLE_TTL_SECONDS,
    ) -> None:
        self._root = root_dir or Path(tempfile.mkdtemp(prefix="entry-preparations-"))
        self._root.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, EntryPreparation] = {}
        self._expired_ids: set[str] = set()
        self._max_file_bytes = max_file_bytes
        self._max_session_bytes = max_session_bytes
        self._max_session_files = max_session_files
        self._idle_ttl_seconds = idle_ttl_seconds

    @staticmethod
    def _token_hash(token: str) -> str:
        return sha256(token.encode("utf-8")).hexdigest()

    def create(self, *, mode: PreparationMode, text: str) -> tuple[EntryPreparation, str]:
        self._root.mkdir(parents=True, exist_ok=True)
        preparation_id = secrets.token_urlsafe(24)
        token = secrets.token_urlsafe(32)
        session_dir = self._root / preparation_id
        session_dir.mkdir(parents=True, exist_ok=False)
        preparation = EntryPreparation(
            preparation_id=preparation_id,
            token_hash=self._token_hash(token),
            mode=mode,
            text=text,
            root_dir=session_dir,
        )
        self._sessions[preparation_id] = preparation
        return preparation, token

    def get(self, preparation_id: str, token: str) -> EntryPreparation:
        preparation = self._sessions.get(preparation_id)
        if preparation is None:
            if (
                preparation_id in self._expired_ids
                or _PREPARATION_ID_PATTERN.fullmatch(preparation_id)
            ):
                raise PreparationExpired(preparation_id)
            raise PreparationNotFound(preparation_id)
        if not hmac.compare_digest(preparation.token_hash, self._token_hash(token)):
            raise PreparationAccessDenied(preparation_id)
        now = datetime.now(timezone.utc)
        idle_seconds = (now - preparation.updated_at).total_seconds()
        if preparation.state != "running" and idle_seconds >= self._idle_ttl_seconds:
            self._sessions.pop(preparation_id, None)
            self._expired_ids.add(preparation_id)
            shutil.rmtree(preparation.root_dir, ignore_errors=True)
            raise PreparationExpired(preparation_id)
        preparation.updated_at = now
        return preparation

    def discard(self, preparation_id: str) -> bool:
        preparation = self._sessions.pop(preparation_id, None)
        if preparation is None:
            return False
        shutil.rmtree(preparation.root_dir, ignore_errors=True)
        return True

    def abandon(self, preparation: EntryPreparation) -> bool:
        current = self._sessions.get(preparation.preparation_id)
        if current is not preparation:
            return False
        self._sessions.pop(preparation.preparation_id, None)
        was_running = preparation.state == "running"
        preparation.state = "discarded"
        preparation.updated_at = datetime.now(timezone.utc)
        if not was_running:
            self.cleanup(preparation)
        return was_running

    @staticmethod
    def cleanup(preparation: EntryPreparation) -> None:
        shutil.rmtree(preparation.root_dir, ignore_errors=True)

    @staticmethod
    def update(
        preparation: EntryPreparation,
        *,
        mode: PreparationMode | None = None,
        text: str | None = None,
    ) -> bool:
        changed = False
        mode_changed = mode is not None and mode != preparation.mode
        if mode is not None and mode_changed:
            preparation.mode = mode
            changed = True
        text_changed = text is not None and text != preparation.text
        if text is not None and text_changed:
            preparation.text = text
            changed = True
        if changed:
            # Input changes do not resolve a pending table requirement. Only
            # successful import or publication after re-evaluation can do that.
            context = preparation.review_context
            if context is not None:
                if mode_changed:
                    context = {**context, "modo_operacao": preparation.mode}
                preparation.set_review_context(
                    context, visible=not text_changed and preparation.proposal is not None,
                )
            if text_changed or preparation.proposal is None:
                preparation.proposal_confirmable = False
                preparation.terms_need_review = False
            preparation.version += 1
            preparation.updated_at = datetime.now(timezone.utc)
        return changed

    @staticmethod
    def _proposal_references_source(proposal: dict[str, Any] | None, source_id: str) -> bool:
        if proposal is None:
            return False
        return source_id in proposal.get("fontes", []) or any(
            source_id in item.get("source_refs", [])
            or (isinstance(item.get("base_oficial"), dict)
                and item["base_oficial"].get("source_ref") == source_id)
            for item in proposal.get("itens", [])
        )

    @staticmethod
    def _remove_item_source_refs(items: list[dict[str, Any]], source_id: str) -> None:
        for item in items:
            item["source_refs"] = [ref for ref in item.get("source_refs", []) if ref != source_id]
            basis = item.get("base_oficial")
            if isinstance(basis, dict) and basis.get("source_ref") == source_id:
                item.update(base_oficial=None, confirmacao_excepcional=False, incluir_na_pesquisa=False)

    def remove_source(
        self,
        preparation: EntryPreparation,
        source_id: str,
    ) -> PreparationSource:
        source = next(
            (item for item in preparation.sources if item.source_id == source_id),
            None,
        )
        if source is None:
            raise PreparationSourceNotFound(source_id)
        preparation.sources.remove(source)
        try:
            os.unlink(source.path)
        except FileNotFoundError:
            pass
        context = preparation.review_context
        table_removed = source.role == "items"
        if context is not None and (table_removed or self._proposal_references_source(context, source_id)):
            proposal = deepcopy(context)
            proposal["fontes"] = [ref for ref in proposal.get("fontes", []) if ref != source_id]
            if table_removed:
                proposal["itens"] = [
                    item for item in proposal.get("itens", [])
                    if source_id not in item.get("source_refs", [])
                ]
            self._remove_item_source_refs(proposal.get("itens", []), source_id)
            from app.entry_preparation.proposal import search_basis

            preparation.terms_need_review = (
                preparation.terms_need_review or search_basis(context) != search_basis(proposal)
            )
            preparation.set_review_context(
                proposal, visible=not table_removed and preparation.proposal is not None,
            )
            preparation.proposal_confirmable = False
        table = preparation.item_table
        if table is not None and table.reviewed_items is not None:
            reviewed = deepcopy(preparation.table_items)
            self._remove_item_source_refs(reviewed, source_id)
            table.reviewed_items = reviewed
        preparation.version += 1
        preparation.updated_at = datetime.now(timezone.utc)
        return source

    def retry_source(
        self,
        preparation: EntryPreparation,
        source_id: str,
    ) -> PreparationSource:
        source = next(
            (item for item in preparation.sources if item.source_id == source_id),
            None,
        )
        if source is None:
            raise PreparationSourceNotFound(source_id)
        if source.state != "failed":
            raise PreparationSourceNotFailed(source_id)

        became_ready = False
        try:
            extraction = extrair_de_arquivo(str(source.path))
            text = str(extraction.get("texto") or "").strip()
            context, coverage, warning = self._document_binding(extraction, source.name)
            source.extraction = extraction
            source.context = context if text else ""
            source.coverage = coverage
            source.warning = warning
            if text:
                source.state = "ready"
                source.error = None
                became_ready = True
            else:
                source.state = "failed"
                source.error = "Nenhum texto útil pôde ser extraído desta fonte."
        except Exception:
            source.state = "failed"
            source.context = ""
            source.error = "Não foi possível reprocessar esta fonte."

        if became_ready:
            preparation.proposal_confirmable = False
        preparation.version += 1
        preparation.updated_at = datetime.now(timezone.utc)
        return source

    @staticmethod
    def _safe_name(filename: str | None) -> str:
        normalized = (filename or "arquivo").replace("\\", "/")
        name = normalized.rsplit("/", 1)[-1].strip().replace("\x00", "")
        return name or "arquivo"

    @staticmethod
    def _is_ooxml(path: Path, file_format: str) -> bool:
        if file_format != "zip":
            return False
        try:
            with zipfile.ZipFile(path, "r") as archive:
                names = {name.replace("\\", "/") for name in archive.namelist()}
        except (OSError, zipfile.BadZipFile):
            return False
        return (
            "[Content_Types].xml" in names
            and any(
                name.startswith(("word/", "xl/", "ppt/"))
                for name in names
            )
        )

    @staticmethod
    def _document_binding(
        extraction: dict[str, Any],
        source_name: str,
    ) -> tuple[str, dict[str, Any], str | None]:
        # Reuse the exact selection/coverage helpers already used by
        # ler_documento(full_context); the preparation adds no reader policy.
        from app.services.document_context import (
            _coverage_summary,
            _document_coverage,
            _document_pages,
            _select_document_passages,
        )

        pages = _document_pages(extraction, source_name)
        selected, pending, context = _select_document_passages(
            pages,
            DOCUMENT_CONTEXT_CHARS,
        )
        coverage = _document_coverage(
            extraction,
            pages,
            selected,
            pending,
            context,
            DOCUMENT_CONTEXT_CHARS,
        )
        warning = None if coverage["completa"] else _coverage_summary(coverage)
        return context, coverage, warning

    def add_file(
        self,
        preparation: EntryPreparation,
        *,
        filename: str | None,
        fileobj: Any,
        role: str = "document",
    ) -> PreparationSource:
        previous_tables = [source for source in preparation.sources if source.role == "items"] if role == "items" else []
        retained_sources = [source for source in preparation.sources if source not in previous_tables]
        if len(retained_sources) >= self._max_session_files:
            raise PreparationUploadLimitError(
                "too_many_files",
                f"A preparação aceita no máximo {self._max_session_files} arquivos.",
            )

        existing_bytes = sum(source.size_bytes for source in retained_sources)
        source_id = secrets.token_urlsafe(18)
        path = preparation.root_dir / f"{source_id}.upload"
        digest = sha256()
        size = 0
        try:
            with path.open("xb") as destination:
                while True:
                    chunk = fileobj.read(64 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > self._max_file_bytes:
                        raise PreparationUploadLimitError(
                            "file_too_large",
                            "O arquivo excede o limite permitido para esta preparação.",
                        )
                    if existing_bytes + size > self._max_session_bytes:
                        raise PreparationUploadLimitError(
                            "session_too_large",
                            "A preparação excede o limite total de armazenamento.",
                        )
                    digest.update(chunk)
                    destination.write(chunk)

            if role == "items":
                from app.entry_preparation.item_table import read_item_table

                extraction = read_item_table(path, self._safe_name(filename))
                for index, item in enumerate(extraction["items"]):
                    item.update(item_key=f"{source_id}-{index + 1}", source_refs=[source_id],
                                base_oficial=None, confirmacao_excepcional=False)
                source = PreparationSource(
                    source_id=source_id, name=self._safe_name(filename), sha256=digest.hexdigest(),
                    type=Path(filename or "").suffix.lower().lstrip("."), role="items",
                    state="ready", size_bytes=size, path=path, extraction=extraction,
                    context=json.dumps(extraction["items"], ensure_ascii=False),
                )
                # Parse and validate the replacement before removing the previous table.
                for previous in previous_tables:
                    preparation.sources.remove(previous)
                    try:
                        previous.path.unlink(missing_ok=True)
                    except OSError:
                        # A locked temporary file is reclaimed when the preparation
                        # is discarded; it must not undo an already validated import.
                        pass
                preparation.sources.append(source)
                context = preparation.review_context
                if context is not None:
                    from app.entry_preparation.proposal import search_basis

                    old_ids = {previous.source_id for previous in previous_tables}
                    updated = {
                        **context,
                        "itens": deepcopy(extraction["items"]),
                        "fontes": list(dict.fromkeys([
                            *(ref for ref in context.get("fontes", []) if ref not in old_ids),
                            source_id,
                        ])),
                    }
                    preparation.terms_need_review = (
                        preparation.terms_need_review or search_basis(context) != search_basis(updated)
                    )
                    preparation.set_review_context(updated, visible=preparation.proposal is not None)
                preparation.proposal_confirmable = False
                preparation.table_required = False
                preparation.version += 1
                preparation.updated_at = datetime.now(timezone.utc)
                return source

            file_format = detectar_formato(str(path))
            if file_format == "desconhecido" or self._is_ooxml(path, file_format):
                raise PreparationUnsupportedFormat(
                    "Formato não suportado. Converta o documento para PDF "
                    "ou envie um container ZIP/RAR/7z com PDFs."
                )

            extraction = extrair_de_arquivo(str(path))
            text = str(extraction.get("texto") or "").strip()
            context, coverage, warning = self._document_binding(
                extraction,
                self._safe_name(filename),
            )
            if not text:
                source = PreparationSource(
                    source_id=source_id,
                    name=self._safe_name(filename),
                    sha256=digest.hexdigest(),
                    type=file_format,
                    state="failed",
                    size_bytes=size,
                    path=path,
                    extraction=extraction,
                    coverage=coverage,
                    warning=warning,
                    error="Nenhum texto útil pôde ser extraído desta fonte.",
                )
            else:
                source = PreparationSource(
                    source_id=source_id,
                    name=self._safe_name(filename),
                    sha256=digest.hexdigest(),
                    type=file_format,
                    state="ready",
                    size_bytes=size,
                    path=path,
                    extraction=extraction,
                    context=context,
                    coverage=coverage,
                    warning=warning,
                )
            preparation.sources.append(source)
            if source.state == "ready":
                preparation.proposal_confirmable = False
            preparation.version += 1
            preparation.updated_at = datetime.now(timezone.utc)
            return source
        except Exception:
            if path.exists() and not any(source.path == path for source in preparation.sources):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            raise

    def add_files(
        self,
        preparation: EntryPreparation,
        *,
        files: list[tuple[str | None, Any]],
        role: str = "document",
    ) -> list[PreparationSource]:
        if role == "items":
            if len(files) != 1:
                from app.entry_preparation.item_table import ItemTableError
                raise ItemTableError("Envie uma única tabela de itens por vez.")
            filename, fileobj = files[0]
            return [self.add_file(preparation, filename=filename, fileobj=fileobj, role=role)]
        source_count = len(preparation.sources)
        version = preparation.version
        proposal = preparation.proposal
        proposal_confirmable = preparation.proposal_confirmable
        updated_at = preparation.updated_at
        try:
            return [
                self.add_file(
                    preparation,
                    filename=filename,
                    fileobj=fileobj,
                )
                for filename, fileobj in files
            ]
        except Exception:
            added_sources = preparation.sources[source_count:]
            for source in added_sources:
                try:
                    os.unlink(source.path)
                except OSError:
                    pass
            del preparation.sources[source_count:]
            preparation.version = version
            preparation.proposal = proposal
            preparation.proposal_confirmable = proposal_confirmable
            preparation.updated_at = updated_at
            raise

    def close(self) -> None:
        self._sessions.clear()
        self._expired_ids.clear()
        shutil.rmtree(self._root, ignore_errors=True)


entry_preparation_store = EntryPreparationStore()


__all__ = [
    "EntryPreparation",
    "EntryPreparationStore",
    "MAX_FILE_BYTES",
    "MAX_SESSION_BYTES",
    "MAX_SESSION_FILES",
    "PREPARATION_IDLE_TTL_SECONDS",
    "PreparationAccessDenied",
    "PreparationExpired",
    "PreparationMode",
    "PreparationNotFound",
    "PreparationSource",
    "PreparationSourceNotFailed",
    "PreparationSourceNotFound",
    "PreparationUnsupportedFormat",
    "PreparationUploadLimitError",
    "entry_preparation_store",
]
