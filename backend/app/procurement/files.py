from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Optional

from sqlalchemy.orm import Session

from app.integrations.pncp_enums import CompositeFileId, PNCPFileSource, get_tipo_documento_nome
from app.procurement.identity import DocumentRef
from app.procurement.acquisition import (
    ExecutionClass,
    HydrationResult,
    ProcurementAcquisition,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
    get_procurement_acquisition,
)


_SOURCE_KIND = {
    PNCPFileSource.compra: ResourceKind.CONTRATACAO_FILES,
    PNCPFileSource.ata: ResourceKind.ATA_FILES,
    PNCPFileSource.contrato: ResourceKind.CONTRATO_FILES,
}

_ENTITY_KIND = {
    PNCPFileSource.ata: ResourceKind.ATA_ENTITIES,
    PNCPFileSource.contrato: ResourceKind.CONTRATO_ENTITIES,
}


@dataclass(frozen=True)
class FileAcquisitionResult:
    files: list[dict[str, Any]]
    resources: Mapping[str, ResourceResult]
    legacy_sources: frozenset[str] = frozenset()

    @property
    def errors(self) -> dict[str, str]:
        return {
            key: result.error
            for key, result in self.resources.items()
            if result.error
        }

    @property
    def state(self) -> str:
        states = {result.state for result in self.resources.values()}
        if ResourceState.FAILED in states:
            return "partial" if self.files else "failed"
        if ResourceState.STALE in states:
            return "stale"
        if self.legacy_sources and not self.resources:
            return "legacy"
        return "fresh"

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "resources": {
                key: result.state.value for key, result in self.resources.items()
            },
            "legacy_sources": sorted(self.legacy_sources),
            "errors": self.errors,
        }

    def public_files(self) -> list[dict[str, Any]]:
        private = {"source_type", "source_entity_id", "pncp_document_id"}
        return [
            {key: value for key, value in item.items() if key not in private}
            for item in self.files
        ]

    def focus_files(self) -> list[dict[str, Any]]:
        private = {"source_entity_id", "pncp_document_id"}
        return [
            {key: value for key, value in item.items() if key not in private}
            for item in self.files
        ]

    def latest_fetched_at(self, source: PNCPFileSource) -> Optional[datetime]:
        kind = _SOURCE_KIND[source]
        values = [
            result.fetched_at
            for result in self.resources.values()
            if result.ref.kind == kind and result.fetched_at is not None
        ]
        return max(values) if values else None


class ProcurementFileService:
    """Owned file discovery/identity interface built on Procurement hydration."""

    def __init__(self, acquisition: ProcurementAcquisition | None = None):
        self._acquisition = acquisition or get_procurement_acquisition()

    def list_files(
        self,
        db: Session,
        numero_controle_pncp: str,
        *,
        include_related: bool = True,
        execution_class: ExecutionClass = ExecutionClass.FOREGROUND,
        legacy_files: Mapping[PNCPFileSource, list[dict[str, Any]]] | None = None,
        prior_hydration: HydrationResult | None = None,
    ) -> FileAcquisitionResult:
        """Discover files, reusing earlier acquisitions from this assembly only."""
        if prior_hydration is not None and prior_hydration.numero_controle_pncp != numero_controle_pncp:
            raise ValueError("Prior hydration belongs to another contratação")
        acquired = dict(prior_hydration.resources) if prior_hydration is not None else {}
        legacy_files = {
            source: values
            for source, values in dict(legacy_files or {}).items()
            if self.is_verified_legacy_projection(source, values)
        }
        resources: dict[str, ResourceResult] = {}
        collected: list[dict[str, Any]] = []

        def acquire(refs: list[ResourceRef | ResourceKind]) -> HydrationResult:
            refs = list(dict.fromkeys(
                item if isinstance(item, ResourceRef) else ResourceRef(item) for item in refs
            ))
            missing = [
                ref for ref in refs
                if ref.key not in acquired or acquired[ref.key].state == ResourceState.UNATTEMPTED
            ]
            if missing:
                hydrated = self._acquisition.hydrate(
                    db,
                    numero_controle_pncp,
                    missing,
                    execution_class=execution_class,
                )
                acquired.update(hydrated.resources)
            snapshot = HydrationResult(numero_controle_pncp, acquired)
            return HydrationResult(numero_controle_pncp, {ref.key: snapshot.get(ref) for ref in refs})

        initial_refs: list[ResourceRef | ResourceKind] = []
        if PNCPFileSource.compra not in legacy_files:
            initial_refs.append(ResourceKind.CONTRATACAO_FILES)
        if include_related:
            if (
                PNCPFileSource.ata not in legacy_files
                or PNCPFileSource.contrato not in legacy_files
            ):
                initial_refs.append(ResourceKind.ATA_ENTITIES)
            if PNCPFileSource.contrato not in legacy_files:
                initial_refs.append(ResourceKind.CONTRATO_ENTITIES)

        if initial_refs:
            initial = acquire(initial_refs)
            resources.update(initial.resources)

        if PNCPFileSource.compra in legacy_files:
            collected.extend(
                self._normalize_files(
                    legacy_files[PNCPFileSource.compra],
                    PNCPFileSource.compra,
                    numero_controle_pncp,
                    legacy=True,
                )
            )
        else:
            result = resources.get(ResourceKind.CONTRATACAO_FILES.value)
            if result and result.usable and isinstance(result.data, list):
                collected.extend(
                    self._normalize_files(
                        result.data,
                        PNCPFileSource.compra,
                        numero_controle_pncp,
                    )
                )

        for source in (PNCPFileSource.ata, PNCPFileSource.contrato):
            if source in legacy_files:
                collected.extend(
                    self._normalize_files(
                        legacy_files[source], source, None, legacy=True
                    )
                )

        ata_entities: list[Any] = []
        if include_related:
            ata_result = resources.get(ResourceKind.ATA_ENTITIES.value)
            if ata_result and ata_result.usable and isinstance(ata_result.data, list):
                ata_entities = ata_result.data

        ata_refs: list[ResourceRef] = []
        if include_related:
            for entity in ata_entities:
                ata_id = self._entity_id(entity, PNCPFileSource.ata)
                if not ata_id:
                    continue
                if PNCPFileSource.ata not in legacy_files:
                    ata_refs.append(ResourceRef(ResourceKind.ATA_FILES, entity_id=ata_id))
                if PNCPFileSource.contrato not in legacy_files:
                    ata_refs.append(ResourceRef(ResourceKind.ATA_CONTRACTS, entity_id=ata_id))

        if ata_refs:
            ata_related = acquire(ata_refs)
            resources.update(ata_related.resources)
            for result in ata_related.resources.values():
                if (
                    result.ref.kind == ResourceKind.ATA_FILES
                    and result.usable
                    and isinstance(result.data, list)
                ):
                    collected.extend(
                        self._normalize_files(
                            result.data,
                            PNCPFileSource.ata,
                            result.ref.entity_id,
                        )
                    )

        contract_ids: list[str] = []
        seen_contract_ids: set[str] = set()

        def add_contract_entities(values: Any) -> None:
            if not isinstance(values, list):
                return
            for entity in values:
                contract_id = self._entity_id(entity, PNCPFileSource.contrato)
                if contract_id and contract_id not in seen_contract_ids:
                    seen_contract_ids.add(contract_id)
                    contract_ids.append(contract_id)

        if include_related and PNCPFileSource.contrato not in legacy_files:
            direct_contracts = resources.get(ResourceKind.CONTRATO_ENTITIES.value)
            if direct_contracts and direct_contracts.usable:
                add_contract_entities(direct_contracts.data)
            for result in resources.values():
                if result.ref.kind == ResourceKind.ATA_CONTRACTS and result.usable:
                    add_contract_entities(result.data)

        contract_file_refs = [
            ResourceRef(ResourceKind.CONTRATO_FILES, entity_id=contract_id)
            for contract_id in contract_ids
        ]
        if contract_file_refs:
            contract_files = acquire(contract_file_refs)
            resources.update(contract_files.resources)
            for result in contract_files.resources.values():
                if result.usable and isinstance(result.data, list):
                    collected.extend(
                        self._normalize_files(
                            result.data,
                            PNCPFileSource.contrato,
                            result.ref.entity_id,
                        )
                    )

        files = self._deduplicate_and_assign_ids(collected)
        return FileAcquisitionResult(
            files=files,
            resources=resources,
            legacy_sources=frozenset(source.name for source in legacy_files),
        )

    def list_entity_files(
        self,
        db: Session,
        numero_controle_pncp: str,
        *,
        source: PNCPFileSource,
        entity_id: str,
        execution_class: ExecutionClass = ExecutionClass.FOREGROUND,
    ) -> FileAcquisitionResult:
        """Acquire one related entity's file metadata without hydrating siblings."""
        if source == PNCPFileSource.compra:
            raise ValueError("list_entity_files requires ata or contrato source")
        entity_id = str(entity_id or "").strip()
        if not entity_id:
            raise ValueError("entity_id is required")

        ref = ResourceRef(_SOURCE_KIND[source], entity_id=entity_id)
        hydration = self._acquisition.hydrate(
            db,
            numero_controle_pncp,
            [ref],
            execution_class=execution_class,
        )
        result = hydration.resources.get(ref.key)
        normalized: list[dict[str, Any]] = []
        if result and result.usable and isinstance(result.data, list):
            normalized = self._normalize_files(result.data, source, entity_id)
        return FileAcquisitionResult(
            files=self._deduplicate_and_assign_ids(normalized),
            resources=hydration.resources,
        )

    @staticmethod
    def resolve_file(files: list[dict[str, Any]], raw_id: str | int) -> Optional[dict[str, Any]]:
        raw = str(raw_id)
        exact = [item for item in files if str(item.get("id")) == raw]
        if len(exact) == 1:
            return exact[0]
        try:
            parsed = CompositeFileId.from_str(raw)
        except ValueError:
            try:
                document_id = int(raw)
            except (TypeError, ValueError):
                return None
            matches = [
                item
                for item in files
                if item.get("source_type") == PNCPFileSource.compra.value
                and item.get("pncp_document_id") == document_id
            ]
            return matches[0] if len(matches) == 1 else None
        matches = [
            item
            for item in files
            if item.get("source") == parsed.source.name
            and item.get("pncp_document_id") == parsed.pncp_id
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def document_ref(numero_controle_pncp: str, item: Mapping[str, Any]) -> DocumentRef:
        document_id = ProcurementFileService._document_id(item)
        parsed_source: PNCPFileSource | None = None
        if document_id is None and item.get("id") is not None:
            try:
                parsed = CompositeFileId.from_str(item.get("id"))
                document_id = parsed.pncp_id
                parsed_source = parsed.source
            except ValueError:
                pass
        if document_id is None:
            raise ValueError("Documento PNCP sem identificador materializável")
        source = PNCPFileSource(
            item.get("source_type")
            or item.get("source")
            or parsed_source
            or PNCPFileSource.compra.value
        )
        name = (
            item.get("titulo")
            or item.get("nomeArquivo")
            or item.get("name")
            or item.get("filename")
            or item.get("nome")
            or item.get("nome_arquivo")
        )
        url = item.get("url") or item.get("uri") or item.get("download_url")
        source_entity_id = (
            str(item.get("source_entity_id"))
            if item.get("source_entity_id")
            else None
        )
        if source != PNCPFileSource.compra and source_entity_id is None:
            raise ValueError(
                f"Documento {source.name} sem identidade da entidade PNCP de origem"
            )
        return DocumentRef(
            numero_controle_pncp=numero_controle_pncp,
            document_id=document_id,
            source=source,
            source_entity_id=source_entity_id,
            name=str(name) if name else None,
            url=str(url) if url else None,
        )

    @staticmethod
    def resolve_document_ref(
        numero_controle_pncp: str,
        files: list[dict[str, Any]],
        raw_id: str | int,
    ) -> DocumentRef:
        selected = ProcurementFileService.resolve_file(files, raw_id)
        if selected is not None:
            return ProcurementFileService.document_ref(numero_controle_pncp, selected)
        try:
            parsed = CompositeFileId.from_str(raw_id)
            source = parsed.source
            document_id = parsed.pncp_id
        except ValueError:
            try:
                source = PNCPFileSource.compra
                document_id = int(str(raw_id))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid arquivo format: '{raw_id}'. Expected 'source__id' "
                    "(e.g., 'ata__101') or integer."
                ) from exc
        if source != PNCPFileSource.compra:
            raise ValueError(
                f"Documento {source.name} '{raw_id}' não foi encontrado com "
                "a identidade da entidade PNCP de origem"
            )
        return DocumentRef(
            numero_controle_pncp=numero_controle_pncp,
            document_id=document_id,
            source=source,
        )

    @classmethod
    def is_verified_legacy_projection(
        cls,
        source: PNCPFileSource,
        values: Any,
    ) -> bool:
        """Accept legacy lists only when every attachment is materializable."""
        if not isinstance(values, list) or not values:
            return False
        for item in values:
            if not isinstance(item, Mapping) or cls._document_id(item) is None:
                return False
            if source != PNCPFileSource.compra and not item.get("source_entity_id"):
                return False
        return True

    @staticmethod
    def _entity_id(entity: Any, source: PNCPFileSource) -> Optional[str]:
        if not isinstance(entity, Mapping):
            return None
        keys = (
            (
                "numeroControlePNCPAta",
                "numeroControlePNCP",
                "numero_controle_pncp_ata",
                "numero_controle_pncp",
            )
            if source == PNCPFileSource.ata
            else (
                "numeroControlePNCP",
                "numero_controle_pncp",
                "numeroControlePNCPContrato",
            )
        )
        for key in keys:
            value = entity.get(key)
            if value:
                return str(value)
        return None

    @staticmethod
    def _document_id(item: Mapping[str, Any]) -> Optional[int]:
        value = (
            item.get("pncp_document_id")
            or item.get("sequencial_documento")
            or item.get("sequencialDocumento")
            or item.get("id_documento")
            or item.get("idDocumento")
            or item.get("id")
        )
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _normalize_files(
        raw_files: list[Any],
        source: PNCPFileSource,
        entity_id: Optional[str],
        *,
        legacy: bool = False,
    ) -> list[dict[str, Any]]:
        normalized = []
        for raw in raw_files:
            if not isinstance(raw, Mapping):
                continue
            item = dict(raw)
            item.pop("tag", None)
            document_id = ProcurementFileService._document_id(item)
            item["source"] = source.name
            item["source_type"] = source.value
            item["source_entity_id"] = entity_id or (
                str(item.get("source_entity_id"))
                if item.get("source_entity_id")
                else None
            )
            item["pncp_document_id"] = document_id
            item["_legacy_projection"] = legacy
            item["tipo_documento_nome"] = get_tipo_documento_nome(
                item.get("tipo_documento_id")
                if item.get("tipo_documento_id") is not None
                else item.get("tipoDocumentoId")
            )
            normalized.append(item)
        return normalized

    @staticmethod
    def _deduplicate_and_assign_ids(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
        deep_pairs = {
            (item.get("source"), item.get("pncp_document_id"))
            for item in files
            if not item.get("_legacy_projection") and item.get("pncp_document_id") is not None
        }
        exact_seen: set[tuple[Any, Any, Any]] = set()
        filtered: list[dict[str, Any]] = []
        for item in files:
            pair = (item.get("source"), item.get("pncp_document_id"))
            if item.get("_legacy_projection") and pair in deep_pairs:
                continue
            exact = (
                item.get("source"),
                item.get("source_entity_id"),
                item.get("pncp_document_id"),
            )
            if exact in exact_seen:
                continue
            exact_seen.add(exact)
            filtered.append(item)

        group_counts: dict[tuple[Any, Any], int] = {}
        for item in filtered:
            pair = (item.get("source"), item.get("pncp_document_id"))
            group_counts[pair] = group_counts.get(pair, 0) + 1

        result = []
        for item in filtered:
            source = str(item.get("source") or "compra")
            document_id = item.get("pncp_document_id")
            pair = (source, document_id)
            if document_id is None:
                seed = str(item.get("url") or item.get("uri") or item.get("titulo") or item)
                suffix = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
                public_id = f"{source}__unknown_{suffix}"
            elif group_counts[pair] == 1:
                public_id = f"{source}__{document_id}"
            else:
                entity = str(item.get("source_entity_id") or "legacy")
                token = hashlib.sha1(entity.encode("utf-8")).hexdigest()[:10]
                public_id = f"{source}__{token}__{document_id}"
            projected = dict(item)
            projected["id"] = public_id
            projected.pop("_legacy_projection", None)
            result.append(projected)
        return result
