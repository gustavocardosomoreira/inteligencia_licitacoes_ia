from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import logging
from pathlib import Path
import shutil
from typing import Any, Literal
import uuid

from sqlalchemy.orm import Session

from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)
from app.entry_preparation.proposal import (
    EntryProposalValidationError,
    validate_entry_proposal,
)
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService


logger = logging.getLogger(__name__)

SearchScope = Literal["ampla", "economicidade_atas"]
ENTRY_REFERENCE_STORAGE_ROOT = (
    Path(__file__).resolve().parents[2] / "storage" / "entry-references"
)


class EntryConfirmationError(ValueError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        field_errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.field_errors = field_errors or []


@dataclass(frozen=True)
class EntryConfirmationResult:
    workspace_id: str
    referential_revision: str
    modo_operacao: str
    discovery_status: str
    created: bool


class EntryReferenceService:
    """Read the durable entry base and only source files named by its manifest."""

    def __init__(self, *, storage_root: Path | None = None) -> None:
        self._storage_root = storage_root or ENTRY_REFERENCE_STORAGE_ROOT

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

    def projection(self, db: Session, workspace_id: str) -> dict[str, Any]:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise LookupError("Workspace não encontrado.")
        receipt = self._receipt(db, workspace_id)
        revision_id = workspace.active_referential_revision or receipt.referential_revision
        revision = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=revision_id)
            .first()
        )
        if revision is None:
            raise LookupError("Referencial ativo não encontrado para este Workspace.")
        try:
            criteria = json.loads(revision.criterios_json)
            manifest = json.loads(receipt.source_manifest_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Base de entrada persistida inválida.") from exc
        entry_reference = criteria.get("entry_reference")
        if not isinstance(entry_reference, dict) or not isinstance(manifest, list):
            raise ValueError("Base de entrada persistida inválida.")
        return {
            "schema_version": 1,
            "workspace_id": workspace_id,
            "referential_revision": revision.revision_id,
            "objeto": criteria.get("objeto") or revision.descricao_necessidade,
            "sinonimos_tecnicos": criteria.get("sinonimos_tecnicos") or [],
            "lacunas": criteria.get("lacunas") or [],
            "entry_reference": entry_reference,
            "sources": manifest,
        }

    def source_file(
        self,
        db: Session,
        workspace_id: str,
        source_id: str,
    ) -> tuple[Path, dict[str, Any]]:
        receipt = self._receipt(db, workspace_id)
        try:
            manifest = json.loads(receipt.source_manifest_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Manifest de fontes persistido inválido.") from exc
        entry = next(
            (
                item
                for item in manifest
                if isinstance(item, dict) and item.get("source_id") == source_id
            ),
            None,
        )
        if entry is None:
            raise LookupError("Fonte de entrada não encontrada.")
        relative_path = Path(str(entry.get("relative_path") or ""))
        if (
            not relative_path.parts
            or relative_path.is_absolute()
            or ".." in relative_path.parts
        ):
            raise ValueError("Manifest de fontes persistido inválido.")
        root = self._storage_root.resolve()
        target = (root / relative_path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise LookupError("Arquivo final da fonte não encontrado.")
        digest = sha256()
        with target.open("rb") as source:
            for chunk in iter(lambda: source.read(64 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != entry.get("sha256"):
            raise ValueError("Arquivo final da fonte não corresponde ao manifest.")
        return target, entry


class EntryConfirmationService:
    """Confirm one volatile preparation into durable Workspace Core state."""

    def __init__(
        self,
        workspace_core: WorkspaceCoreService,
        referentials: ReferentialRevisionService,
        *,
        storage_root: Path | None = None,
    ) -> None:
        self._workspace_core = workspace_core
        self._referentials = referentials
        self._storage_root = storage_root or ENTRY_REFERENCE_STORAGE_ROOT

    @staticmethod
    def _json_bytes(value: Any) -> bytes:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def _hash_json(cls, value: Any) -> str:
        return sha256(cls._json_bytes(value)).hexdigest()

    @staticmethod
    def _hash_text(value: str) -> str:
        return sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _public_result(receipt: EntryConfirmationReceipt, *, created: bool) -> EntryConfirmationResult:
        workspace = receipt.workspace
        return EntryConfirmationResult(
            workspace_id=receipt.workspace_id,
            referential_revision=receipt.referential_revision,
            modo_operacao=workspace.modo_operacao,
            discovery_status=receipt.discovery_status,
            created=created,
        )

    def replay(
        self,
        db: Session,
        *,
        preparation_id: str,
        token: str,
        idempotency_key: str,
        command: dict[str, Any],
    ) -> EntryConfirmationResult | None:
        key_hash = self._hash_text(idempotency_key)
        token_hash = self._hash_text(token)
        command_hash = self._hash_json(command)
        receipt = (
            db.query(EntryConfirmationReceipt)
            .filter(
                (EntryConfirmationReceipt.idempotency_key_hash == key_hash)
                | (EntryConfirmationReceipt.preparation_id == preparation_id)
            )
            .first()
        )
        if receipt is None:
            return None
        if (
            receipt.preparation_id != preparation_id
            or receipt.token_hash != token_hash
            or receipt.command_hash != command_hash
        ):
            raise EntryConfirmationError(
                "idempotency_conflict",
                "A confirmação já foi registrada com outro comando ou escopo.",
            )
        return self._public_result(receipt, created=False)

    def confirm(
        self,
        db: Session,
        preparation: Any,
        *,
        token: str,
        idempotency_key: str,
        expected_version: int,
        search_scope: SearchScope,
    ) -> EntryConfirmationResult:
        if len(idempotency_key.strip()) < 16:
            raise EntryConfirmationError(
                "invalid_idempotency_key",
                "Idempotency-Key deve ser uma chave aleatória não vazia.",
            )
        if preparation.state == "running":
            raise EntryConfirmationError(
                "preparation_busy",
                "Já existe um turno em execução nesta preparação.",
                retryable=True,
            )
        if expected_version != preparation.version:
            raise EntryConfirmationError(
                "stale_version",
                "A preparação mudou; recarregue o snapshot atual.",
                retryable=True,
            )
        if preparation.proposal is None:
            raise EntryConfirmationError(
                "proposal_required",
                "Confirme somente depois de existir uma proposta JSON válida.",
            )
        if not preparation.proposal_confirmable:
            raise EntryConfirmationError(
                "stale_proposal",
                "A última proposta não corresponde à correção mais recente; conclua uma nova interpretação antes de confirmar.",
                retryable=True,
            )
        failed_sources = [source for source in preparation.sources if source.state == "failed"]
        if failed_sources:
            raise EntryConfirmationError(
                "source_failed",
                "Há fonte com falha de leitura; remova-a ou reprocesse antes de confirmar.",
            )

        try:
            proposal = validate_entry_proposal(
                preparation,
                dict(preparation.proposal),
                allow_exception_confirmation=True,
            )
        except EntryProposalValidationError as exc:
            raise EntryConfirmationError(
                "invalid_proposal",
                str(exc),
                field_errors=exc.field_errors,
            ) from exc

        if proposal["modo_operacao"] == "pesquisa_precos":
            included = [item for item in proposal["itens"] if item["incluir_na_pesquisa"]]
            if not included:
                raise EntryConfirmationError(
                    "no_research_items",
                    "A Pesquisa de Preços exige pelo menos um item incluído.",
                )
            unit_errors = [
                {
                    "field": f"itens.{index}.unidade",
                    "message": "item incluído em Preços exige unidade",
                }
                for index, item in enumerate(proposal["itens"])
                if item["incluir_na_pesquisa"]
                and not str(item.get("unidade") or "").strip()
            ]
            if unit_errors:
                raise EntryConfirmationError(
                    "invalid_proposal",
                    "A confirmação exige unidade para todo item incluído em Pesquisa de Preços.",
                    field_errors=unit_errors,
                )
        elif search_scope != "ampla":
            raise EntryConfirmationError(
                "invalid_search_scope",
                "Benchmarking usa somente a pesquisa ampla nesta preparação.",
                field_errors=[
                    {
                        "field": "escopo_pesquisa",
                        "message": "economicidade de atas é exclusiva de Pesquisa de Preços",
                    }
                ],
            )

        tipo_busca = "atas" if search_scope == "economicidade_atas" else "ambos"
        only_current = search_scope == "economicidade_atas"
        command = {
            "expected_version": expected_version,
            "escopo_pesquisa": search_scope,
        }
        prior = self.replay(
            db,
            preparation_id=preparation.preparation_id,
            token=token,
            idempotency_key=idempotency_key,
            command=command,
        )
        if prior is not None:
            return prior

        snapshot = {
            "schema_version": 1,
            "preparation_id": preparation.preparation_id,
            "version": preparation.version,
            "modo_operacao": preparation.mode,
            "proposal": proposal,
            "sources": [source.public_snapshot() for source in preparation.sources],
        }
        workspace_id = str(uuid.uuid4())
        manifest = self._copy_sources(preparation.sources, workspace_id)
        criteria = {
            "objeto": proposal["objeto"],
            "sinonimos_tecnicos": proposal["termos_busca"][1:],
            "lacunas": proposal["lacunas"],
            "entry_reference": {
                "schema_version": 1,
                "itens": proposal["itens"],
                "fonte_ids": proposal["fontes"],
                "intencao_inicial": proposal["intencao_inicial"],
            },
        }
        discovery_plan = {
            "schema_version": 1,
            "termos_busca": proposal["termos_busca"],
            "tipo_busca": tipo_busca,
            "somente_vigentes": only_current,
            "max_hits_por_fonte": 200,
        }

        try:
            workspace = self._workspace_core.create_workspace(
                db,
                descricao_necessidade=proposal["objeto"],
                criterios=criteria,
                max_pncp_results=200,
                tipo_busca=tipo_busca,
                modo_operacao=proposal["modo_operacao"],
                display_title=proposal["titulo_workspace"],
                workspace_id=workspace_id,
                commit=False,
            )
            revision = self._referentials.confirm_initial(
                db,
                workspace.id,
                actor="entry-preparation-confirmation",
                commit=False,
            )
            receipt = EntryConfirmationReceipt(
                preparation_id=preparation.preparation_id,
                idempotency_key_hash=self._hash_text(idempotency_key),
                token_hash=self._hash_text(token),
                command_hash=self._hash_json(command),
                snapshot_hash=self._hash_json(snapshot),
                workspace_id=workspace.id,
                referential_revision=revision.revision_id,
                source_manifest_json=json.dumps(manifest, ensure_ascii=False),
                discovery_plan_json=json.dumps(discovery_plan, ensure_ascii=False),
                discovery_status="pending",
            )
            db.add(receipt)
            db.commit()
        except Exception:
            db.rollback()
            shutil.rmtree(self._storage_root / workspace_id, ignore_errors=True)
            raise
        db.refresh(receipt)
        return self._public_result(receipt, created=True)

    def _copy_sources(self, sources: list[Any], workspace_id: str) -> list[dict[str, Any]]:
        if not sources:
            return []
        target_dir = self._storage_root / workspace_id
        target_dir.mkdir(parents=True, exist_ok=False)
        manifest: list[dict[str, Any]] = []
        try:
            for source in sources:
                if source.state != "ready" or not source.path.is_file():
                    raise EntryConfirmationError(
                        "source_unavailable",
                        "Uma fonte confirmada não está disponível para armazenamento final.",
                        retryable=True,
                    )
                suffix = f".{source.type}" if source.type and source.type != "desconhecido" else ".bin"
                generated_name = f"{uuid.uuid4().hex}{suffix}"
                target = target_dir / generated_name
                shutil.copyfile(source.path, target)
                digest = sha256(target.read_bytes()).hexdigest()
                if digest != source.sha256:
                    raise EntryConfirmationError(
                        "source_copy_failed",
                        "Uma fonte mudou durante a confirmação; tente novamente.",
                        retryable=True,
                    )
                manifest.append(
                    {
                        "source_id": source.source_id,
                        "name": source.name,
                        "sha256": source.sha256,
                        "type": source.type,
                        "size_bytes": source.size_bytes,
                        "coverage": source.coverage,
                        "warning": source.warning,
                        "relative_path": f"{workspace_id}/{generated_name}",
                    }
                )
            return manifest
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise
