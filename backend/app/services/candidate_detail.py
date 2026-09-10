from __future__ import annotations

import json
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceCandidate
from app.procurement import (
    ExecutionClass,
    HydrationResult,
    ProcurementAcquisition,
    ResourceKind,
    ResourceState,
    get_procurement_acquisition,
)


def _json_dict(value: Optional[str]) -> Dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _usable(result) -> bool:
    return result.state in {ResourceState.FRESH, ResourceState.EMPTY, ResourceState.STALE}


def apply_procurement_hydration(candidate: WorkspaceCandidate, hydration: HydrationResult) -> None:
    """Project Procurement facts into legacy WorkspaceCandidate cache columns."""
    metadata_result = hydration.get(ResourceKind.METADATA)
    items_result = hydration.get(ResourceKind.ITEMS)

    if _usable(metadata_result) or _usable(items_result):
        payload = _json_dict(candidate.metadata_json)
        if _usable(metadata_result):
            if isinstance(metadata_result.data, dict) and metadata_result.data:
                incoming_metadata = dict(metadata_result.data)
                # Items have their own Procurement resource. Keep a proven
                # legacy item list until that resource supplies usable data.
                incoming_metadata.pop("itens", None)
                payload.update(incoming_metadata)
            elif not payload:
                payload = {}
        if _usable(items_result):
            incoming_items = items_result.data if isinstance(items_result.data, list) else []
            existing_items = payload.get("itens") if isinstance(payload.get("itens"), list) else []
            if incoming_items or not existing_items:
                payload["itens"] = incoming_items
        candidate.metadata_json = json.dumps(payload, ensure_ascii=False)
        if metadata_result.fetched_at is not None:
            candidate.metadata_fetched_at = metadata_result.fetched_at

        val_estimado = payload.get("valorTotalEstimado")
        val_homologado = payload.get("valorTotalHomologado")
        sigiloso = bool(payload.get("sigiloso", False))
        itens = payload.get("itens") if isinstance(payload.get("itens"), list) else []

        if not val_estimado and itens:
            val_estimado = sum(
                (item.get("valorUnitarioEstimado") or 0.0) * (item.get("quantidade") or 1.0)
                for item in itens
                if isinstance(item, dict) and item.get("valorUnitarioEstimado")
            )
        if val_estimado and (candidate.valor_estimado is None or candidate.valor_estimado == 0.0):
            candidate.valor_estimado = val_estimado
        if val_homologado is not None and candidate.valor_homologado is None:
            candidate.valor_homologado = val_homologado
        if sigiloso and not candidate.sigiloso:
            candidate.sigiloso = True

    files_result = hydration.get(ResourceKind.CONTRATACAO_FILES)
    if _usable(files_result):
        files = files_result.data if isinstance(files_result.data, list) else []
        existing_files = []
        if candidate.arquivos_json:
            try:
                parsed = json.loads(candidate.arquivos_json)
                existing_files = parsed if isinstance(parsed, list) else []
            except (TypeError, ValueError):
                existing_files = []
        if files or not existing_files:
            candidate.arquivos_json = json.dumps(files, ensure_ascii=False)
            if files_result.fetched_at is not None:
                candidate.arquivos_fetched_at = files_result.fetched_at

    # atas_json / contratos_json are legacy file-list projections. Procurement
    # keeps ATA_ENTITIES / CONTRATO_ENTITIES separate, so entity hydration must
    # never collapse those resources back into the legacy file columns.


class CandidateDetailService:
    """Foreground application case backed by the shared Procurement interface."""

    def __init__(self, procurement: ProcurementAcquisition | None = None):
        self._procurement = procurement or get_procurement_acquisition()

    def get_candidate_detail(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        *,
        fetch_files: bool = False,
    ) -> Optional[Dict[str, Any]]:
        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id,
            workspace_id=workspace_id,
        ).first()
        if candidate is None:
            return None

        numero_controle_pncp = candidate.numero_controle_pncp
        # End the lookup transaction before remote I/O. Procurement uses its own
        # short-lived local cache sessions bound to the same engine.
        db.rollback()

        resources = [ResourceKind.METADATA, ResourceKind.ITEMS]
        if fetch_files:
            resources.append(ResourceKind.CONTRATACAO_FILES)
        hydration = self._procurement.hydrate(
            db,
            numero_controle_pncp,
            resources,
            execution_class=ExecutionClass.FOREGROUND,
        )

        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id,
            workspace_id=workspace_id,
        ).first()
        if candidate is None:
            return None
        apply_procurement_hydration(candidate, hydration)

        # Preserve the historical homologated-value projection when a legacy
        # candidate cache is still the only usable local fact.
        if candidate.metadata_json and candidate.valor_homologado is None:
            cached_metadata = _json_dict(candidate.metadata_json)
            cached_val_hom = cached_metadata.get("valorTotalHomologado")
            if cached_val_hom is not None:
                candidate.valor_homologado = cached_val_hom

        db.commit()
        return self._serialize(candidate)

    @staticmethod
    def _serialize(candidate: WorkspaceCandidate) -> Dict[str, Any]:
        metadata = _json_dict(candidate.metadata_json) if candidate.metadata_json else None
        try:
            arquivos = json.loads(candidate.arquivos_json) if candidate.arquivos_json else []
        except (TypeError, ValueError):
            arquivos = []
        if not isinstance(arquivos, list):
            arquivos = []
        return {
            "candidate": {
                "id": candidate.id,
                "numero_controle_pncp": candidate.numero_controle_pncp,
                "title": candidate.title,
                "description": candidate.description,
                "valor_estimado": candidate.valor_estimado,
                "valor_homologado": candidate.valor_homologado,
                "sigiloso": candidate.sigiloso,
                "orgao_nome": candidate.orgao_nome,
                "uf": candidate.uf,
                "data_publicacao": candidate.data_publicacao,
                "triagem_resultado": candidate.triagem_resultado,
                "triagem_justificativa": candidate.triagem_justificativa,
                "slm_tier": candidate.triagem_resultado,
                "slm_reasoning": candidate.triagem_justificativa,
                "user_flag": candidate.user_flag,
                "blended_rank": candidate.blended_rank,
            },
            "metadata": metadata,
            "arquivos": arquivos,
        }
