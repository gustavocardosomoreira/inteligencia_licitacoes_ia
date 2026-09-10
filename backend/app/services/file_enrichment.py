"""Compatibility facade for Procurement-owned candidate file acquisition."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceCandidate
from app.integrations.pncp_enums import PNCPFileSource
from app.procurement import (
    ExecutionClass,
    FileAcquisitionResult,
    ProcurementAcquisition,
    ProcurementFileService,
    ResourceKind,
)
from app.procurement.transport import PNCPMetadataTransport


class FileEnrichmentService:
    """Legacy response projection over the deep Procurement file interface."""

    def __init__(
        self,
        procurement_files: ProcurementFileService | None = None,
        db: Session | None = None,
        *,
        pncp_client=None,
    ) -> None:
        if db is None:
            raise ValueError("FileEnrichmentService requer uma sessão de banco")
        if procurement_files is None and pncp_client is not None:
            acquisition = ProcurementAcquisition(PNCPMetadataTransport(pncp_client))
            procurement_files = ProcurementFileService(acquisition)
        self._procurement_files = procurement_files or ProcurementFileService()
        self._db = db

    def enrich_candidate_files(self, candidate) -> List[Dict[str, Any]]:
        """Preserve the historical list response while Procurement owns acquisition."""
        return self.enrich_candidate_files_result(candidate).public_files()

    def enrich_candidate_files_result(self, candidate) -> FileAcquisitionResult:
        candidate_id = candidate.id
        workspace_id = candidate.workspace_id
        numero_controle_pncp = candidate.numero_controle_pncp
        include_related = bool(candidate.tem_resultado)
        legacy = self._legacy_files(candidate)
        # Candidate projection reads may have opened a request transaction.
        # Procurement can perform remote acquisition without retaining it.
        if self._db.in_transaction():
            self._db.rollback()
        result = self._procurement_files.list_files(
            self._db,
            numero_controle_pncp,
            include_related=include_related,
            execution_class=ExecutionClass.FOREGROUND,
            legacy_files=legacy,
        )
        persisted_candidate = self._db.get(WorkspaceCandidate, candidate_id)
        if persisted_candidate is not None and persisted_candidate.workspace_id != workspace_id:
            persisted_candidate = None
        if persisted_candidate is not None:
            self._project_complete_sources(persisted_candidate, result, legacy)
        return result

    @staticmethod
    def _read_cache(raw_json: Optional[str]) -> List[Dict[str, Any]]:
        if not raw_json:
            return []
        try:
            data = json.loads(raw_json)
        except (json.JSONDecodeError, TypeError):
            return []
        return data if isinstance(data, list) else []

    def _legacy_files(self, candidate) -> dict[PNCPFileSource, list[dict[str, Any]]]:
        legacy: dict[PNCPFileSource, list[dict[str, Any]]] = {}
        for attr, source in (
            ("arquivos_json", PNCPFileSource.compra),
            ("atas_json", PNCPFileSource.ata),
            ("contratos_json", PNCPFileSource.contrato),
        ):
            raw = getattr(candidate, attr, None)
            if raw is not None:
                parsed = self._read_cache(raw)
                if self._procurement_files.is_verified_legacy_projection(
                    source, parsed
                ):
                    legacy[source] = parsed
        return legacy

    @staticmethod
    def _source_complete(result: FileAcquisitionResult, source: PNCPFileSource) -> bool:
        if source == PNCPFileSource.compra:
            resource = result.resources.get(ResourceKind.CONTRATACAO_FILES.value)
            return bool(resource and resource.usable)

        entity_kind = (
            ResourceKind.ATA_ENTITIES
            if source == PNCPFileSource.ata
            else ResourceKind.CONTRATO_ENTITIES
        )
        file_kind = (
            ResourceKind.ATA_FILES
            if source == PNCPFileSource.ata
            else ResourceKind.CONTRATO_FILES
        )
        entity_result = result.resources.get(entity_kind.value)
        if not entity_result or not entity_result.usable:
            return False
        file_results = [
            resource
            for resource in result.resources.values()
            if resource.ref.kind == file_kind
        ]
        if entity_result.data in (None, []):
            return True
        return bool(file_results) and all(resource.usable for resource in file_results)

    @staticmethod
    def _legacy_projection(
        result: FileAcquisitionResult, source: PNCPFileSource
    ) -> list[dict[str, Any]]:
        projected = []
        for item in result.files:
            if item.get("source") != source.name:
                continue
            raw = dict(item)
            document_id = raw.pop("pncp_document_id", None)
            raw.pop("source", None)
            raw.pop("source_type", None)
            if source == PNCPFileSource.compra:
                raw.pop("source_entity_id", None)
            raw.pop("tipo_documento_nome", None)
            raw["id"] = document_id
            projected.append(raw)
        return projected

    def _project_complete_sources(
        self,
        candidate,
        result: FileAcquisitionResult,
        legacy: dict[PNCPFileSource, list[dict[str, Any]]],
    ) -> None:
        changed = False
        for source, attr, fetched_attr in (
            (PNCPFileSource.compra, "arquivos_json", "arquivos_fetched_at"),
            (PNCPFileSource.ata, "atas_json", "atas_fetched_at"),
            (PNCPFileSource.contrato, "contratos_json", "contratos_fetched_at"),
        ):
            raw_cache = getattr(candidate, attr, None)
            has_existing_payload = bool(
                raw_cache
                and (
                    not isinstance(raw_cache, str)
                    or raw_cache.strip() not in {"", "[]"}
                )
            )
            if (
                source in legacy
                or has_existing_payload
                or not self._source_complete(result, source)
            ):
                continue
            setattr(
                candidate,
                attr,
                json.dumps(self._legacy_projection(result, source), ensure_ascii=False),
            )
            setattr(candidate, fetched_attr, datetime.now(timezone.utc))
            changed = True
        if changed:
            self._db.commit()
