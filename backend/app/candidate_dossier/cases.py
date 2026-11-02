"""Canonical focused Candidate Dossier application cases.

The Dossier is an ephemeral, read-only composition. Workspace Core,
Procurement and capability-owned research stores remain authoritative; this
module owns only coherent assembly and bounded caller projections.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.integrations.pncp import canonicalizar_numero_controle_compra
from app.integrations.pncp_enums import PNCPFileSource
from app.price_research import PriceResearchCases
from app.procurement import (
    DocumentSizeLimitExceeded,
    ExecutionClass,
    FileAcquisitionResult,
    HydrationResult,
    ProcurementAcquisition,
    ProcurementArchiveManifestService,
    ProcurementDocumentService,
    ProcurementFileService,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
    get_procurement_acquisition,
)
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core import (
    AuthorizationPolicy,
    CandidateDecisionCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)

from .models import (
    ArchiveManifestPage,
    ArchiveManifestQuery,
    CandidateDetailProjection,
    CandidateDossier,
    DossierSection,
    FocusPacket,
    SectionState,
    safe_list,
    safe_mapping,
)


class ReferentialRevisionConflict(RuntimeError):
    """Retryable failure raised instead of returning mixed-revision content."""


class SourceIdentityConflict(RuntimeError):
    """Raised when hydrated source facts belong to another PNCP identity."""


class CandidateDossierNotFound(LookupError):
    """Raised when the requested Workspace candidate cannot be resolved in scope."""


class ProjectionBudgetExceeded(RuntimeError):
    """Raised when mandatory projection identity cannot fit the configured budget."""


class CandidateDossierCases:
    """Small intent-specific seam for all supported focused candidate reads."""

    DEFAULT_FOCUS_PACKET_MAX_BYTES = 128 * 1024
    DEFAULT_CANDIDATE_DETAIL_MAX_BYTES = 256 * 1024
    DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES = 500 * 1024 * 1024
    ARCHIVE_PROJECTION_MEMBER_LIMIT = 100

    def __init__(
        self,
        *,
        policy: AuthorizationPolicy | None = None,
        procurement_acquisition: ProcurementAcquisition | None = None,
        procurement_files: ProcurementFileService | None = None,
        procurement_documents: ProcurementDocumentService | None = None,
        archive_manifests: ProcurementArchiveManifestService | None = None,
        decision_service: CandidateDecisionService | None = None,
        price_evidence_service: PriceEvidenceService | None = None,
        workspace_cases: WorkspaceLifecycleCases | None = None,
        decision_cases: CandidateDecisionCases | None = None,
        price_research_cases: PriceResearchCases | None = None,
        focus_packet_max_bytes: int = DEFAULT_FOCUS_PACKET_MAX_BYTES,
        candidate_detail_max_bytes: int = DEFAULT_CANDIDATE_DETAIL_MAX_BYTES,
        focus_download_limit_bytes: int = DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES,
        revision_recheck_limit: int = 2,
    ) -> None:
        if min(
            focus_packet_max_bytes,
            candidate_detail_max_bytes,
            focus_download_limit_bytes,
        ) < 1:
            raise ValueError("Candidate Dossier byte limits must be positive")
        if revision_recheck_limit < 0:
            raise ValueError("revision_recheck_limit must be non-negative")
        acquisition = procurement_acquisition or get_procurement_acquisition()
        resolved_policy = policy or PermitAllAuthorizationPolicy()
        decisions = decision_service or CandidateDecisionService()
        referentials = ReferentialRevisionService(decisions)
        self._policy = resolved_policy
        self._procurement = acquisition
        self._files = procurement_files or ProcurementFileService(acquisition)
        self._documents = procurement_documents or ProcurementDocumentService()
        self._archive_manifests = archive_manifests or ProcurementArchiveManifestService()
        self._workspace_cases = workspace_cases or WorkspaceLifecycleCases(
            WorkspaceCoreService(decision_service=decisions),
            resolved_policy,
            referentials,
        )
        self._decision_cases = decision_cases or CandidateDecisionCases(
            decisions,
            resolved_policy,
            referentials,
        )
        self._price_research_cases = price_research_cases or PriceResearchCases(
            price_evidence_service or PriceEvidenceService(),
            resolved_policy,
            referentials,
        )
        self._focus_packet_max_bytes = focus_packet_max_bytes
        self._candidate_detail_max_bytes = candidate_detail_max_bytes
        self._focus_download_limit_bytes = focus_download_limit_bytes
        self._revision_recheck_limit = revision_recheck_limit

    # ------------------------------------------------------------------
    # Public cases
    # ------------------------------------------------------------------
    def focus_packet(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> FocusPacket:
        dossier = self._assemble(
            db,
            context,
            workspace_id,
            candidate_id,
            action="candidate_dossier.focus",
        )
        return self._focus_projection(dossier)

    def candidate_details(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> CandidateDetailProjection:
        dossier = self._assemble(
            db,
            context,
            workspace_id,
            candidate_id,
            action="candidate_dossier.detail",
        )
        return self._detail_projection(dossier)

    def ata_files_page(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        *,
        ata_pncp_id: str,
        limit: int = 50,
        cursor: Optional[str] = None,
    ) -> dict[str, Any]:
        """List one known ata's files without assembling or widening the Dossier."""
        self._authorize(
            context,
            workspace_id,
            candidate_id,
            action="candidate_dossier.ata_files.read",
        )
        if limit < 1 or limit > 100:
            raise ValueError("ata files limit must be between 1 and 100")
        try:
            offset = int(cursor or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError("ata files cursor must be a non-negative offset") from exc
        if offset < 0:
            raise ValueError("ata files cursor must be a non-negative offset")

        ata_id = str(ata_pncp_id or "").strip()
        if not ata_id:
            raise ValueError("ata_pncp_id is required")
        snapshot = self._source_snapshot(db, context, workspace_id, candidate_id)
        numero_controle_pncp = str(snapshot["numero_controle_pncp"])
        if canonicalizar_numero_controle_compra(ata_id) != numero_controle_pncp:
            raise CandidateDossierNotFound("Ata não pertence ao candidato solicitado")

        occurrence_match = any(
            occurrence.get("source_type") == "ata"
            and str(occurrence.get("source_entity_id") or "") == ata_id
            for occurrence in snapshot.get("discovery_occurrences", [])
            if isinstance(occurrence, Mapping)
        )
        cache_match = False
        if not occurrence_match:
            local = self._procurement.local_state(
                db,
                numero_controle_pncp,
                [ResourceKind.ATA_ENTITIES],
            )
            ata_entities = local.get(ResourceKind.ATA_ENTITIES)
            if ata_entities and ata_entities.usable and isinstance(ata_entities.data, list):
                cache_match = any(
                    self._ata_entity_id(entity) == ata_id
                    for entity in ata_entities.data
                )
        if not occurrence_match and not cache_match:
            raise CandidateDossierNotFound("Ata não encontrada neste candidato")

        if db.in_transaction():
            db.rollback()
        acquired = self._files.list_entity_files(
            db,
            numero_controle_pncp,
            source=PNCPFileSource.ata,
            entity_id=ata_id,
            execution_class=ExecutionClass.FOREGROUND,
        )
        ref = ResourceRef(ResourceKind.ATA_FILES, entity_id=ata_id)
        resource = acquired.resources.get(ref.key)
        files = acquired.public_files()
        page_files = files[offset : offset + limit]
        next_offset = offset + len(page_files)
        next_cursor = str(next_offset) if next_offset < len(files) else None
        freshness = None
        if resource is not None:
            freshness = {
                "fetched_at": (
                    resource.fetched_at.isoformat() if resource.fetched_at is not None else None
                ),
                "attempted_at": (
                    resource.attempted_at.isoformat() if resource.attempted_at is not None else None
                ),
                "from_cache": bool(resource.from_cache),
            }
        return {
            "candidate_id": int(snapshot["candidate_id"]),
            "ata_pncp_id": ata_id,
            "files": page_files,
            "state": (
                resource.state.value if resource is not None else ResourceState.UNATTEMPTED.value
            ),
            "freshness": freshness,
            "total_count": len(files),
            "included_count": len(page_files),
            "omitted_count": max(0, len(files) - len(page_files)),
            "next_cursor": next_cursor,
            "errors": acquired.errors,
        }

    def archive_manifest_page(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        query: ArchiveManifestQuery,
    ) -> ArchiveManifestPage:
        dossier = self._assemble(
            db,
            context,
            workspace_id,
            candidate_id,
            action="candidate_dossier.archive_manifest.read",
        )
        manifests = [
            item
            for item in dossier.archives.value
            if isinstance(item, Mapping)
        ] if isinstance(dossier.archives.value, list) else []
        if query.archive_id is not None:
            manifests = [
                item for item in manifests
                if str(item.get("file_id")) == str(query.archive_id)
            ]

        total_count = sum(self._manifest_total_count(item) for item in manifests)
        indexed_members: list[dict[str, Any]] = []
        summaries: list[dict[str, Any]] = []
        warnings: list[str] = []
        truncated = False
        statuses: set[str] = set()
        for manifest in sorted(manifests, key=lambda item: str(item.get("file_id") or "")):
            statuses.add(str(manifest.get("status") or "unknown"))
            truncated = truncated or bool(manifest.get("truncated"))
            warnings.extend(str(value) for value in manifest.get("warnings", []) if value)
            summaries.append(self._manifest_summary(manifest))
            for member in manifest.get("members", []) or ():
                if not isinstance(member, Mapping):
                    continue
                projected = safe_mapping(member)
                projected.setdefault("archive_id", str(manifest.get("file_id") or ""))
                projected.setdefault("source", manifest.get("source_type"))
                indexed_members.append(projected)

        indexed_members.sort(
            key=lambda item: (
                str(item.get("archive_id") or ""),
                str(item.get("path") or ""),
            )
        )
        matched = [item for item in indexed_members if self._member_matches(item, query)]
        offset = int(query.cursor or 0)
        page_members = matched[offset : offset + query.limit]
        next_offset = offset + len(page_members)
        next_cursor = str(next_offset) if next_offset < len(matched) else None
        status = self._manifest_page_status(statuses)
        return ArchiveManifestPage(
            members=page_members,
            total_count=total_count,
            matched_count=len(matched),
            included_count=len(page_members),
            omitted_count=max(0, len(matched) - len(page_members)),
            page=(offset // query.limit) + 1,
            next_cursor=next_cursor,
            status=status,
            truncated=truncated,
            summaries=summaries,
            warnings=warnings[:100],
        )

    # ------------------------------------------------------------------
    # Assembly lifecycle
    # ------------------------------------------------------------------
    def _assemble(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        *,
        action: str,
    ) -> CandidateDossier:
        self._authorize(context, workspace_id, candidate_id, action=action)
        initial = self._source_snapshot(db, context, workspace_id, candidate_id)
        if db.in_transaction():
            db.rollback()

        hydration = self._procurement.hydrate(
            db,
            initial["numero_controle_pncp"],
            [
                ResourceKind.METADATA,
                ResourceKind.ITEMS,
                ResourceKind.ATA_ENTITIES,
                ResourceKind.CONTRATO_ENTITIES,
            ],
            execution_class=ExecutionClass.FOREGROUND,
        )
        self._validate_source_identity(initial["numero_controle_pncp"], hydration)
        allow_related_remote = not self._systemic_detail_family_failure(hydration)
        ata_supplements = self._hydrate_ata_supplements(
            db,
            initial["numero_controle_pncp"],
            hydration,
            allow_remote=allow_related_remote,
        )
        legacy_files = self._legacy_file_sources(initial)
        # Access to detached/test snapshot values or owner-side bookkeeping may
        # reopen a transaction after the first hydration. Every independent
        # remote-capable owner call gets the same no-long-transaction guard.
        if db.in_transaction():
            db.rollback()
        file_result = self._files.list_files(
            db,
            initial["numero_controle_pncp"],
            include_related=True,
            execution_class=ExecutionClass.FOREGROUND,
            legacy_files=legacy_files,
            allow_remote=allow_related_remote,
        )
        source_sections = self._source_sections(initial, hydration, file_result)
        ata_entities_section = source_sections["atas"]
        source_sections["atas"] = self._ata_section_with_supplements(
            ata_entities_section,
            ata_supplements,
        )
        source_sections["contratos"] = self._contracts_with_ata_links(
            source_sections["contratos"],
            source_sections["atas"],
            ata_entities=ata_entities_section,
            resources=ata_supplements,
        )
        normalized_files = [self._normalized_file(item) for item in file_result.files]
        archive_manifests, normalized_files, archive_section = self._focused_archives(
            db,
            initial["numero_controle_pncp"],
            normalized_files,
        )
        source_sections["files"] = replace(source_sections["files"], value=normalized_files)
        source_sections["archives"] = archive_section

        # Source facts are revision- and capability-neutral. Only the local,
        # revision-dependent half is rebuilt if the active revision moves.
        for recheck in range(self._revision_recheck_limit + 1):
            local = self._local_snapshot(db, context, workspace_id, candidate_id)
            dossier = self._compose_dossier(
                initial,
                local,
                source_sections,
                archive_manifests,
            )
            if db.in_transaction():
                db.rollback()
            current_revision = self._current_revision(
                db, context, workspace_id, candidate_id
            )
            if db.in_transaction():
                db.rollback()
            if current_revision == local["active_referential_revision"]:
                return dossier
            if recheck >= self._revision_recheck_limit:
                raise ReferentialRevisionConflict(
                    "Referential Revision changed during Candidate Dossier assembly; retry"
                )
        raise ReferentialRevisionConflict("Unable to assemble a coherent Referential Revision")

    def _authorize(
        self,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        *,
        action: str,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )

    @staticmethod
    def _json(value: Any, fallback: Any) -> Any:
        if isinstance(value, (dict, list)):
            return value
        if not value:
            return fallback
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return fallback
        return parsed

    def _source_snapshot(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> dict[str, Any]:
        snapshot = self._workspace_cases.candidate_read_snapshot(
            db, context, workspace_id, candidate_id
        )
        if snapshot is None:
            raise CandidateDossierNotFound(
                f"Candidato {candidate_id} não encontrado neste workspace"
            )
        return snapshot

    def _current_revision(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[str]:
        # Membership is deliberately revalidated on every coherence check by
        # the Workspace Core owner before the revision is compared.
        snapshot = self._workspace_cases.candidate_read_snapshot(
            db, context, workspace_id, candidate_id
        )
        if snapshot is None:
            raise CandidateDossierNotFound(
                f"Candidato {candidate_id} não encontrado neste workspace"
            )
        revision = snapshot.get("active_referential_revision")
        return str(revision) if revision is not None else None

    def _local_snapshot(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> dict[str, Any]:
        snapshot = self._workspace_cases.candidate_read_snapshot(
            db, context, workspace_id, candidate_id
        )
        if snapshot is None:
            raise CandidateDossierNotFound(
                f"Candidato {candidate_id} não encontrado neste workspace"
            )
        revision_id = snapshot.get("active_referential_revision")
        revision = snapshot.get("referential")
        if revision_id is not None and not isinstance(revision, Mapping):
            raise ReferentialRevisionConflict(
                f"Active Referential Revision {revision_id} has no immutable snapshot"
            )

        decision_result = self._decision_cases.get(
            db, context, workspace_id, candidate_id
        )
        decision_payload = decision_result.get("state") or {
            "candidate_id": candidate_id,
            "user_disposition": "neutral",
        }
        evidence = self._candidate_evidence(
            db,
            context,
            workspace_id,
            candidate_id,
            active_revision=revision_id,
        )
        analysis_raw = self._json(snapshot.get("analise_profunda_json"), None)
        analysis_list = (
            analysis_raw
            if isinstance(analysis_raw, list)
            else [analysis_raw]
            if isinstance(analysis_raw, Mapping)
            else []
        )
        active_capability = str(snapshot.get("active_capability") or "pesquisa_precos")
        return {
            "workspace_id": workspace_id,
            "candidate_id": candidate_id,
            "active_capability": active_capability,
            "active_referential_revision": revision_id,
            "referential": self._referential_payload(revision),
            "decisions": self._mark_decision_freshness(decision_payload, revision_id),
            "extractions": self._structured_extractions(snapshot),
            "evidence": evidence,
            "analyses": safe_list(analysis_list),
            "findings": self._supported_findings(
                analysis_list,
                active_capability=active_capability,
                active_revision=revision_id,
            ),
            "memory": self._trusted_memory(
                snapshot.get("experiential_memory_json"),
                candidate_id=candidate_id,
                active_capability=active_capability,
            ),
        }

    # ------------------------------------------------------------------
    # Source composition
    # ------------------------------------------------------------------
    @staticmethod
    def _validate_source_identity(
        numero_controle_pncp: str, hydration: HydrationResult
    ) -> None:
        result = hydration.get(ResourceKind.METADATA)
        if not result.usable or not isinstance(result.data, Mapping):
            return
        source_identity = result.data.get(
            "numeroControlePNCP", result.data.get("numero_controle_pncp")
        )
        if source_identity is not None and canonicalizar_numero_controle_compra(
            str(source_identity)
        ) != canonicalizar_numero_controle_compra(str(numero_controle_pncp)):
            raise SourceIdentityConflict(
                f"Hydrated PNCP identity {source_identity} does not match {numero_controle_pncp}"
            )

    def _legacy_file_sources(
        self, snapshot: Mapping[str, Any]
    ) -> dict[PNCPFileSource, list[dict[str, Any]]]:
        result: dict[PNCPFileSource, list[dict[str, Any]]] = {}
        for key, source in (
            ("arquivos_json", PNCPFileSource.compra),
            ("atas_json", PNCPFileSource.ata),
            ("contratos_json", PNCPFileSource.contrato),
        ):
            value = self._json(snapshot.get(key), [])
            if self._files.is_verified_legacy_projection(source, value):
                result[source] = value
        return result

    def _source_sections(
        self,
        snapshot: Mapping[str, Any],
        hydration: HydrationResult,
        file_result: FileAcquisitionResult,
    ) -> dict[str, DossierSection]:
        legacy_metadata = self._json(snapshot.get("metadata_json"), {})
        if not isinstance(legacy_metadata, Mapping):
            legacy_metadata = {}
        legacy_items = legacy_metadata.get("itens", legacy_metadata.get("items", []))
        legacy_items = legacy_items if isinstance(legacy_items, list) else []
        legacy_metadata = {
            key: value
            for key, value in legacy_metadata.items()
            if key not in {"itens", "items"}
        }
        metadata = self._resource_section(
            hydration.get(ResourceKind.METADATA),
            fallback=legacy_metadata,
            expected_type=Mapping,
            source="procurement:metadata",
        )
        items = self._resource_section(
            hydration.get(ResourceKind.ITEMS),
            fallback=legacy_items,
            expected_type=list,
            source="procurement:items",
        )
        atas = self._resource_section(
            hydration.get(ResourceKind.ATA_ENTITIES),
            fallback=[],
            expected_type=list,
            source="procurement:ata_entities",
        )
        contratos = self._resource_section(
            hydration.get(ResourceKind.CONTRATO_ENTITIES),
            fallback=[],
            expected_type=list,
            source="procurement:contrato_entities",
        )
        files = self._file_section(file_result)
        return {
            "metadata": replace(metadata, value=safe_mapping(metadata.value)),
            "items": self._bounded_collection_section(items),
            "atas": self._bounded_collection_section(atas),
            "contratos": self._bounded_collection_section(contratos),
            "files": files,
            "archives": DossierSection(SectionState.EMPTY, []),
        }

    @staticmethod
    def _bounded_collection_section(section: DossierSection) -> DossierSection:
        raw_values = section.value if isinstance(section.value, (list, tuple)) else []
        projected = safe_list(raw_values)
        total_count = max(int(section.total_count or 0), len(raw_values), len(projected))
        omitted_count = max(int(section.omitted_count or 0), total_count - len(projected))
        state = section.state
        if omitted_count and state not in {
            SectionState.FAILED,
            SectionState.DEFERRED,
            SectionState.NOT_AVAILABLE,
        }:
            state = SectionState.PARTIAL
        return replace(
            section,
            state=state,
            value=projected,
            total_count=total_count,
            omitted_count=omitted_count,
            truncated=bool(section.truncated or omitted_count),
        )

    def _hydrate_ata_supplements(
        self,
        db: Session,
        numero_controle_pncp: str,
        hydration: HydrationResult,
        *,
        allow_remote: bool = True,
    ) -> Mapping[str, ResourceResult]:
        ata_result = hydration.get(ResourceKind.ATA_ENTITIES)
        if not ata_result.usable or not isinstance(ata_result.data, list):
            return {}
        refs: list[ResourceRef] = []
        for entity in ata_result.data:
            entity_id = self._ata_entity_id(entity)
            if not entity_id:
                continue
            refs.extend(
                (
                    ResourceRef(ResourceKind.ATA_PARTIES, entity_id=entity_id),
                    ResourceRef(ResourceKind.ATA_CONTRACTS, entity_id=entity_id),
                )
            )
        if not refs:
            return {}
        if db.in_transaction():
            db.rollback()
        if allow_remote:
            related = self._procurement.hydrate(
                db,
                numero_controle_pncp,
                refs,
                execution_class=ExecutionClass.FOREGROUND,
            )
        else:
            related = self._procurement.local_state(db, numero_controle_pncp, refs)
        return related.resources

    @staticmethod
    def _systemic_detail_family_failure(hydration: HydrationResult) -> bool:
        """Stop same-request cascades after multiple PNCP detail refresh failures.

        EMPTY is authoritative and never counts as an outage. STALE only counts
        when it carries a refresh error, preserving usable cached data while
        avoiding another foreground remote cascade during the same open.
        """
        failures = 0
        for kind in (
            ResourceKind.ITEMS,
            ResourceKind.ATA_ENTITIES,
            ResourceKind.CONTRATO_ENTITIES,
        ):
            result = hydration.get(kind)
            if result.state == ResourceState.FAILED or (
                result.state == ResourceState.STALE and result.error
            ):
                failures += 1
        return failures >= 2

    @staticmethod
    def _ata_entity_id(entity: Any) -> Optional[str]:
        if not isinstance(entity, Mapping):
            return None
        for key in (
            "numeroControlePNCP",
            "numeroControlePNCPAta",
            "numero_controle_pncp_ata",
            "numero_controle_pncp",
        ):
            value = entity.get(key)
            if value:
                return str(value)
        return None

    def _ata_section_with_supplements(
        self,
        section: DossierSection,
        resources: Mapping[str, ResourceResult],
    ) -> DossierSection:
        entities = section.value if isinstance(section.value, list) else []
        enriched: list[dict[str, Any]] = []
        related_states: dict[str, str] = {}
        related_errors: dict[str, str] = {}
        errors = list(section.errors)
        for entity in entities:
            if not isinstance(entity, Mapping):
                continue
            projected = dict(entity)
            entity_id = self._ata_entity_id(entity)
            if entity_id:
                parties_ref = ResourceRef(ResourceKind.ATA_PARTIES, entity_id=entity_id)
                contracts_ref = ResourceRef(ResourceKind.ATA_CONTRACTS, entity_id=entity_id)
                parties = resources.get(parties_ref.key)
                contracts = resources.get(contracts_ref.key)
                projected["partes_envolvidas"] = (
                    list(parties.data)
                    if parties and parties.usable and isinstance(parties.data, list)
                    else []
                )
                projected["contratos"] = (
                    list(contracts.data)
                    if contracts and contracts.usable and isinstance(contracts.data, list)
                    else []
                )
                projected["resource_states"] = {
                    "partes_envolvidas": (
                        parties.state.value if parties else ResourceState.UNATTEMPTED.value
                    ),
                    "contratos": (
                        contracts.state.value if contracts else ResourceState.UNATTEMPTED.value
                    ),
                }
                related_states.update(
                    {
                        parties_ref.key: projected["resource_states"]["partes_envolvidas"],
                        contracts_ref.key: projected["resource_states"]["contratos"],
                    }
                )
                resource_errors = {
                    name: str(result.error)
                    for name, result in (
                        ("partes_envolvidas", parties),
                        ("contratos", contracts),
                    )
                    if result and result.error
                }
                if resource_errors:
                    projected["resource_errors"] = resource_errors
                for ref, result in ((parties_ref, parties), (contracts_ref, contracts)):
                    if result and result.error:
                        error = str(result.error)
                        related_errors[ref.key] = error
                        if error not in errors:
                            errors.append(error)
            enriched.append(projected)

        resource_states = {result.state for result in resources.values()}
        state = section.state
        if ResourceState.FAILED in resource_states:
            state = SectionState.PARTIAL if enriched else SectionState.FAILED
        elif ResourceState.STALE in resource_states:
            state = SectionState.STALE
        elif ResourceState.UNATTEMPTED in resource_states:
            state = SectionState.PARTIAL if enriched else SectionState.DEFERRED
        return replace(
            section,
            state=state,
            value=enriched,
            freshness=state.value,
            errors=tuple(errors),
            provenance={
                **dict(section.provenance),
                "related_resources": related_states,
                "related_resource_errors": related_errors,
            },
        )

    def _contracts_with_ata_links(
        self,
        section: DossierSection,
        atas: DossierSection,
        *,
        ata_entities: DossierSection,
        resources: Mapping[str, ResourceResult],
    ) -> DossierSection:
        merged: dict[str, dict[str, Any]] = {}
        related_states: dict[str, str] = {}
        related_errors: list[str] = []

        def contract_id(contract: Mapping[str, Any]) -> str:
            for key in (
                "numeroControlePNCP",
                "numero_controle_pncp",
                "numeroControlePNCPContrato",
            ):
                if contract.get(key):
                    return str(contract[key])
            return json.dumps(safe_mapping(contract), sort_keys=True, default=str)

        for contract in section.value if isinstance(section.value, list) else []:
            if isinstance(contract, Mapping):
                merged[contract_id(contract)] = dict(contract)

        ata_entity_values = (
            ata_entities.value if isinstance(ata_entities.value, list) else []
        )
        for ata in ata_entity_values:
            ata_id = self._ata_entity_id(ata)
            if not ata_id:
                continue
            ref = ResourceRef(ResourceKind.ATA_CONTRACTS, entity_id=ata_id)
            result = resources.get(ref.key)
            related_states[ata_id] = (
                result.state.value if result else ResourceState.UNATTEMPTED.value
            )
            if result and result.error:
                error = str(result.error)
                if error not in related_errors:
                    related_errors.append(error)

        for ata in atas.value if isinstance(atas.value, list) else []:
            if not isinstance(ata, Mapping):
                continue
            ata_id = self._ata_entity_id(ata)
            for contract in ata.get("contratos", []) or ():
                if not isinstance(contract, Mapping):
                    continue
                identity = contract_id(contract)
                projected = merged.setdefault(identity, dict(contract))
                source_ids = list(projected.get("source_ata_ids") or [])
                if ata_id and ata_id not in source_ids:
                    source_ids.append(ata_id)
                projected["source_ata_ids"] = source_ids

        values = list(merged.values())
        direct_state = str(section.freshness or section.state.value)
        ata_entities_state = str(ata_entities.freshness or ata_entities.state.value)
        contributor_states = [
            direct_state,
            ata_entities_state,
            *related_states.values(),
        ]
        usable_states = {"fresh", "empty", "stale"}
        if "stale" in contributor_states:
            state = SectionState.STALE
        elif "failed" in contributor_states:
            state = (
                SectionState.PARTIAL
                if values or any(item in usable_states for item in contributor_states)
                else SectionState.FAILED
            )
        elif any(item in {"unattempted", "deferred"} for item in contributor_states):
            state = (
                SectionState.PARTIAL
                if values or any(item in usable_states for item in contributor_states)
                else SectionState.DEFERRED
            )
        elif values:
            state = SectionState.FRESH
        elif (
            direct_state in {"empty", "fresh"}
            and ata_entities_state in {"empty", "fresh"}
            and all(item in {"empty", "fresh"} for item in related_states.values())
        ):
            state = SectionState.EMPTY
        elif contributor_states and all(
            item == "not_available" for item in contributor_states
        ):
            state = SectionState.NOT_AVAILABLE
        else:
            state = section.state
        errors = list(section.errors)
        for error in ata_entities.errors:
            if error not in errors:
                errors.append(error)
        for error in related_errors:
            if error not in errors:
                errors.append(error)
        total_count = max(int(section.total_count or 0), len(values))
        omitted_count = max(int(section.omitted_count or 0), total_count - len(values))
        if omitted_count and state not in {
            SectionState.FAILED,
            SectionState.DEFERRED,
            SectionState.NOT_AVAILABLE,
        }:
            state = SectionState.PARTIAL
        return replace(
            section,
            state=state,
            value=values,
            freshness=state.value,
            errors=tuple(errors),
            total_count=total_count,
            omitted_count=omitted_count,
            truncated=bool(section.truncated or omitted_count),
            provenance={
                **dict(section.provenance),
                "contributors": {
                    "direct": direct_state,
                    "ata_entities": ata_entities_state,
                    "atas": related_states,
                },
                "ata_contract_links": sum(
                    len(item.get("source_ata_ids") or []) for item in values
                ),
            },
        )

    @staticmethod
    def _resource_section(
        result: ResourceResult,
        *,
        fallback: Any,
        expected_type: type,
        source: str,
    ) -> DossierSection:
        state_map = {
            ResourceState.FRESH: SectionState.FRESH,
            ResourceState.EMPTY: SectionState.EMPTY,
            ResourceState.STALE: SectionState.STALE,
            ResourceState.FAILED: SectionState.FAILED,
            ResourceState.UNATTEMPTED: SectionState.DEFERRED,
        }
        expected = isinstance(result.data, expected_type)
        if result.state in {ResourceState.FRESH, ResourceState.EMPTY, ResourceState.STALE} and expected:
            value = result.data
            state = state_map[result.state]
        elif result.state in {ResourceState.FAILED, ResourceState.UNATTEMPTED} and fallback:
            value = fallback
            state = SectionState.STALE
        else:
            value = fallback if result.state == ResourceState.UNATTEMPTED and fallback else (
                {} if expected_type is Mapping else []
            )
            state = state_map.get(result.state, SectionState.FAILED)
        errors = (str(result.error),) if result.error else ()
        provenance = {
            "source": source,
            "cache": bool(result.from_cache),
            "legacy_projection": bool(result.legacy_projection),
        }
        return DossierSection(
            state=state,
            value=value,
            freshness=result.state.value,
            provenance=provenance,
            errors=errors,
            total_count=len(value) if isinstance(value, list) else None,
        )

    @staticmethod
    def _file_section(file_result: FileAcquisitionResult) -> DossierSection:
        resource_states = {result.state for result in file_result.resources.values()}
        errors = tuple(str(error) for error in file_result.errors.values() if error)
        if ResourceState.FAILED in resource_states and file_result.files:
            state = SectionState.PARTIAL
        elif ResourceState.FAILED in resource_states:
            state = SectionState.FAILED
        elif ResourceState.STALE in resource_states or file_result.legacy_sources:
            state = SectionState.STALE
        elif not file_result.files and resource_states and resource_states <= {ResourceState.EMPTY}:
            state = SectionState.EMPTY
        elif not resource_states and not file_result.files:
            state = SectionState.DEFERRED
        else:
            state = SectionState.FRESH
        return DossierSection(
            state=state,
            value=[],
            freshness=file_result.state,
            provenance={
                "source": "procurement:files",
                "legacy_sources": sorted(file_result.legacy_sources),
                # Preserve the bounded public acquisition status so legacy
                # callers can project their historical freshness contract
                # without re-running or re-owning file acquisition logic.
                "file_acquisition": file_result.status(),
            },
            errors=errors,
            total_count=len(file_result.files),
        )

    @staticmethod
    def _normalized_file(item: Any) -> dict[str, Any]:
        if not isinstance(item, Mapping):
            return {}
        value = safe_mapping(item)
        aliases = {
            "name": ("name", "filename", "nome", "nome_arquivo", "titulo", "nomeArquivo"),
            "type": ("type", "file_type", "detected_type", "tipo", "tipo_documento_nome"),
            "original_size": (
                "original_size",
                "size_bytes",
                "file_size_bytes",
                "file_size",
                "tamanho_original",
                "size",
            ),
            "compressed_size": ("compressed_size", "compressed_bytes", "tamanho_comprimido"),
            "expanded_size": ("expanded_size", "expanded_bytes", "tamanho_expandido"),
            "page_count": ("page_count", "pages", "paginas", "paginas_processadas"),
            "hash": ("hash", "sha256", "checksum"),
            "cache_state": ("cache_state", "cache", "estado_cache"),
        }
        for canonical, names in aliases.items():
            if value.get(canonical) is not None:
                continue
            for name in names:
                if value.get(name) is not None:
                    value[canonical] = value[name]
                    break
        if value.get("id") is not None:
            value["id"] = str(value["id"])
        return value

    @staticmethod
    def _archive_type(item: Mapping[str, Any]) -> Optional[str]:
        for key in (
            "name",
            "filename",
            "titulo",
            "nomeArquivo",
            "url",
            "uri",
        ):
            raw = item.get(key)
            if not raw:
                continue
            suffix = Path(urlsplit(str(raw)).path).suffix.lower()
            kind = {".zip": "zip", ".rar": "rar", ".7z": "7z"}.get(suffix)
            if kind:
                return kind
        mime = str(item.get("mime_type") or item.get("type") or "").lower()
        return {
            "application/zip": "zip",
            "application/x-7z-compressed": "7z",
            "application/vnd.rar": "rar",
            "application/x-rar-compressed": "rar",
        }.get(mime)

    @staticmethod
    def _archive_source_url(item: Mapping[str, Any]) -> Optional[str]:
        for key in ("url", "uri", "download_url", "link"):
            value = item.get(key)
            if isinstance(value, str) and value.lower().startswith(("http://", "https://")):
                return value
        return None

    def _focused_archives(
        self,
        db: Session,
        numero_controle_pncp: str,
        files: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], DossierSection]:
        remaining = self._focus_download_limit_bytes
        manifests: list[dict[str, Any]] = []
        warnings: list[str] = []
        errors: list[str] = []
        any_deferred = False
        any_failed = False
        for item in files:
            archive_type = self._archive_type(item)
            file_id = item.get("id")
            if archive_type is None or not file_id:
                continue
            cached = self._archive_manifests.load(db, numero_controle_pncp, str(file_id))
            if cached is not None:
                manifest = dict(cached)
                source_url = self._archive_source_url(item)
                if source_url:
                    manifest.setdefault("source_url", source_url)
                item["archive_status"] = manifest.get("status")
                item.setdefault("cache_state", "cached")
                manifests.append(manifest)
                continue
            if db.in_transaction():
                db.rollback()
            if remaining <= 0:
                manifest = self._deferred_manifest(item, archive_type, "candidate archive byte limit reached")
                item["archive_status"] = "deferred"
                item["cache_state"] = "deferred"
                manifests.append(manifest)
                warnings.extend(manifest["warnings"])
                any_deferred = True
                continue
            try:
                document_ref = self._files.document_ref(numero_controle_pncp, item)
                max_bytes = min(
                    remaining,
                    self._archive_manifests.policy.max_archive_bytes,
                )
                local_path = self._documents.materialize_bounded(
                    db,
                    document_ref,
                    max_bytes=max_bytes,
                )
                if not local_path:
                    raise OSError("archive could not be materialized")
                local_size = Path(local_path).stat().st_size
                remaining -= local_size
                manifest = self._archive_manifests.index(
                    db,
                    numero_controle_pncp,
                    str(file_id),
                    local_path,
                    source_name=str(item.get("name") or Path(local_path).name),
                    source_type=str(item.get("source_type") or item.get("source") or ""),
                )
                source_url = self._archive_source_url(item)
                if source_url:
                    manifest["source_url"] = source_url
                item["archive_status"] = manifest.get("status")
                item["cache_state"] = "downloaded"
                manifests.append(manifest)
            except DocumentSizeLimitExceeded as exc:
                manifest = self._deferred_manifest(item, archive_type, str(exc))
                item["archive_status"] = "deferred"
                item["cache_state"] = "deferred"
                manifests.append(manifest)
                warnings.extend(manifest["warnings"])
                any_deferred = True
            except Exception as exc:
                # Unexpected cache/filesystem/indexing failures are real
                # failures. Keep the candidate usable, but do not relabel them
                # as an intentional policy deferral.
                manifest = self._failed_manifest(item, archive_type, str(exc))
                item["archive_status"] = "failed"
                item["cache_state"] = "failed"
                manifests.append(manifest)
                errors.extend(manifest["warnings"])
                any_failed = True

        for manifest in manifests:
            status = str(manifest.get("status") or "")
            if status in {"invalid_archive", "inspection_error", "failed"}:
                any_failed = True
                errors.extend(str(value) for value in manifest.get("warnings", []) if value)
            elif status in {"deferred", "unsupported_archive", "encrypted_archive"}:
                any_deferred = True
        if not manifests:
            state = SectionState.EMPTY
        elif any_failed:
            state = SectionState.FAILED
        elif any_deferred:
            state = SectionState.DEFERRED
        else:
            state = SectionState.FRESH
        section = DossierSection(
            state=state,
            value=manifests,
            freshness=state.value,
            provenance={"source": "procurement:archive_manifest"},
            warnings=tuple(warnings[:100]),
            errors=tuple(errors[:100]),
            total_count=sum(self._manifest_total_count(item) for item in manifests),
            truncated=any(bool(item.get("truncated")) for item in manifests),
        )
        return manifests, files, section

    @staticmethod
    def _deferred_manifest(
        item: Mapping[str, Any], archive_type: str, reason: str
    ) -> dict[str, Any]:
        manifest = {
            "file_id": str(item.get("id") or ""),
            "source_name": str(item.get("name") or item.get("titulo") or "archive"),
            "source_type": str(item.get("source_type") or item.get("source") or ""),
            "archive_type": archive_type,
            "status": "deferred",
            "members": [],
            "member_count": 0,
            "indexed_member_count": 0,
            "warnings": [f"archive indexing deferred: {reason}"],
            "truncated": False,
        }
        source_url = CandidateDossierCases._archive_source_url(item)
        if source_url:
            manifest["source_url"] = source_url
        return manifest

    @staticmethod
    def _failed_manifest(
        item: Mapping[str, Any], archive_type: str, reason: str
    ) -> dict[str, Any]:
        manifest = {
            "file_id": str(item.get("id") or ""),
            "source_name": str(item.get("name") or item.get("titulo") or "archive"),
            "source_type": str(item.get("source_type") or item.get("source") or ""),
            "archive_type": archive_type,
            "status": "failed",
            "members": [],
            "member_count": 0,
            "indexed_member_count": 0,
            "warnings": [f"archive indexing failed: {reason}"],
            "truncated": False,
        }
        source_url = CandidateDossierCases._archive_source_url(item)
        if source_url:
            manifest["source_url"] = source_url
        return manifest

    # ------------------------------------------------------------------
    # Workspace/research-owned local sections
    # ------------------------------------------------------------------
    def _candidate_evidence(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        *,
        active_revision: Optional[str],
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for observation in self._price_research_cases.list_observations(
            db, context, workspace_id, candidate_id=candidate_id
        ):
            payload = safe_mapping(observation)
            # Discovery revision is provenance, not the validity of the source
            # fact. The immutable observation remains a current fact.
            payload["freshness"] = "fresh"
            assessments = []
            observation_id = str(payload.get("id") or "")
            for assessment in self._price_research_cases.list_assessments(
                db,
                context,
                workspace_id,
                observation_id=observation_id,
            ):
                projected = safe_mapping(assessment)
                if (
                    active_revision is not None
                    and projected.get("referential_revision") is not None
                    and str(projected["referential_revision"]) != active_revision
                ):
                    projected["freshness"] = "stale"
                    projected["stale"] = True
                else:
                    projected["freshness"] = "fresh"
                assessments.append(projected)
            payload["assessments"] = assessments
            result.append(payload)
        return result

    @classmethod
    def _referential_payload(
        cls, revision: Optional[Mapping[str, Any]]
    ) -> dict[str, Any]:
        if revision is None:
            return {}
        criteria = cls._json(revision.get("criterios_json"), {})
        if not isinstance(criteria, Mapping):
            criteria = {}
        payload: dict[str, Any] = {
            "revision_id": revision.get("revision_id"),
            "research_need": revision.get("descricao_necessidade"),
        }
        aliases = {
            "requirements": ("requirements", "requisitos", "criterios_comparacao"),
            "objective": ("objective", "objetivo"),
            "investigation_concerns": ("investigation_concerns", "preocupacoes_investigacao"),
            "assumptions": ("assumptions", "premissas"),
            "open_questions": ("open_questions", "questoes_abertas", "duvidas"),
        }
        for canonical, names in aliases.items():
            for name in names:
                if name in criteria and criteria[name] not in (None, "", [], {}):
                    payload[canonical] = criteria[name]
                    break
        if criteria.get("objeto") and "object" not in payload:
            payload["object"] = criteria.get("objeto")
        return safe_mapping(payload)

    @staticmethod
    def _mark_decision_freshness(
        payload: Mapping[str, Any], active_revision: Optional[str]
    ) -> dict[str, Any]:
        result = safe_mapping(payload)
        freshness: dict[str, str] = {}
        for dimension, revision_key in (
            ("semantic_triage", "semantic_triage_referential_revision"),
            ("user_disposition", "disposition_referential_revision"),
            ("analysis_lifecycle", "analysis_lifecycle_referential_revision"),
            ("evidence_eligibility", "evidence_eligibility_referential_revision"),
        ):
            revision = result.get(revision_key)
            if active_revision is not None and revision is not None and str(revision) != active_revision:
                freshness[dimension] = "stale"
            else:
                freshness[dimension] = "fresh"
        result["dimension_freshness"] = freshness
        return result

    @classmethod
    def _structured_extractions(cls, snapshot: Mapping[str, Any]) -> list[Any]:
        raw = cls._json(snapshot.get("extracoes_json"), None)
        if raw is None:
            metadata = cls._json(snapshot.get("metadata_json"), {})
            if isinstance(metadata, Mapping):
                raw = metadata.get(
                    "extractions",
                    metadata.get("cached_extractions", metadata.get("extracoes")),
                )
        if raw is None:
            return []
        return safe_list(raw if isinstance(raw, list) else [raw])

    @classmethod
    def _supported_findings(
        cls,
        analyses: Sequence[Any],
        *,
        active_capability: str,
        active_revision: Optional[str],
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for analysis in analyses:
            if not isinstance(analysis, Mapping):
                continue
            raw = analysis.get(
                "focused_findings",
                analysis.get("child_findings", analysis.get("findings", [])),
            )
            if isinstance(raw, Mapping):
                raw = [raw]
            if not isinstance(raw, list):
                continue
            for finding in raw[:64]:
                if not isinstance(finding, Mapping):
                    continue
                status = str(finding.get("status") or "").lower()
                capability = str(finding.get("capability") or "")
                revision = finding.get("referential_revision", finding.get("revision_id"))
                evidence = finding.get("citations", finding.get("evidence"))
                summary = finding.get("summary", finding.get("finding", finding.get("title")))
                if status not in {"supported", "verified", "confirmed"}:
                    continue
                if not capability or capability != active_capability:
                    continue
                if revision is None or not evidence or not isinstance(summary, str) or not summary.strip():
                    continue
                projected = safe_mapping(finding)
                if active_revision is not None and str(revision) != active_revision:
                    projected["freshness"] = "stale"
                    projected["stale"] = True
                else:
                    projected["freshness"] = "fresh"
                result.append(projected)
        return result

    @classmethod
    def _trusted_memory(
        cls,
        raw: Any,
        *,
        candidate_id: int,
        active_capability: str,
    ) -> list[dict[str, Any]]:
        payload = cls._json(raw, None)
        if isinstance(payload, Mapping):
            entries = payload.get("entries", payload.get("memories", []))
        else:
            entries = payload
        if not isinstance(entries, list):
            return []
        result: list[dict[str, Any]] = []
        for entry in entries[:128]:
            if not isinstance(entry, Mapping):
                continue
            if str(entry.get("confirmation_state") or "").lower() != "confirmed":
                continue
            supersession = str(entry.get("supersession_state") or "active").lower()
            if supersession in {"superseded", "revoked", "rejected"}:
                continue
            provenance = entry.get("provenance")
            if not provenance:
                continue
            scoped_candidate = entry.get("candidate_id")
            if scoped_candidate is not None and str(scoped_candidate) != str(candidate_id):
                continue
            capability = entry.get("capability")
            if capability is not None and str(capability) not in {active_capability, "shared"}:
                continue
            scope = entry.get("scope")
            if isinstance(scope, str) and scope not in {
                "shared",
                "workspace",
                "global",
                active_capability,
            }:
                continue
            if isinstance(scope, Mapping):
                scope_candidate = scope.get("candidate_id")
                scope_capability = scope.get("capability")
                if scope_candidate is not None and str(scope_candidate) != str(candidate_id):
                    continue
                if scope_capability is not None and str(scope_capability) not in {
                    active_capability,
                    "shared",
                }:
                    continue
            insight = entry.get("insight", entry.get("instruction"))
            if not isinstance(insight, str) or not insight.strip():
                continue
            allowed = (
                "id",
                "insight",
                "instruction",
                "category",
                "confirmation_state",
                "supersession_state",
                "scope",
                "capability",
                "candidate_id",
                "provenance",
                "created_at",
                "confirmed_at",
            )
            projected = {key: entry[key] for key in allowed if key in entry}
            if "insight" not in projected:
                projected["insight"] = insight
                projected.pop("instruction", None)
            result.append(safe_mapping(projected))
        return result

    def _compose_dossier(
        self,
        source_snapshot: Mapping[str, Any],
        local: Mapping[str, Any],
        source_sections: Mapping[str, DossierSection],
        archive_manifests: list[dict[str, Any]],
    ) -> CandidateDossier:
        metadata_section = source_sections["metadata"]
        metadata = metadata_section.value if isinstance(metadata_section.value, Mapping) else {}
        candidate_payload = {
            "candidate_id": str(source_snapshot["candidate_id"]),
            "id": source_snapshot["candidate_id"],
            "workspace_id": source_snapshot["workspace_id"],
            "numero_controle_pncp": source_snapshot["numero_controle_pncp"],
            "source_identity": f"pncp:{source_snapshot['numero_controle_pncp']}",
            "title": source_snapshot.get("title"),
            "description": source_snapshot.get("description"),
            "orgao_nome": source_snapshot.get("orgao_nome"),
            "uf": source_snapshot.get("uf"),
            "data_publicacao": source_snapshot.get("data_publicacao"),
            "data_encerramento_proposta": source_snapshot.get("data_encerramento_proposta"),
            "modality": metadata.get("modalidadeNome", source_snapshot.get("tipo_documento")),
            "situacao": source_snapshot.get("situacao"),
            "valor_estimado": (
                metadata.get("valorTotalEstimado")
                if metadata.get("valorTotalEstimado") is not None
                else source_snapshot.get("valor_estimado")
            ),
            "valor_homologado": (
                metadata.get("valorTotalHomologado")
                if metadata.get("valorTotalHomologado") is not None
                else source_snapshot.get("valor_homologado")
            ),
            "sigiloso": (
                metadata.get("sigiloso")
                if metadata.get("sigiloso") is not None
                else source_snapshot.get("sigiloso")
            ),
        }
        referential_value = local["referential"]
        revision = local["active_referential_revision"]
        sections = {
            "candidate": DossierSection(
                SectionState.FRESH,
                safe_mapping(candidate_payload),
                freshness="fresh",
                provenance={"owner": "workspace_core", "source": "workspace_candidate"},
            ),
            "metadata": metadata_section,
            "items": source_sections["items"],
            "discovery": self._local_collection_section(
                source_snapshot.get("discovery_occurrences", []),
                "workspace_core:discovery",
            ),
            "atas": source_sections["atas"],
            "contratos": source_sections["contratos"],
            "files": source_sections["files"],
            "archives": replace(source_sections["archives"], value=archive_manifests),
            "referential": DossierSection(
                SectionState.FRESH if revision is not None else SectionState.NOT_AVAILABLE,
                referential_value,
                freshness="fresh" if revision is not None else "not_available",
                provenance={"owner": "workspace_core", "revision": revision},
            ),
            "decisions": DossierSection(
                SectionState.FRESH,
                local["decisions"],
                freshness="fresh",
                provenance={"owner": "workspace_core"},
            ),
            "extractions": self._local_collection_section(
                local["extractions"], "candidate_extractions"
            ),
            "evidence": self._local_collection_section(
                local["evidence"], "price_research"
            ),
            "analyses": self._local_collection_section(
                local["analyses"], "candidate_analysis"
            ),
            "findings": self._local_collection_section(
                local["findings"], f"capability:{local['active_capability']}"
            ),
            "memory": self._local_collection_section(
                local["memory"], "workspace_memory"
            ),
        }
        overall = self._overall_state(sections.values())
        return CandidateDossier(
            workspace_id=str(source_snapshot["workspace_id"]),
            candidate_id=int(source_snapshot["candidate_id"]),
            numero_controle_pncp=str(source_snapshot["numero_controle_pncp"]),
            active_capability=str(local["active_capability"]),
            active_referential_revision=revision,
            assembled_at=datetime.now(timezone.utc).isoformat(),
            overall_state=overall,
            candidate=sections["candidate"],
            metadata=sections["metadata"],
            items=sections["items"],
            discovery=sections["discovery"],
            atas=sections["atas"],
            contratos=sections["contratos"],
            files=sections["files"],
            archives=sections["archives"],
            referential=sections["referential"],
            decisions=sections["decisions"],
            extractions=sections["extractions"],
            evidence=sections["evidence"],
            analyses=sections["analyses"],
            findings=sections["findings"],
            memory=sections["memory"],
        )

    @staticmethod
    def _local_collection_section(value: Any, owner: str) -> DossierSection:
        items = safe_list(value)
        total_count = len(value) if isinstance(value, (list, tuple)) else len(items)
        omitted_count = max(0, total_count - len(items))
        return DossierSection(
            SectionState.PARTIAL
            if omitted_count
            else SectionState.FRESH
            if items
            else SectionState.EMPTY,
            items,
            freshness="fresh" if items else "empty",
            provenance={"owner": owner},
            total_count=total_count,
            omitted_count=omitted_count,
            truncated=bool(omitted_count),
        )

    @staticmethod
    def _overall_state(sections: Sequence[DossierSection]) -> str:
        states = {section.state for section in sections}
        if (
            SectionState.FAILED in states
            or SectionState.DEFERRED in states
            or SectionState.PARTIAL in states
        ):
            return "partial"
        if SectionState.STALE in states:
            return "stale"
        return "fresh"

    # ------------------------------------------------------------------
    # Pure bounded projections
    # ------------------------------------------------------------------
    def _focus_projection(self, dossier: CandidateDossier) -> FocusPacket:
        archive_manifest, archive_omissions = self._bounded_archives(dossier.archives.value)
        sections = {name: section.status() for name, section in dossier.sections.items()}
        if archive_omissions:
            sections["archives"] = self._add_omission(
                sections["archives"], archive_omissions
            )
        packet = FocusPacket(
            candidate=safe_mapping(dossier.candidate.value),
            metadata=safe_mapping(dossier.metadata.value),
            items=safe_list(dossier.items.value),
            discovery=safe_list(dossier.discovery.value),
            atas=safe_list(dossier.atas.value),
            contratos=safe_list(dossier.contratos.value),
            files=safe_list(dossier.files.value),
            archive_manifest=archive_manifest,
            active_referential_revision=dossier.active_referential_revision,
            extractions=safe_list(dossier.extractions.value),
            evidence=safe_list(dossier.evidence.value),
            analyses=safe_list(dossier.analyses.value),
            findings=safe_list(dossier.findings.value),
            freshness={
                name: section.state.value for name, section in dossier.sections.items()
            },
            memory=safe_list(dossier.memory.value),
            active_capability=dossier.active_capability,
            referential=safe_mapping(dossier.referential.value),
            decisions=safe_mapping(dossier.decisions.value),
            sections=sections,
            overall_state=dossier.overall_state,
            omissions={"archives": archive_omissions} if archive_omissions else {},
        )
        return self._fit_focus_packet(packet)

    def _detail_projection(self, dossier: CandidateDossier) -> CandidateDetailProjection:
        archive_manifest, archive_omissions = self._bounded_archives(dossier.archives.value)
        sections = {name: section.status() for name, section in dossier.sections.items()}
        if archive_omissions:
            sections["archives"] = self._add_omission(
                sections["archives"], archive_omissions
            )
        items = safe_list(dossier.items.value)
        metadata = safe_mapping(dossier.metadata.value)
        # Historical focused-candidate HTTP/tool callers expect PNCP items in
        # metadata.itens. Keep that compatibility projection while the
        # canonical Dossier continues to model items as their own section.
        metadata["itens"] = items
        detail = CandidateDetailProjection(
            candidate=safe_mapping(dossier.candidate.value),
            metadata=metadata,
            items=items,
            discovery=safe_list(dossier.discovery.value),
            atas=safe_list(dossier.atas.value),
            contratos=safe_list(dossier.contratos.value),
            arquivos=safe_list(dossier.files.value),
            active_referential_revision=dossier.active_referential_revision,
            active_capability=dossier.active_capability,
            referential=safe_mapping(dossier.referential.value),
            decisions=safe_mapping(dossier.decisions.value),
            extractions=safe_list(dossier.extractions.value),
            evidence=safe_list(dossier.evidence.value),
            analyses=safe_list(dossier.analyses.value),
            findings=safe_list(dossier.findings.value),
            memory=safe_list(dossier.memory.value),
            archive_manifest=archive_manifest,
            freshness={
                name: section.state.value for name, section in dossier.sections.items()
            },
            sections=sections,
            overall_state=dossier.overall_state,
            omissions={"archives": archive_omissions} if archive_omissions else {},
        )
        return self._fit_detail(detail)

    def _bounded_archives(self, value: Any) -> tuple[dict[str, Any], int]:
        manifests = value if isinstance(value, list) else []
        remaining = self.ARCHIVE_PROJECTION_MEMBER_LIMIT
        projected: list[dict[str, Any]] = []
        omissions = 0
        for manifest in manifests:
            if not isinstance(manifest, Mapping):
                continue
            item = safe_mapping(manifest)
            members = [
                safe_mapping(member)
                for member in manifest.get("members", []) or ()
                if isinstance(member, Mapping)
            ]
            included = min(remaining, len(members))
            kept = members[:included]
            remaining -= included
            total = self._manifest_total_count(manifest)
            omitted = max(0, total - included)
            omissions += omitted
            item["members"] = kept
            item["total_count"] = total
            item["included_count"] = included
            item["omitted_count"] = omitted
            item["summaries"] = self._manifest_summary(manifest)
            if omitted:
                item["truncated"] = True
            projected.append(item)
        if not projected:
            return {}, omissions
        if len(projected) == 1:
            return projected[0], omissions
        return {"archives": projected}, omissions

    def _fit_focus_packet(self, packet: FocusPacket) -> FocusPacket:
        if packet.prompt_size_bytes <= self._focus_packet_max_bytes:
            return packet
        # Lower-value/history-heavy collections are reduced before current
        # source identity, referential or decision state. Prefix retention is
        # deterministic and omission counts are explicit.
        for field in (
            "analyses",
            "extractions",
            "memory",
            "findings",
            "discovery",
            "atas",
            "contratos",
            "items",
            "evidence",
            "files",
        ):
            packet = self._shrink_focus_sequence(packet, field)
            if packet.prompt_size_bytes <= self._focus_packet_max_bytes:
                return packet
        if packet.archive_manifest:
            packet = replace(
                packet,
                archive_manifest=self._strip_archive_members(packet.archive_manifest),
                sections={
                    **packet.sections,
                    "archives": self._add_omission(packet.sections.get("archives", {}), 1),
                },
                omissions={
                    **packet.omissions,
                    "archives": max(1, packet.omissions.get("archives", 0)),
                },
            )
        if packet.prompt_size_bytes <= self._focus_packet_max_bytes:
            return packet
        packet = replace(packet, metadata=self._compact_mapping(packet.metadata, 12))
        if packet.prompt_size_bytes <= self._focus_packet_max_bytes:
            return packet
        packet = replace(
            packet,
            sections={
                name: self._compact_section_status(section)
                for name, section in packet.sections.items()
            },
        )
        if packet.prompt_size_bytes <= self._focus_packet_max_bytes:
            return packet
        packet = replace(
            packet,
            candidate=self._compact_candidate(packet.candidate),
            referential=self._compact_mapping(packet.referential, 8),
            decisions=self._compact_mapping(packet.decisions, 16),
        )
        if packet.prompt_size_bytes > self._focus_packet_max_bytes:
            raise ProjectionBudgetExceeded(
                f"Focus Packet invariant envelope exceeds byte budget {self._focus_packet_max_bytes}"
            )
        return packet

    @staticmethod
    def _compact_section_status(section: Any) -> dict[str, Any]:
        if not isinstance(section, Mapping):
            return {}
        result = {
            key: section[key]
            for key in (
                "state",
                "freshness",
                "total_count",
                "included_count",
                "omitted_count",
                "truncated",
            )
            if key in section
        }
        diagnostics_present = False
        for key in ("errors", "warnings"):
            values = section.get(key)
            if isinstance(values, (list, tuple)) and values:
                result[key] = [str(value)[:512] for value in values[:3]]
                diagnostics_present = True
        provenance = section.get("provenance")
        state = str(section.get("state") or "").lower()
        if isinstance(provenance, Mapping) and (
            diagnostics_present or state in {"failed", "stale", "deferred", "not_available"}
        ):
            safe_provenance = safe_mapping(provenance)
            result["provenance"] = {
                key: safe_provenance[key]
                for key in list(safe_provenance.keys())[:6]
            }
        return result

    def _shrink_focus_sequence(self, packet: FocusPacket, field: str) -> FocusPacket:
        values = list(getattr(packet, field))
        if not values:
            return packet
        original = len(values)
        empty_sections = {
            **packet.sections,
            field: self._add_omission(packet.sections.get(field, {}), original),
        }
        empty_omissions = {**packet.omissions, field: packet.omissions.get(field, 0) + original}
        empty_packet = replace(
            packet,
            **{field: []},
            sections=empty_sections,
            omissions=empty_omissions,
        )
        if empty_packet.prompt_size_bytes > self._focus_packet_max_bytes:
            return empty_packet
        lo, hi = 0, original
        best = empty_packet
        while lo <= hi:
            keep = (lo + hi) // 2
            omitted = original - keep
            candidate = replace(
                packet,
                **{field: values[:keep]},
                sections={
                    **packet.sections,
                    field: self._add_omission(packet.sections.get(field, {}), omitted),
                },
                omissions={
                    **packet.omissions,
                    field: packet.omissions.get(field, 0) + omitted,
                },
            )
            if candidate.prompt_size_bytes <= self._focus_packet_max_bytes:
                best = candidate
                lo = keep + 1
            else:
                hi = keep - 1
        return best

    def _fit_detail(self, detail: CandidateDetailProjection) -> CandidateDetailProjection:
        def size(value: CandidateDetailProjection) -> int:
            return len(
                json.dumps(
                    value.to_dict(), ensure_ascii=False, separators=(",", ":"), default=str
                ).encode("utf-8")
            )

        if size(detail) <= self._candidate_detail_max_bytes:
            return detail
        aliases = {
            "analyses": "analyses",
            "extractions": "extractions",
            "memory": "memory",
            "findings": "findings",
            "items": "items",
            "evidence": "evidence",
            "arquivos": "files",
        }
        for field, section_name in aliases.items():
            values = list(getattr(detail, field))
            if not values:
                continue
            omitted = len(values)
            replacement: dict[str, Any] = {field: []}
            if field == "items":
                replacement["metadata"] = {**detail.metadata, "itens": []}
            detail = replace(
                detail,
                **replacement,
                sections={
                    **detail.sections,
                    section_name: self._add_omission(
                        detail.sections.get(section_name, {}), omitted
                    ),
                },
                omissions={
                    **detail.omissions,
                    section_name: detail.omissions.get(section_name, 0) + omitted,
                },
            )
            if size(detail) <= self._candidate_detail_max_bytes:
                return detail
        for field in ("discovery", "atas", "contratos"):
            values = list(getattr(detail, field))
            if not values:
                continue
            original = len(values)
            empty_detail = replace(
                detail,
                **{field: []},
                sections={
                    **detail.sections,
                    field: self._add_omission(
                        detail.sections.get(field, {}),
                        original,
                        included_count=0,
                    ),
                },
                omissions={
                    **detail.omissions,
                    field: detail.omissions.get(field, 0) + original,
                },
            )
            if size(empty_detail) > self._candidate_detail_max_bytes:
                detail = empty_detail
                continue

            lo, hi = 0, original
            best = empty_detail
            while lo <= hi:
                keep = (lo + hi) // 2
                omitted = original - keep
                candidate = replace(
                    detail,
                    **{field: values[:keep]},
                    sections={
                        **detail.sections,
                        field: self._add_omission(
                            detail.sections.get(field, {}),
                            omitted,
                            included_count=keep,
                        ),
                    },
                    omissions={
                        **detail.omissions,
                        field: detail.omissions.get(field, 0) + omitted,
                    },
                )
                if size(candidate) <= self._candidate_detail_max_bytes:
                    best = candidate
                    lo = keep + 1
                else:
                    hi = keep - 1
            detail = best
            if size(detail) <= self._candidate_detail_max_bytes:
                return detail
        compact_metadata = self._compact_mapping(
            {key: value for key, value in detail.metadata.items() if key != "itens"},
            15,
        )
        compact_metadata["itens"] = list(detail.items)
        detail = replace(detail, metadata=compact_metadata)
        if size(detail) > self._candidate_detail_max_bytes:
            raise ProjectionBudgetExceeded(
                "Candidate-detail invariant envelope exceeds configured byte budget"
            )
        return detail

    @staticmethod
    def _add_omission(
        status: Any,
        count: int,
        *,
        included_count: Optional[int] = None,
    ) -> dict[str, Any]:
        result = dict(status) if isinstance(status, Mapping) else {}
        if count > 0:
            result["omitted_count"] = int(result.get("omitted_count") or 0) + count
            result["truncated"] = True
        if included_count is not None:
            result["included_count"] = included_count
        return result

    @staticmethod
    def _compact_mapping(value: Mapping[str, Any], max_keys: int) -> dict[str, Any]:
        return {
            key: value[key]
            for key in sorted(value, key=str)[:max_keys]
        }

    @staticmethod
    def _compact_candidate(value: Mapping[str, Any]) -> dict[str, Any]:
        required = (
            "candidate_id",
            "id",
            "workspace_id",
            "numero_controle_pncp",
            "source_identity",
            "title",
            "orgao_nome",
            "uf",
            "valor_estimado",
            "valor_homologado",
            "situacao",
        )
        return {key: value.get(key) for key in required if key in value}

    @classmethod
    def _strip_archive_members(cls, value: Mapping[str, Any]) -> dict[str, Any]:
        projected = safe_mapping(value)
        if isinstance(projected.get("archives"), list):
            projected["archives"] = [
                {**item, "members": []}
                for item in projected["archives"]
                if isinstance(item, Mapping)
            ]
        elif "members" in projected:
            projected["members"] = []
        return projected

    # ------------------------------------------------------------------
    # Archive-page helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _manifest_total_count(manifest: Mapping[str, Any]) -> int:
        value = manifest.get("member_count")
        if isinstance(value, int) and value >= 0:
            return value
        members = manifest.get("members")
        return len(members) if isinstance(members, list) else 0

    @staticmethod
    def _manifest_summary(manifest: Mapping[str, Any]) -> dict[str, Any]:
        members = [item for item in manifest.get("members", []) or () if isinstance(item, Mapping)]
        types: dict[str, int] = {}
        directories: dict[str, int] = {}
        for member in members:
            detected = str(member.get("detected_type") or "unknown")
            types[detected] = types.get(detected, 0) + 1
            path = str(member.get("path") or "")
            if "/" in path:
                directory = path.rsplit("/", 1)[0] or "/"
                directories[directory] = directories.get(directory, 0) + 1
        return {
            "file_id": manifest.get("file_id"),
            "source_name": manifest.get("source_name"),
            "source_type": manifest.get("source_type"),
            "status": manifest.get("status"),
            "total_count": CandidateDossierCases._manifest_total_count(manifest),
            "indexed_count": len(members),
            "types": dict(sorted(types.items())),
            "directories": dict(sorted(directories.items())[:100]),
            "truncated": bool(manifest.get("truncated")),
        }

    @staticmethod
    def _member_matches(item: Mapping[str, Any], query: ArchiveManifestQuery) -> bool:
        path = str(item.get("path") or "")
        if query.path and str(query.path).lower() not in path.lower():
            return False
        if query.name and str(query.name).lower() not in Path(path).name.lower():
            return False
        if query.detected_type and str(item.get("detected_type") or "").lower() != str(query.detected_type).lower():
            return False
        if query.source and str(item.get("source") or "").lower() != str(query.source).lower():
            return False
        if query.status and str(item.get("status") or "").lower() != str(query.status).lower():
            return False
        return True

    @staticmethod
    def _manifest_page_status(statuses: set[str]) -> str:
        if not statuses:
            return "not_available"
        if statuses <= {"ok"}:
            return "fresh"
        if "failed" in statuses or "inspection_error" in statuses or "invalid_archive" in statuses:
            return "partial" if len(statuses) > 1 else "failed"
        if "deferred" in statuses or "unsupported_archive" in statuses or "encrypted_archive" in statuses:
            return "partial"
        return "fresh"
