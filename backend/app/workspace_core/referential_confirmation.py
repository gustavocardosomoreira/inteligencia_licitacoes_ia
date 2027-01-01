"""Confirm a client proposal without persisting unconfirmed editing state."""

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.db.workspace_models import EntryConfirmationReceipt, ReferentialConfirmationReceipt

from .errors import ReferentialDraftConflict
from .referential import ReferentialRevisionService
from .referential_items import validate_item_edits
from .referential_sources import EntryReferenceService


def _fingerprint(value: dict[str, Any]) -> str:
    serialized = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _snapshot(row) -> dict[str, Any]:
    return {"descricao_necessidade": row.descricao_necessidade, "criterios": json.loads(row.criterios_json)}


def _projection_conflicts(workspace, base) -> bool:
    return _fingerprint(_snapshot(workspace)) != _fingerprint(_snapshot(base))


class ReferentialConfirmationService:
    def __init__(self, referentials: ReferentialRevisionService):
        self._referentials = referentials

    def edit_context(self, db: Session, workspace_id: str) -> dict[str, Any] | None:
        workspace = self._referentials.lock_workspace(db, workspace_id)
        if workspace is None:
            return None
        active = self._referentials.active_revision_id(db, workspace_id)
        base = self._referentials.get_revision(db, workspace_id, active) if active else None
        if base is None:
            raise ReferentialDraftConflict("base_revision_changed")
        return {"base_revision": active, **_snapshot(base), "projection_conflict": _projection_conflicts(workspace, base)}

    def confirm(
        self,
        db: Session,
        workspace_id: str,
        *,
        command_id: str,
        expected_base_revision: str,
        descricao_necessidade: str,
        criterios: dict[str, Any],
        actor: str,
    ) -> dict[str, Any] | None:
        """Commit only the explicit proposal and its immutable command receipt."""
        try:
            request_fingerprint = _fingerprint({
                "base_revision": expected_base_revision,
                "descricao_necessidade": descricao_necessidade,
                "criterios": criterios,
            })
            description = descricao_necessidade.strip()
            if not description:
                raise ValueError("A necessidade do referencial não pode ficar vazia")
            # Work with a detached JSON value, not the caller's mutable object.
            proposal = json.loads(json.dumps(criterios, ensure_ascii=False, allow_nan=False))
            workspace = self._referentials.lock_workspace(db, workspace_id)
            if workspace is None:
                return None
            receipt = db.get(ReferentialConfirmationReceipt, (workspace_id, command_id))
            if receipt is not None:
                if receipt.request_fingerprint != request_fingerprint:
                    raise ReferentialDraftConflict("command_conflict")
                result = {"revision_id": receipt.revision_id, "changed": receipt.changed}
                db.commit()
                return result
            if self._referentials.active_revision_id(db, workspace_id) != expected_base_revision:
                raise ReferentialDraftConflict("base_revision_changed")
            base = self._referentials.get_revision(db, workspace_id, expected_base_revision)
            if base is None:
                raise ReferentialDraftConflict("base_revision_changed")
            if _projection_conflicts(workspace, base):
                raise ReferentialDraftConflict("workspace_snapshot_changed")
            base_criteria = json.loads(base.criterios_json)
            if not isinstance(base_criteria, dict) or not isinstance(proposal, dict):
                raise ValueError("Critérios do referencial inválidos")

            # Keep immutable source bindings and all non-editable metadata protected.
            allowed = dict(base_criteria)
            if "objeto" in allowed and description != base.descricao_necessidade:
                allowed["objeto"] = description
            confirmed_items = None
            confirmed_sources = None
            base_reference = base_criteria.get("entry_reference")
            proposed_reference = proposal.get("entry_reference")
            if isinstance(base_reference, dict) and isinstance(proposed_reference, dict):
                if ("itens" in base_reference and "itens" in proposed_reference
                    and json.dumps(base_reference["itens"], sort_keys=True)
                    != json.dumps(proposed_reference["itens"], sort_keys=True)):
                    confirmed_items = validate_item_edits(base_reference["itens"], proposed_reference["itens"])
                    allowed["entry_reference"] = {**base_reference, "itens": proposed_reference["itens"]}
                if "selected_source_ids" in proposed_reference:
                    confirmed_sources = EntryReferenceService().validate_source_selection(
                        db, workspace_id, expected_base_revision, proposed_reference["selected_source_ids"],
                    )
                    allowed["entry_reference"] = {
                        **allowed["entry_reference"], "selected_source_ids": proposed_reference["selected_source_ids"],
                    }
            if json.dumps(proposal, sort_keys=True) != json.dumps(allowed, sort_keys=True):
                raise ValueError("Alterações de proveniência ou outros critérios não podem ser confirmadas")

            if confirmed_items is not None:
                proposal["entry_reference"]["itens"] = confirmed_items
            if confirmed_sources is not None:
                _, current_sources = EntryReferenceService().revision_sources(db, workspace_id, expected_base_revision)
                if confirmed_sources == [entry["source_id"] for entry in current_sources]:
                    # Explicitly choosing the same set is not a material revision.
                    if "selected_source_ids" in base_reference:
                        proposal["entry_reference"]["selected_source_ids"] = base_reference["selected_source_ids"]
                    else:
                        proposal["entry_reference"].pop("selected_source_ids")
                else:
                    proposal["entry_reference"]["selected_source_ids"] = confirmed_sources
            changed = (description != base.descricao_necessidade
                       or proposal != base_criteria)
            reference = proposal.get("entry_reference")
            if (changed and workspace.modo_operacao == "pesquisa_precos"
                and isinstance(reference, dict) and isinstance(reference.get("itens"), list)
                and (reference["itens"] or (isinstance(base_reference, dict) and base_reference.get("itens")))
                and not any(isinstance(item, dict) and
                            item.get("incluir_na_pesquisa", item.get("pesquisar", True)) is True
                            for item in reference["itens"])):
                raise ValueError("Mantenha pelo menos um item ativo.")
            if confirmed_items is not None and str(workspace.modo_operacao) == "pesquisa_precos" and any(
                item.get("incluir_na_pesquisa", item.get("pesquisar", True))
                and not str(item.get("unidade") or "").strip() for item in confirmed_items
            ):
                raise ValueError("Item incluído em Pesquisa de Preços exige unidade.")
            if changed and db.query(EntryConfirmationReceipt).filter_by(workspace_id=workspace_id).first() is not None:
                reference = base_criteria.get("entry_reference")
                if not isinstance(reference, dict) or not isinstance(reference.get("source_hashes"), dict):
                    raise ValueError("A revisão-base não possui vínculo verificável às fontes de entrada")
                # Preserve the existing reader's manifest/hash integrity contract.
                EntryReferenceService().revision_sources(db, workspace_id, expected_base_revision)

            revision = base
            if changed:
                workspace.descricao_necessidade = description
                workspace.criterios_json = json.dumps(proposal, ensure_ascii=False, allow_nan=False)
                revision = self._referentials.confirm_successor(
                    db, workspace_id, actor=actor, commit=False,
                )
            result = {"revision_id": revision.revision_id, "changed": changed}
            db.add(ReferentialConfirmationReceipt(
                workspace_id=workspace_id, command_id=command_id,
                base_revision_id=expected_base_revision, request_fingerprint=request_fingerprint,
                revision_id=revision.revision_id, changed=changed, confirmed_by=actor,
            ))
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise
