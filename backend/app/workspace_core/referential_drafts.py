"""Persist unconfirmed proposals without changing the Research Referential."""

import json
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.workspace_models import ResearchReferentialDraft, Workspace

from .errors import ReferentialDraftConflict
from .referential import ReferentialRevisionService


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
