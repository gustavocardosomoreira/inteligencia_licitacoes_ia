"""Workspace-owned immutable Research Referential revisions."""

from __future__ import annotations

import hashlib
import json
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.workspace_models import ResearchReferentialRevision, Workspace
from app.services.candidate_decision_service import CandidateDecisionService


DEFAULT_COMPARABILITY_SCALE = {
    "referencia": "qualitativa-v1",
    "nome": "Comparabilidade qualitativa",
    "categorias": [
        {"rotulo": "Muito alta", "significado": "Correspondência muito próxima do objeto e condições do alvo."},
        {"rotulo": "Alta", "significado": "Diferenças limitadas e justificáveis para o alvo."},
        {"rotulo": "Média", "significado": "Diferenças relevantes exigem ponderação."},
        {"rotulo": "Baixa", "significado": "Diferenças substanciais de objeto ou condições."},
        {"rotulo": "Incerta", "significado": "Evidência insuficiente para concluir a comparabilidade."},
    ],
}


class ReferentialRevisionService:
    def __init__(self, decision_service: CandidateDecisionService) -> None:
        self._decisions = decision_service

    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    @staticmethod
    def lock_workspace(db: Session, workspace_id: str) -> Optional[Workspace]:
        """Serialize legacy mutations with explicit referential confirmation."""
        return (
            db.query(Workspace).filter_by(id=workspace_id)
            .with_for_update().populate_existing().one_or_none()
        )

    def active_revision_id(self, db: Session, workspace_id: str) -> Optional[str]:
        workspace = self._workspace(db, workspace_id)
        if workspace.active_referential_revision:
            return workspace.active_referential_revision
        latest = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                ResearchReferentialRevision.sequence.desc(),
                ResearchReferentialRevision.confirmed_at.desc(),
            )
            .first()
        )
        return latest.revision_id if latest is not None else None

    def list_revisions(
        self, db: Session, workspace_id: str
    ) -> list[ResearchReferentialRevision]:
        self._workspace(db, workspace_id)
        return (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .order_by(ResearchReferentialRevision.sequence.asc())
            .all()
        )

    def get_revision(
        self,
        db: Session,
        workspace_id: str,
        revision_id: str,
    ) -> Optional[ResearchReferentialRevision]:
        """Return one immutable Workspace-owned Referential Revision."""
        self._workspace(db, workspace_id)
        return (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=revision_id)
            .first()
        )

    def targets(
        self, db: Session, workspace_id: str, revision: str
    ) -> list[dict]:
        """Describe targets from the immutable confirmed Home snapshot.

        Keys use row positions within this revision, never source item keys or
        descriptions. Equal descriptions and excluded rows retain their places.
        ``entry_reference.comparison_scope = integrated_scope`` is the explicit
        confirmed opt-in for comparing the whole object. No semantic grouping
        is inferred from descriptions, quantities, or procurement categories.
        """
        snapshot = self.get_revision(db, workspace_id, revision)
        if snapshot is None:
            raise ValueError(f"Referential revision {revision} não encontrada no workspace")
        criteria = self._criteria_payload(snapshot.criterios_json)
        criteria = criteria if isinstance(criteria, dict) else {}
        reference = criteria.get("entry_reference") or {}
        items = reference.get("itens") or []
        targets = []
        for index, item in enumerate(items, start=1):
            description = item.get("descricao") or ""
            # Older confirmed Home rows kept the technical specification apart.
            specification = item.get("especificacao")
            if specification:
                description = f"{description}\n\n{specification}"
            targets.append({
                "key": f"{revision}:item:{index}",
                "description": description,
                "unit": item.get("unidade"),
                "quantity": item.get("quantidade"),
                "kind": "item",
                "included": bool(item.get("incluir_na_pesquisa", item.get("pesquisar", True))),
                "numero": item.get("numero"),
            })
        if not items or reference.get("comparison_scope") == "integrated_scope":
            scope = {
                "key": f"{revision}:scope",
                "description": snapshot.descricao_necessidade,
                "unit": reference.get("unidade"),
                "quantity": reference.get("quantidade"),
                "kind": "integrated_scope",
                "included": bool(reference.get("incluir_na_pesquisa", reference.get("pesquisar", True)))
                and (not targets or any(target["included"] for target in targets)),
                "numero": reference.get("numero"),
            }
            if targets:
                scope["items"] = targets
            return [scope]
        return targets

    def require_target(
        self, db: Session, workspace_id: str, revision: str, key: str
    ) -> dict:
        """Resolve an exact participating target without inferring a new one."""
        target = next(
            (target for target in self.targets(db, workspace_id, revision) if target["key"] == key),
            None,
        )
        if target is None:
            raise ValueError(f"reference_target_key {key} não pertence à revisão {revision}")
        if not target["included"]:
            raise ValueError(f"Alvo {key} não está incluído na pesquisa")
        return target

    @staticmethod
    def comparison_basis_error(target: dict) -> str | None:
        # Legacy integrated scopes have their own established evidence contract.
        # A structured item needs a confirmed unit before prices can be compared.
        if target.get("kind") == "item" and not str(target.get("unit") or "").strip():
            return "Confirme a unidade do item no referencial antes de comparar preços."
        return None

    @classmethod
    def require_comparison_basis(cls, target: dict) -> None:
        if error := cls.comparison_basis_error(target):
            raise ValueError(error)

    def comparability_scale(self, db: Session, workspace_id: str, revision: str) -> dict:
        """Resolve the qualitative scale from the immutable confirmed criteria."""
        snapshot = self.get_revision(db, workspace_id, revision)
        if snapshot is None:
            raise ValueError("Revisão referencial não encontrada.")
        criteria = self._criteria_payload(snapshot.criterios_json)
        custom = criteria.get("escala_comparabilidade") if isinstance(criteria, dict) else None
        if custom is None:
            return DEFAULT_COMPARABILITY_SCALE
        if not isinstance(custom, dict):
            raise ValueError("Escala de comparabilidade inválida.")
        name, rationale, categories = (custom.get(key) for key in ("nome", "justificativa", "categorias"))
        if not all(isinstance(value, str) and value.strip() for value in (name, rationale)):
            raise ValueError("Escala específica exige nome e justificativa.")
        if not isinstance(categories, list) or not categories:
            raise ValueError("Escala específica exige categorias.")
        normalized = []
        for category in categories:
            if not isinstance(category, dict) or not all(
                isinstance(category.get(key), str) and category[key].strip()
                for key in ("rotulo", "significado")
            ):
                raise ValueError("Cada categoria exige rótulo e significado.")
            normalized.append({key: category[key].strip() for key in ("rotulo", "significado")})
        if len({row["rotulo"].casefold() for row in normalized}) != len(normalized):
            raise ValueError("Os rótulos da escala devem ser distintos.")
        definition = {"nome": name.strip(), "categorias": normalized}
        identity = json.dumps(definition, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return {"referencia": "qualitativa-" + hashlib.sha256(identity.encode()).hexdigest(), **definition}

    def _next_sequence(self, db: Session, workspace_id: str) -> int:
        current = (
            db.query(func.max(ResearchReferentialRevision.sequence))
            .filter_by(workspace_id=workspace_id)
            .scalar()
        )
        return int(current or 0) + 1

    @staticmethod
    def _criteria_payload(raw: str):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return raw

    def _matches_workspace_snapshot(
        self,
        workspace: Workspace,
        revision: ResearchReferentialRevision,
    ) -> bool:
        return (
            workspace.descricao_necessidade == revision.descricao_necessidade
            and self._criteria_payload(workspace.criterios_json)
            == self._criteria_payload(revision.criterios_json)
        )

    def confirm_revision(
        self,
        db: Session,
        workspace_id: str,
        revision_id: str,
        *,
        actor: str,
        commit: bool = True,
    ) -> ResearchReferentialRevision:
        clean_revision = " ".join(str(revision_id or "").split())
        if not clean_revision:
            raise ValueError("referential revision é obrigatória")
        workspace = self._workspace(db, workspace_id)
        existing = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id, revision_id=clean_revision)
            .first()
        )
        if existing is not None:
            active = self.active_revision_id(db, workspace_id)
            if active not in (None, clean_revision):
                raise ValueError(
                    f"Referential revision {clean_revision} já é histórica; revisão ativa é {active}"
                )
            workspace.active_referential_revision = clean_revision
            if commit:
                db.commit()
            else:
                db.flush()
            return existing

        active = self.active_revision_id(db, workspace_id)
        if active is not None:
            active_revision = (
                db.query(ResearchReferentialRevision)
                .filter_by(workspace_id=workspace_id, revision_id=active)
                .one()
            )
            if self._matches_workspace_snapshot(workspace, active_revision):
                raise ValueError(
                    "Nenhuma mudança material do referencial foi confirmada"
                )

        revision = ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id=clean_revision,
            sequence=self._next_sequence(db, workspace_id),
            descricao_necessidade=workspace.descricao_necessidade,
            criterios_json=workspace.criterios_json,
            confirmed_by=actor,
        )
        db.add(revision)
        workspace.active_referential_revision = clean_revision
        db.flush()
        # The decision projection owns staleness semantics. Its commit also
        # atomically commits the new immutable referential row and active pointer.
        self._decisions.advance_referential_revision(
            db,
            workspace_id,
            clean_revision,
            commit=commit,
        )
        if commit:
            db.refresh(revision)
        return revision

    def confirm_initial(
        self,
        db: Session,
        workspace_id: str,
        *,
        actor: str,
        commit: bool = True,
    ) -> ResearchReferentialRevision:
        if self.lock_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        active = self.active_revision_id(db, workspace_id)
        if active:
            return (
                db.query(ResearchReferentialRevision)
                .filter_by(workspace_id=workspace_id, revision_id=active)
                .one()
            )
        return self.confirm_revision(
            db,
            workspace_id,
            "rev-1",
            actor=actor,
            commit=commit,
        )

    def confirm_successor(
        self,
        db: Session,
        workspace_id: str,
        *,
        actor: str,
        commit: bool = True,
    ) -> ResearchReferentialRevision:
        sequence = self._next_sequence(db, workspace_id)
        return self.confirm_revision(
            db,
            workspace_id,
            f"rev-{sequence}",
            actor=actor,
            commit=commit,
        )

    def require_active(
        self,
        db: Session,
        workspace_id: str,
        requested_revision: str,
        *,
        actor: str,
    ) -> str:
        requested = " ".join(str(requested_revision or "").split())
        if not requested:
            raise ValueError("referential revision é obrigatória")
        active = self.active_revision_id(db, workspace_id)
        if active is None:
            if self.lock_workspace(db, workspace_id) is None:
                raise ValueError(f"Workspace {workspace_id} não encontrado")
            active = self.active_revision_id(db, workspace_id)
            if active is None:
                self.confirm_revision(db, workspace_id, requested, actor=actor)
                return requested
        if active != requested:
            raise ValueError(
                f"Referential revision {requested} não é a revisão ativa {active}"
            )
        return requested
