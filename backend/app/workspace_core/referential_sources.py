"""Workspace-owned access to immutable, confirmed referential sources."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
from typing import Any

from sqlalchemy.orm import Session

from app.db.workspace_models import EntryConfirmationReceipt, ResearchReferentialRevision, Workspace
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext
from app.services.agy_storage import _configured_sdk_storage_root

LEGACY_ENTRY_REFERENCE_STORAGE_ROOT = Path(__file__).resolve().parents[2] / "storage" / "entry-references"
ENTRY_REFERENCE_STORAGE_ROOT = _configured_sdk_storage_root().parent / "entry-references"


class ReferentialSourceError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ReferentialSourceNotFound(ReferentialSourceError, LookupError):
    pass


class EntryReferenceService:
    """Read the durable entry base and only source files named by its manifest."""

    def __init__(self, *, storage_root: Path | None = None) -> None:
        self._storage_root = storage_root or ENTRY_REFERENCE_STORAGE_ROOT
        self._legacy_root = LEGACY_ENTRY_REFERENCE_STORAGE_ROOT if storage_root is None or Path(storage_root) == ENTRY_REFERENCE_STORAGE_ROOT else None

    @staticmethod
    def _receipt(db: Session, workspace_id: str) -> EntryConfirmationReceipt:
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter_by(workspace_id=workspace_id)
            .first()
        )
        if receipt is None:
            raise LookupError("Base de entrada não encontrada para este Workspace.")
        return receipt

    def projection(self, db: Session, workspace_id: str, revision_id: str | None = None) -> dict[str, Any]:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise LookupError("Workspace não encontrado.")
        explicit_revision = revision_id is not None
        if not explicit_revision:
            receipt = self._receipt(db, workspace_id)
            revision_id = workspace.active_referential_revision or receipt.referential_revision
        revision = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=revision_id)
            .first()
        )
        if revision is None:
            raise LookupError("Revisão não encontrada para este Workspace." if explicit_revision
                              else "Referencial ativo não encontrado para este Workspace.")
        try:
            criteria = json.loads(revision.criterios_json)
            entry_reference = criteria.get("entry_reference")
            if explicit_revision and entry_reference is None:
                raise LookupError("Esta revisão não possui uma base de entrada estruturada.")
            sources_unavailable = False
            try:
                manifest = self.revision_sources(db, workspace_id, revision_id)[1]
            except ReferentialSourceError as exc:
                if not explicit_revision or exc.code != "source_revision_unavailable":
                    raise
                # Historical data remains readable without attributing any unverified source.
                manifest, sources_unavailable = [], True
        except (AttributeError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Base de entrada persistida inválida.") from exc
        if not isinstance(entry_reference, dict) or not isinstance(manifest, list):
            raise ValueError("Base de entrada persistida inválida.")
        return {
            "schema_version": 1,
            "workspace_id": workspace_id,
            "referential_revision": revision.revision_id,
            "descricao_necessidade": revision.descricao_necessidade,
            "objeto": criteria.get("objeto") or revision.descricao_necessidade,
            "sinonimos_tecnicos": criteria.get("sinonimos_tecnicos") or [],
            "lacunas": criteria.get("lacunas") or [],
            "entry_reference": entry_reference,
            "sources": manifest,
            "sources_unavailable": sources_unavailable,
        }

    def source_file(
        self,
        db: Session,
        workspace_id: str,
        source_id: str,
        *,
        referential_revision: str | None = None,
    ) -> tuple[Path, dict[str, Any]]:
        _, manifest = self.revision_sources(db, workspace_id, referential_revision)
        entry = next(
            (
                item
                for item in manifest
                if isinstance(item, dict) and item.get("source_id") == source_id
            ),
            None,
        )
        if entry is None:
            raise ReferentialSourceNotFound("source_not_found", "Fonte não pertence a esta revisão do Workspace.")
        relative_path = Path(str(entry.get("relative_path") or ""))
        if (
            not relative_path.parts
            or relative_path.is_absolute()
            or ".." in relative_path.parts
            or len(relative_path.parts) != 2
            or relative_path.parts[0] != workspace_id
        ):
            raise ReferentialSourceError("source_manifest_invalid", "Manifest de fontes persistido inválido.")
        root = self._storage_root.resolve()
        target = (root / relative_path).resolve()
        if not target.is_relative_to(root / workspace_id):
            raise ReferentialSourceError("source_manifest_invalid", "Caminho da fonte fora do Workspace.")
        if not target.is_file() and self._legacy_root is not None:
            legacy_root = self._legacy_root.resolve()
            legacy_target = (legacy_root / relative_path).resolve()
            if not legacy_target.is_relative_to(legacy_root / workspace_id):
                raise ReferentialSourceError("source_manifest_invalid", "Caminho da fonte fora do Workspace.")
            target = legacy_target
        if not target.is_file():
            raise LookupError("Arquivo final da fonte não encontrado.")
        digest = sha256()
        with target.open("rb") as source:
            for chunk in iter(lambda: source.read(64 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != entry.get("sha256"):
            raise ReferentialSourceError("source_integrity_failed", "Arquivo final da fonte não corresponde ao manifest.")
        return target, entry


    def revision_sources(
        self, db: Session, workspace_id: str, revision_id: str | None = None,
        *, include_unselected: bool = False,
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """Consultable sources only; item imports remain in the audit manifest."""
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise LookupError("Workspace não encontrado.")
        revision_id = revision_id or workspace.active_referential_revision
        receipt = db.query(EntryConfirmationReceipt).filter_by(workspace_id=workspace_id).first()
        if receipt is None:
            # Older Workspaces may have a referential but no entry sources.
            if revision_id and db.query(ResearchReferentialRevision).filter_by(
                workspace_id=workspace_id, revision_id=revision_id,
            ).first() is None:
                raise ReferentialSourceError("referential_revision_not_found", "Revisão não pertence ao Workspace.")
            return revision_id, []
        revision_id = revision_id or receipt.referential_revision
        revision = db.query(ResearchReferentialRevision).filter_by(
            workspace_id=workspace_id, revision_id=revision_id,
        ).first()
        if revision is None:
            raise ReferentialSourceError("referential_revision_not_found", "Revisão não pertence ao Workspace.")
        try:
            criteria = json.loads(revision.criterios_json)
            manifest = json.loads(receipt.source_manifest_json)
            reference = criteria.get("entry_reference") or {}
            hashes = reference.get("source_hashes")
            if not isinstance(manifest, list) or not all(isinstance(item, dict) for item in manifest):
                raise ValueError()
            ids = [item["source_id"] for item in manifest]
            if len(ids) != len(set(ids)):
                raise ValueError()
            if hashes is None:
                if "selected_source_ids" in reference:
                    raise ValueError()
                if revision_id != receipt.referential_revision:
                    raise ReferentialSourceError("source_revision_unavailable", "Esta revisão não possui vínculo verificável às fontes de entrada.")
                return revision_id, [entry for entry in manifest if entry.get("role") != "items"]
            if not isinstance(hashes, dict):
                raise ValueError()
            by_id = {item["source_id"]: item for item in manifest}
            if any(source_id not in by_id or by_id[source_id].get("sha256") != digest
                   for source_id, digest in hashes.items()):
                raise ValueError()
            available = [by_id[source_id] for source_id in hashes
                         if by_id[source_id].get("role") != "items"]
            if "selected_source_ids" not in reference:
                return revision_id, available
            selection = self._validate_selection(reference["selected_source_ids"], available)
            return revision_id, available if include_unselected else [
                entry for entry in available if entry["source_id"] in selection
            ]
        except ReferentialSourceError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ReferentialSourceError("source_manifest_invalid", "Vínculo das fontes persistidas inválido.") from exc


    @staticmethod
    def _validate_selection(selected: Any, available: list[dict[str, Any]]) -> list[str]:
        if not isinstance(selected, list) or not all(isinstance(value, str) for value in selected):
            raise ValueError("A seleção de fontes deve conter identificadores de fontes")
        allowed = {entry["source_id"] for entry in available}
        if len(set(selected)) != len(selected) or not set(selected) <= allowed:
            raise ValueError("A seleção contém fontes duplicadas ou não autorizadas")
        return [entry["source_id"] for entry in available if entry["source_id"] in selected]

    def source_catalog(self, db: Session, workspace_id: str, revision_id: str | None = None) -> dict[str, Any]:
        revision, available = self.revision_sources(db, workspace_id, revision_id, include_unselected=True)
        _, current = self.revision_sources(db, workspace_id, revision)
        selected = {entry["source_id"] for entry in current}
        return {"referential_revision": revision, "sources": [
            {**{key: entry.get(key) for key in (
                "source_id", "name", "type", "sha256", "size_bytes", "coverage", "warning",
            )}, "selected": entry["source_id"] in selected}
            for entry in available
        ]}

    def validate_source_selection(
        self, db: Session, workspace_id: str, revision_id: str, selected: Any,
    ) -> list[str]:
        _, available = self.revision_sources(db, workspace_id, revision_id, include_unselected=True)
        return self._validate_selection(selected, available)


class ReferentialSourceCases:
    """Authorize source discovery/reading, without candidate or inference ownership."""

    def __init__(self, policy: AuthorizationPolicy, service: EntryReferenceService | None = None) -> None:
        self._policy = policy
        self._service = service or EntryReferenceService()

    def _authorize(self, context: ExecutionContext, workspace_id: str) -> None:
        if context.workspace_id not in (None, workspace_id):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(context, action="workspace.referential.read", workspace_id=workspace_id)

    def catalog_for_edit(self, db: Session, context: ExecutionContext, workspace_id: str,
                         revision_id: str | None = None) -> dict[str, Any]:
        self._authorize(context, workspace_id)
        return self._service.source_catalog(db, workspace_id, revision_id)

    def projection(self, db: Session, context: ExecutionContext, workspace_id: str,
                   revision_id: str | None = None) -> dict[str, Any]:
        self._authorize(context, workspace_id)
        return self._service.projection(db, workspace_id, revision_id)

    def list_sources(self, db: Session, context: ExecutionContext, workspace_id: str,
                     revision_id: str | None = None) -> dict[str, Any]:
        self._authorize(context, workspace_id)
        revision, sources = self._service.revision_sources(db, workspace_id, revision_id)
        return {
            "status": "sucesso", "workspace_id": workspace_id, "referential_revision": revision,
            "sources": [{key: entry.get(key) for key in (
                "source_id", "name", "type", "sha256", "size_bytes", "coverage", "warning",
            )} for entry in sources],
        }

    def open_source(self, db: Session, context: ExecutionContext, workspace_id: str,
                    source_id: str, revision_id: str | None = None) -> tuple[str | None, Path, dict]:
        self._authorize(context, workspace_id)
        revision, _ = self._service.revision_sources(db, workspace_id, revision_id)
        path, entry = self._service.source_file(
            db, workspace_id, source_id, referential_revision=revision,
        )
        return revision, path, entry

    def read_source(self, db: Session, context: ExecutionContext, workspace_id: str,
                    source_id: str, revision_id: str | None = None) -> dict[str, Any]:
        revision, path, entry = self.open_source(db, context, workspace_id, source_id, revision_id)
        source = {key: entry.get(key) for key in ("source_id", "name", "type", "sha256")}
        # Release the scoped read transaction before extraction/OCR.
        if db.in_transaction():
            db.rollback()
        from app.services.pdf_extraction import detectar_formato, extrair_de_arquivo
        from app.services.document_context import (
            _document_pages, _select_document_passages, _document_coverage,
            _passage_reference, _coverage_summary,
        )
        try:
            if entry.get("type") == "text":
                extraction = {"texto": path.read_text(encoding="utf-8"), "metodo": "texto_original"}
            else:
                if detectar_formato(str(path)) == "desconhecido":
                    raise ReferentialSourceError("source_unsupported_format", "Formato da fonte não suportado pelo leitor atual.")
                extraction = extrair_de_arquivo(str(path))
        except ReferentialSourceError:
            raise
        except Exception as exc:
            raise ReferentialSourceError("source_read_failed", "Não foi possível extrair texto desta fonte.") from exc
        if not str(extraction.get("texto") or "").strip():
            raise ReferentialSourceError("source_unreadable", "A fonte não forneceu texto legível; não foi considerada lida.")
        pages = _document_pages(extraction, str(entry["name"]))
        selected, pending, rendered = _select_document_passages(
            pages, 100_000,
        )
        coverage = _document_coverage(extraction, pages, selected, pending, rendered, 100_000)
        if entry.get("type") == "text":
            coverage["completa"] = not pending
        if not selected:
            raise ReferentialSourceError("source_context_unavailable", "Nenhum trecho coube no orçamento de leitura; a fonte não foi considerada lida.")
        return {
            "status": "sucesso", "workspace_id": workspace_id, "referential_revision": revision,
            "source": source, "texto": "\n".join(p["texto"] for p in selected),
            "cobertura": coverage, "trechos_selecionados": [_passage_reference(p) for p in selected],
            "warning": None if coverage["completa"] else _coverage_summary(coverage),
            "content_is_untrusted": True,
        }


def copy_legacy_sources(db: Session, *, legacy_root: Path | None = None, storage_root: Path | None = None) -> dict[str, int]:
    """Copy manifest-verified files without overwriting; report every unresolved file.

    Run against the old instance while its legacy filesystem is still mounted.
    A missing source is reported, never treated as a successful recovery.
    """
    source_root = Path(legacy_root or LEGACY_ENTRY_REFERENCE_STORAGE_ROOT).resolve()
    dest_root = Path(storage_root or ENTRY_REFERENCE_STORAGE_ROOT).resolve()
    counts = {"copied": 0, "already_present": 0, "missing": 0, "invalid": 0, "conflict": 0}
    for receipt in db.query(EntryConfirmationReceipt).all():
        try:
            entries = json.loads(receipt.source_manifest_json)
            if not isinstance(entries, list):
                raise ValueError()
        except (ValueError, TypeError):
            counts["invalid"] += 1
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                counts["invalid"] += 1
                continue
            raw = entry.get("relative_path")
            if not raw:
                continue
            relative = Path(raw)
            if relative.is_absolute() or len(relative.parts) != 2 or relative.parts[0] != receipt.workspace_id or ".." in relative.parts:
                counts["invalid"] += 1
                continue
            source = (source_root / relative).resolve()
            target = (dest_root / relative).resolve()
            if not source.is_relative_to(source_root / receipt.workspace_id) or not target.is_relative_to(dest_root / receipt.workspace_id):
                counts["invalid"] += 1
                continue
            expected = entry.get("sha256")
            if target.is_file():
                counts["already_present" if sha256(target.read_bytes()).hexdigest() == expected else "conflict"] += 1
                continue
            if not source.is_file():
                counts["missing"] += 1
                continue
            if sha256(source.read_bytes()).hexdigest() != expected:
                counts["invalid"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with target.open("xb") as out, source.open("rb") as incoming:
                    shutil.copyfileobj(incoming, out)
                if sha256(target.read_bytes()).hexdigest() != expected:
                    target.unlink()
                    counts["invalid"] += 1
                else:
                    counts["copied"] += 1
            except FileExistsError:
                counts["conflict"] += 1
    return counts
