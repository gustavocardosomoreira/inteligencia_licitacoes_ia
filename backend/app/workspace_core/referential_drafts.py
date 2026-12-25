"""Persist unconfirmed proposals without changing the Research Referential."""

import json
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ReferentialConfirmationReceipt,
    ResearchReferentialDraft,
    Workspace,
)

from .errors import ReferentialDraftConflict
from .referential import ReferentialRevisionService
from .referential_sources import EntryReferenceService


class ReferentialDraftService:
    def __init__(self, referentials: ReferentialRevisionService):
        self._referentials = referentials

    @staticmethod
    def _snapshot(draft: ResearchReferentialDraft) -> dict[str, Any]:
        return {
            "draft_id": draft.draft_id,
            "base_revision": draft.base_revision_id,
            "version": draft.version,
            "descricao_necessidade": draft.descricao_necessidade,
            "criterios": json.loads(draft.criterios_json),
        }

    def get(self, db: Session, workspace_id: str) -> dict[str, Any] | None:
        if db.get(Workspace, workspace_id) is None:
            return None
        draft = db.get(ResearchReferentialDraft, workspace_id)
        return {"draft": self._snapshot(draft) if draft is not None else None}

    def stage(
        self,
        db: Session,
        workspace_id: str,
        *,
        expected_base_revision: str,
        expected_draft_id: str | None,
        expected_draft_version: int | None,
        descricao_necessidade: str,
        criterios: dict[str, Any],
        actor: str,
    ) -> dict[str, Any] | None:
        if (expected_draft_id is None) != (expected_draft_version is None):
            raise ValueError("A atualização exige identidade e versão do rascunho")
        description = descricao_necessidade.strip()
        if not description:
            raise ValueError("A necessidade do referencial não pode ficar vazia")
        # The proposal is untrusted input, not a confirmed snapshot or a source grant.
        payload = json.dumps(criterios, ensure_ascii=False, allow_nan=False)
        workspace = (
            db.query(Workspace).filter_by(id=workspace_id)
            .with_for_update().populate_existing().one_or_none()
        )
        if workspace is None:
            return None
        active = self._referentials.active_revision_id(db, workspace_id)
        if active != expected_base_revision or self._referentials.get_revision(
            db, workspace_id, expected_base_revision
        ) is None:
            raise ReferentialDraftConflict("base_revision_changed")
        if expected_draft_id is not None and expected_draft_version is not None:
            # Claim the exact draft state before replacing its proposed content.
            claim = db.execute(
                update(ResearchReferentialDraft)
                .where(
                    ResearchReferentialDraft.workspace_id == workspace_id,
                    ResearchReferentialDraft.draft_id == expected_draft_id,
                    ResearchReferentialDraft.base_revision_id == expected_base_revision,
                    ResearchReferentialDraft.version == expected_draft_version,
                )
                .values(
                    descricao_necessidade=description,
                    criterios_json=payload,
                    version=expected_draft_version + 1,
                    updated_by=actor,
                )
                .execution_options(synchronize_session=False)
            )
            if claim.rowcount != 1:
                db.rollback()
                raise ReferentialDraftConflict("draft_changed")
            draft = (
                db.query(ResearchReferentialDraft).filter_by(workspace_id=workspace_id)
                .populate_existing().one()
            )
            result = {"draft": self._snapshot(draft)}
            db.commit()
            return result
        if db.get(ResearchReferentialDraft, workspace_id) is not None:
            raise ReferentialDraftConflict("draft_exists")
        draft = ResearchReferentialDraft(
            workspace_id=workspace_id,
            base_revision_id=expected_base_revision,
            descricao_necessidade=description,
            criterios_json=payload,
            version=1,
            updated_by=actor,
        )
        db.add(draft)
        try:
            db.flush()
            result = {"draft": self._snapshot(draft)}
            db.commit()
        except IntegrityError:
            db.rollback()
            if db.get(ResearchReferentialDraft, workspace_id) is not None:
                raise ReferentialDraftConflict("draft_exists") from None
            raise
        return result

    def discard(
        self,
        db: Session,
        workspace_id: str,
        *,
        expected_base_revision: str,
        expected_draft_id: str,
        expected_draft_version: int,
    ) -> dict[str, Any] | None:
        workspace = (
            db.query(Workspace).filter_by(id=workspace_id)
            .with_for_update().populate_existing().one_or_none()
        )
        if workspace is None:
            return None
        # Cancellation targets the persisted draft, even after its base is superseded.
        claim = db.execute(
            delete(ResearchReferentialDraft)
            .where(
                ResearchReferentialDraft.workspace_id == workspace_id,
                ResearchReferentialDraft.draft_id == expected_draft_id,
                ResearchReferentialDraft.base_revision_id == expected_base_revision,
                ResearchReferentialDraft.version == expected_draft_version,
            )
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            db.rollback()
            raise ReferentialDraftConflict("draft_changed")
        db.commit()
        return {"draft": None}

    def confirm(
        self,
        db: Session,
        workspace_id: str,
        *,
        command_id: str,
        expected_base_revision: str,
        expected_draft_id: str,
        expected_draft_version: int,
        actor: str,
    ) -> dict[str, Any] | None:
        """Activate an explicitly selected draft in the revision transaction."""
        try:
            workspace = (
                db.query(Workspace).filter_by(id=workspace_id)
                .with_for_update().populate_existing().one_or_none()
            )
            if workspace is None:
                return None
            # Look up the immutable receipt under the Workspace lock *before*
            # validating current state: a retry may refer to a consumed draft.
            receipt = db.get(ReferentialConfirmationReceipt, (workspace_id, command_id))
            if receipt is not None:
                if (receipt.draft_id, receipt.base_revision_id, receipt.draft_version) != (
                    expected_draft_id, expected_base_revision, expected_draft_version
                ):
                    raise ReferentialDraftConflict("command_conflict")
                result = {"revision_id": receipt.revision_id, "changed": receipt.changed, "draft": None}
                db.commit()
                return result
            if self._referentials.active_revision_id(db, workspace_id) != expected_base_revision:
                raise ReferentialDraftConflict("base_revision_changed")
            base = self._referentials.get_revision(db, workspace_id, expected_base_revision)
            if base is None:
                raise ReferentialDraftConflict("base_revision_changed")
            draft = db.get(ResearchReferentialDraft, workspace_id, populate_existing=True)
            if draft is None or (
                draft.draft_id, draft.base_revision_id, draft.version
            ) != (expected_draft_id, expected_base_revision, expected_draft_version):
                raise ReferentialDraftConflict("draft_changed")

            base_criteria = json.loads(base.criterios_json)
            proposal = json.loads(draft.criterios_json)
            if not isinstance(base_criteria, dict) or not isinstance(proposal, dict):
                raise ValueError("Critérios do referencial inválidos")
            if (workspace.descricao_necessidade != base.descricao_necessidade
                or json.dumps(json.loads(workspace.criterios_json), sort_keys=True)
                != json.dumps(base_criteria, sort_keys=True)):
                raise ReferentialDraftConflict("workspace_snapshot_changed")

            # Only object edits are confirmable until item/source validation is
            # implemented. In particular, a draft cannot grant itself sources.
            allowed = dict(base_criteria)
            if "objeto" in allowed and draft.descricao_necessidade != base.descricao_necessidade:
                allowed["objeto"] = draft.descricao_necessidade
            if json.dumps(proposal, sort_keys=True) != json.dumps(allowed, sort_keys=True):
                raise ValueError("Alterações de itens, fontes ou outros critérios ainda não podem ser confirmadas")

            changed = draft.descricao_necessidade != base.descricao_necessidade
            if changed and db.query(EntryConfirmationReceipt).filter_by(workspace_id=workspace_id).first() is not None:
                reference = base_criteria.get("entry_reference")
                if not isinstance(reference, dict) or not isinstance(reference.get("source_hashes"), dict):
                    raise ValueError("A revisão-base não possui vínculo verificável às fontes de entrada")
                # Preserve the existing reader's manifest/hash integrity contract.
                EntryReferenceService().revision_sources(db, workspace_id, expected_base_revision)

            claim = db.execute(
                delete(ResearchReferentialDraft)
                .where(
                    ResearchReferentialDraft.workspace_id == workspace_id,
                    ResearchReferentialDraft.draft_id == expected_draft_id,
                    ResearchReferentialDraft.base_revision_id == expected_base_revision,
                    ResearchReferentialDraft.version == expected_draft_version,
                )
                .execution_options(synchronize_session=False)
            )
            if claim.rowcount != 1:
                raise ReferentialDraftConflict("draft_changed")
            revision = base
            if changed:
                workspace.descricao_necessidade = draft.descricao_necessidade
                workspace.criterios_json = draft.criterios_json
                revision = self._referentials.confirm_successor(
                    db, workspace_id, actor=actor, commit=False,
                )
            result = {"revision_id": revision.revision_id, "changed": changed, "draft": None}
            db.add(ReferentialConfirmationReceipt(
                workspace_id=workspace_id, command_id=command_id,
                draft_id=expected_draft_id, base_revision_id=expected_base_revision,
                draft_version=expected_draft_version, revision_id=revision.revision_id,
                changed=changed, confirmed_by=actor,
            ))
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise
