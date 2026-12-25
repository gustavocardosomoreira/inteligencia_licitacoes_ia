"""Scoped application cases for Workspace Core.

Cases coordinate authorization and workspace membership, then delegate to the
module services that own persistence and business invariants. They are split by
use case family so no central application dispatcher is introduced.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable, Mapping, Optional, Sequence

from sqlalchemy.orm import Session

from app.db.workspace_models import (
    CandidateDiscoveryOccurrence,
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
)
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ProcurementIdentityProjection,
    ResourceKind,
    ResourceState,
    SharedAcquisitionTimeout,
)
from app.procurement.discovery import ProcurementDiscovery
from app.services.candidate_decision_service import CandidateDecisionService

from .errors import CandidateNavigationNotFound, ReferentialDraftConflict
from .execution import AuthorizationPolicy, ExecutionContext
from .referential import ReferentialRevisionService
from .referential_drafts import ReferentialDraftService
from .retention import ConversationRetentionPort
from .service import WorkspaceCoreService


class _ScopedCases:
    def __init__(self, policy: AuthorizationPolicy) -> None:
        self._policy = policy

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: Optional[str] = None,
        resource_kind: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None:
        if (
            workspace_id is not None
            and context.workspace_id is not None
            and context.workspace_id != workspace_id
        ):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind=resource_kind,
            resource_id=resource_id,
        )


class WorkspaceLifecycleCases(_ScopedCases):
    SUPPORTED_CAPABILITIES = frozenset({"pesquisa_precos", "benchmarking"})

    def __init__(
        self,
        service: WorkspaceCoreService,
        policy: AuthorizationPolicy,
        referentials: ReferentialRevisionService,
        discovery: Optional[ProcurementDiscovery] = None,
        procurement_acquisition: Optional[ProcurementAcquisition] = None,
    ) -> None:
        super().__init__(policy)
        self._service = service
        self._referentials = referentials
        self._referential_drafts = ReferentialDraftService(referentials)
        self._discovery = discovery
        self._procurement = procurement_acquisition

    def create(self, db: Session, context: ExecutionContext, **kwargs: Any) -> Workspace:
        self._authorize(context, action="workspace.create")
        descricao_necessidade = str(kwargs.get("descricao_necessidade") or "")
        criterios = dict(kwargs.get("criterios") or {})
        termo_busca = criterios.get("objeto") or descricao_necessidade
        sinonimos = criterios.get("sinonimos_tecnicos", [])
        search_terms = [termo_busca] + [
            item for item in sinonimos if item and item != termo_busca
        ][:3]
        max_results = int(kwargs.get("max_pncp_results", 200))
        tipo_busca = str(kwargs.get("tipo_busca") or "editais")

        workspace = self._service.create_workspace(db=db, **kwargs)
        workspace_id = workspace.id
        self._referentials.confirm_initial(
            db,
            workspace_id,
            actor=context.audit_actor(),
        )
        # Referential confirmation refreshes ORM state after its commit. End
        # that read transaction before any remote PNCP wait.
        db.rollback()

        discovery = self._discovery or ProcurementDiscovery(
            self._service.get_ingestion_service()
        )
        candidates = discovery.discover(
            search_terms=search_terms,
            fallback_source=termo_busca,
            max_results=max_results,
            tipo_busca=tipo_busca,
        )
        return self._service.persist_discovered_candidates(
            db,
            workspace_id,
            candidates,
            descricao_necessidade=descricao_necessidade,
        )

    def list(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        limit: int,
        offset: int,
    ) -> list[Workspace]:
        self._authorize(context, action="workspace.list")
        return (
            db.query(Workspace)
            .order_by(Workspace.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

    def get(self, db: Session, context: ExecutionContext, workspace_id: str) -> Optional[Workspace]:
        self._authorize(context, action="workspace.read", workspace_id=workspace_id)
        return self._service.get_workspace(db, workspace_id)

    def list_candidates(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        **kwargs: Any,
    ):
        self._authorize(context, action="workspace.candidates.read", workspace_id=workspace_id)
        if self._service.get_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        candidates = self._service.get_candidates(db, workspace_id, **kwargs)
        if self._procurement is None or not candidates:
            return candidates

        visible = [
            (candidate.id, candidate.numero_controle_pncp)
            for candidate in candidates
        ]
        resources = [
            ResourceKind.METADATA,
            ResourceKind.ITEMS,
            ResourceKind.ATA_ENTITIES,
            ResourceKind.CONTRATO_ENTITIES,
        ]
        for candidate_id, numero_controle_pncp in visible:
            if db.in_transaction():
                db.rollback()
            hydration = self._procurement.hydrate(
                db,
                numero_controle_pncp,
                resources,
                execution_class=ExecutionClass.FOREGROUND,
            )
            self._service.apply_procurement_hydration(
                db,
                workspace_id,
                candidate_id,
                hydration,
            )

        return self._service.get_candidates(db, workspace_id, **kwargs)

    def get_candidate(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ):
        self._authorize(
            context,
            action="workspace.candidate.read",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        return self._service.get_candidate(db, workspace_id, candidate_id)

    def candidate_read_snapshot(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[dict[str, Any]]:
        """Return the detached Workspace-owned facts used by focused candidate reads."""
        self._authorize(
            context,
            action="workspace.candidate.read",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        workspace = self._service.get_workspace(db, workspace_id)
        candidate = self._service.get_candidate(db, workspace_id, candidate_id)
        if workspace is None or candidate is None:
            return None

        revision_id = self._referentials.active_revision_id(db, workspace_id)
        revision = (
            self._referentials.get_revision(db, workspace_id, revision_id)
            if revision_id is not None
            else None
        )
        return {
            "workspace_id": workspace_id,
            "candidate_id": candidate.id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "title": candidate.title,
            "description": candidate.description,
            "orgao_nome": candidate.orgao_nome,
            "uf": candidate.uf,
            "data_publicacao": candidate.data_publicacao,
            "data_encerramento_proposta": candidate.data_encerramento_proposta,
            "tipo_documento": candidate.tipo_documento,
            "situacao": candidate.situacao,
            "valor_estimado": candidate.valor_estimado,
            "valor_homologado": candidate.valor_homologado,
            "sigiloso": candidate.sigiloso,
            "tem_resultado": candidate.tem_resultado,
            "discovery_occurrences": [
                {
                    "source_type": occurrence.source_type,
                    "source_entity_id": occurrence.source_entity_id,
                    "query_text": occurrence.query_text,
                    "source_rank": occurrence.source_rank,
                    "criteria": self._service._json_dict(
                        occurrence.criteria_json
                    ),
                }
                for occurrence in candidate.discovery_occurrences
            ],
            "metadata_json": candidate.metadata_json,
            "arquivos_json": candidate.arquivos_json,
            "atas_json": candidate.atas_json,
            "contratos_json": candidate.contratos_json,
            "extracoes_json": getattr(candidate, "extracoes_json", None),
            "analise_profunda_json": candidate.analise_profunda_json,
            "active_capability": str(workspace.modo_operacao or "pesquisa_precos"),
            "active_referential_revision": (
                str(revision_id) if revision_id is not None else None
            ),
            "referential": (
                {
                    "revision_id": revision.revision_id,
                    "descricao_necessidade": revision.descricao_necessidade,
                    "criterios_json": revision.criterios_json,
                }
                if revision is not None
                else None
            ),
            "experiential_memory_json": workspace.experiential_memory_json,
        }

    def upsert_candidate_discoveries(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        records: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="workspace.candidates.discover",
            workspace_id=workspace_id,
        )
        return self._service.upsert_candidate_discoveries(db, workspace_id, records)

    def append_experiential_memory(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        category: str,
        insight: str,
    ) -> Optional[int]:
        self._authorize(
            context,
            action="workspace.memory.append",
            workspace_id=workspace_id,
        )
        return self._service.append_experiential_memory(
            db,
            workspace_id,
            category=category,
            insight=insight,
        )

    def save_candidate_analysis(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        **kwargs: Any,
    ) -> bool:
        self._authorize(
            context,
            action="workspace.candidate.analysis.write",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        return self._service.save_candidate_analysis(
            db, workspace_id, candidate_id, **kwargs
        )

    def candidate_comparison_snapshot(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[dict[str, Any]]:
        self._authorize(
            context,
            action="workspace.candidate.comparison.read",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        return self._service.candidate_comparison_snapshot(
            db, workspace_id, candidate_id
        )

    def save_candidate_comparison(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        analysis: dict[str, Any],
    ) -> bool:
        self._authorize(
            context,
            action="workspace.candidate.comparison.write",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        return self._service.save_candidate_comparison(
            db, workspace_id, candidate_id, analysis
        )

    def update_criteria(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        criterios: dict[str, Any],
    ) -> Optional[Workspace]:
        self._authorize(context, action="workspace.criteria.update", workspace_id=workspace_id)
        workspace = self._referentials.lock_workspace(db, workspace_id)
        if workspace is None:
            return None
        if self._referentials.active_revision_id(db, workspace_id) is not None:
            raise ReferentialDraftConflict("formal_draft_required")
        return self._service.update_criteria(db, workspace_id, criterios)

    def get_referential_draft(
        self, db: Session, context: ExecutionContext, workspace_id: str
    ) -> Optional[dict[str, Any]]:
        self._authorize(context, action="workspace.referential.read", workspace_id=workspace_id)
        return self._referential_drafts.get(db, workspace_id)

    def stage_referential_draft(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        expected_base_revision: str,
        expected_draft_id: str | None,
        expected_draft_version: int | None,
        descricao_necessidade: str,
        criterios: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        self._authorize(context, action="workspace.referential.edit", workspace_id=workspace_id)
        return self._referential_drafts.stage(
            db,
            workspace_id,
            expected_base_revision=expected_base_revision,
            expected_draft_id=expected_draft_id,
            expected_draft_version=expected_draft_version,
            descricao_necessidade=descricao_necessidade,
            criterios=criterios,
            actor=context.audit_actor(),
        )

    def discard_referential_draft(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        expected_base_revision: str,
        expected_draft_id: str,
        expected_draft_version: int,
    ) -> Optional[dict[str, Any]]:
        self._authorize(context, action="workspace.referential.edit", workspace_id=workspace_id)
        return self._referential_drafts.discard(
            db,
            workspace_id,
            expected_base_revision=expected_base_revision,
            expected_draft_id=expected_draft_id,
            expected_draft_version=expected_draft_version,
        )

    def confirm_referential_draft(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        command_id: str,
        expected_base_revision: str,
        expected_draft_id: str,
        expected_draft_version: int,
    ) -> Optional[dict[str, Any]]:
        self._authorize(context, action="workspace.referential.confirm", workspace_id=workspace_id)
        return self._referential_drafts.confirm(
            db, workspace_id,
            command_id=command_id,
            expected_base_revision=expected_base_revision,
            expected_draft_id=expected_draft_id,
            expected_draft_version=expected_draft_version,
            actor=context.audit_actor(),
        )

    def confirm_referential_successor(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
    ) -> Optional[ResearchReferentialRevision]:
        self._authorize(
            context,
            action="workspace.referential.confirm",
            workspace_id=workspace_id,
        )
        workspace = self._service.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        if self._referentials.active_revision_id(db, workspace_id) is None:
            raise ValueError("Referencial ainda não possui revisão ativa")
        raise ReferentialDraftConflict("formal_draft_required")

    def switch_capability(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        capability: str,
    ) -> Optional[Workspace]:
        self._authorize(context, action="workspace.capability.update", workspace_id=workspace_id)
        normalized = str(capability or "").strip().lower()
        if normalized not in self.SUPPORTED_CAPABILITIES:
            raise ValueError(f"Capacidade de pesquisa inválida: {capability}")
        workspace = self._service.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        workspace.modo_operacao = normalized
        db.commit()
        db.refresh(workspace)
        return workspace

    def referential_revisions(
        self, db: Session, context: ExecutionContext, workspace_id: str
    ):
        self._authorize(context, action="workspace.referential.read", workspace_id=workspace_id)
        return self._referentials.list_revisions(db, workspace_id)


class CandidateNavigationCases(_ScopedCases):
    """Prepare the canonical parent metadata needed before focused navigation."""

    def __init__(
        self,
        service: WorkspaceCoreService,
        policy: AuthorizationPolicy,
        procurement: ProcurementAcquisition,
    ) -> None:
        super().__init__(policy)
        self._service = service
        self._procurement = procurement
        self._identity = ProcurementIdentityProjection()

    @staticmethod
    def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
        for key in keys:
            value = mapping.get(key)
            if value is not None and value != "":
                return value
        return None

    @classmethod
    def _summary(
        cls,
        candidate: WorkspaceCandidate,
        metadata: Mapping[str, Any],
    ) -> dict[str, Any]:
        orgao = metadata.get("orgaoEntidade")
        orgao = orgao if isinstance(orgao, Mapping) else {}
        unidade = metadata.get("unidadeOrgao")
        unidade = unidade if isinstance(unidade, Mapping) else {}
        municipio = cls._first(metadata, "municipio", "municipioNome") or unidade.get(
            "municipioNome"
        )
        uf = cls._first(metadata, "uf", "ufSigla") or unidade.get("ufSigla") or candidate.uf
        local = "/".join(str(value) for value in (municipio, uf) if value) or None
        estimated = cls._first(metadata, "valorTotalEstimado", "valor_total_estimado")
        homologated = cls._first(metadata, "valorTotalHomologado", "valor_total_homologado")
        return {
            "candidate_id": candidate.id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "title": cls._first(metadata, "title") or candidate.title,
            "objeto": cls._first(
                metadata,
                "objetoCompra",
                "objetoContratacao",
                "objeto",
                "description",
            )
            or candidate.description,
            "orgao_nome": cls._first(metadata, "orgao_nome")
            or orgao.get("razaoSocial")
            or candidate.orgao_nome,
            "local": local,
            "modalidade": cls._first(
                metadata, "modalidadeNome", "modalidade_nome", "modalidade"
            ),
            "valor_estimado": estimated if estimated is not None else candidate.valor_estimado,
            "valor_homologado": (
                homologated if homologated is not None else candidate.valor_homologado
            ),
            "sigiloso": bool(metadata.get("sigiloso") or candidate.sigiloso),
            "data_atualizacao": cls._first(metadata, "dataAtualizacao", "data_atualizacao")
            or candidate.data_publicacao,
        }

    def prepare_base(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="workspace.candidate.prepare_base",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        candidate = self._service.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            raise CandidateNavigationNotFound("Candidato não encontrado")

        local = self._procurement.local_state(
            db,
            candidate.numero_controle_pncp,
            [ResourceKind.METADATA],
        ).get(ResourceKind.METADATA)
        metadata = local.data if isinstance(local.data, Mapping) else {}
        if local.state in {ResourceState.FRESH, ResourceState.STALE} and metadata:
            if not self._identity.metadata_matches_parent(
                candidate.numero_controle_pncp,
                metadata,
            ):
                return {
                    "candidate_id": candidate.id,
                    "ready": False,
                    "base_state": "failed",
                    "candidate_summary": self._summary(candidate, {}),
                    "error": {"reason": "source_identity_mismatch", "retryable": False},
                }
            return {
                "candidate_id": candidate.id,
                "ready": True,
                "base_state": local.state.value,
                "candidate_summary": self._summary(candidate, metadata),
                "error": None,
            }

        if any(
            occurrence.source_type == "edital"
            for occurrence in candidate.discovery_occurrences
        ):
            return {
                "candidate_id": candidate.id,
                "ready": True,
                "base_state": "fresh",
                "candidate_summary": self._summary(candidate, {}),
                "error": None,
            }

        canonical_id = candidate.id
        numero_controle_pncp = candidate.numero_controle_pncp
        if db.in_transaction():
            db.rollback()
        try:
            hydration = self._procurement.hydrate(
                db,
                numero_controle_pncp,
                [ResourceKind.METADATA],
                execution_class=ExecutionClass.FOREGROUND,
            )
        except SharedAcquisitionTimeout:
            self._authorize(
                context,
                action="workspace.candidate.prepare_base",
                workspace_id=workspace_id,
                resource_kind="candidate",
                resource_id=str(canonical_id),
            )
            candidate = self._service.get_candidate(db, workspace_id, canonical_id)
            if candidate is None:
                raise CandidateNavigationNotFound("Candidato não encontrado")
            return {
                "candidate_id": candidate.id,
                "ready": False,
                "base_state": "pending",
                "candidate_summary": self._summary(candidate, {}),
                "error": {
                    "reason": "shared_acquisition_timeout",
                    "retryable": True,
                },
            }
        result = hydration.get(ResourceKind.METADATA)
        self._authorize(
            context,
            action="workspace.candidate.prepare_base",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(canonical_id),
        )
        candidate = self._service.get_candidate(db, workspace_id, canonical_id)
        if candidate is None:
            raise CandidateNavigationNotFound("Candidato não encontrado")
        metadata = result.data if isinstance(result.data, Mapping) else {}
        if result.state in {ResourceState.FRESH, ResourceState.STALE} and metadata:
            if not self._identity.metadata_matches_parent(
                candidate.numero_controle_pncp,
                metadata,
            ):
                return {
                    "candidate_id": candidate.id,
                    "ready": False,
                    "base_state": "failed",
                    "candidate_summary": self._summary(candidate, {}),
                    "error": {"reason": "source_identity_mismatch", "retryable": False},
                }
            self._service.apply_procurement_hydration(
                db,
                workspace_id,
                candidate.id,
                hydration,
            )
            candidate = self._service.get_candidate(db, workspace_id, candidate.id)
            if candidate is None:
                raise CandidateNavigationNotFound("Candidato não encontrado")
            return {
                "candidate_id": candidate.id,
                "ready": True,
                "base_state": result.state.value,
                "candidate_summary": self._summary(candidate, metadata),
                "error": None,
            }

        if result.state is ResourceState.EMPTY:
            error = {"reason": "metadata_empty", "retryable": False}
        elif result.state is ResourceState.FAILED:
            error = {"reason": "pncp_metadata_failed", "retryable": True}
        else:
            error = {"reason": "metadata_unavailable", "retryable": True}
        return {
            "candidate_id": candidate.id,
            "ready": False,
            "base_state": result.state.value,
            "candidate_summary": self._summary(candidate, {}),
            "error": error,
        }


class WorkspaceBrowserCases(_ScopedCases):
    """Compose the local Editais/Atas browser from Workspace and Procurement snapshots."""

    def __init__(
        self,
        service: WorkspaceCoreService,
        policy: AuthorizationPolicy,
        procurement: ProcurementAcquisition,
    ) -> None:
        super().__init__(policy)
        self._service = service
        self._procurement = procurement
        self._identity = ProcurementIdentityProjection()

    @staticmethod
    def _text(value: Any) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @classmethod
    def _first(cls, mapping: Mapping[str, Any], *keys: str) -> Any:
        for key in keys:
            value = mapping.get(key)
            if value is not None and value != "":
                return value
        return None

    @staticmethod
    def _nested(mapping: Mapping[str, Any], key: str) -> Mapping[str, Any]:
        value = mapping.get(key)
        return value if isinstance(value, Mapping) else {}

    @classmethod
    def _local(cls, mapping: Mapping[str, Any]) -> Optional[str]:
        unidade = cls._nested(mapping, "unidadeOrgao")
        municipio = cls._text(
            cls._first(mapping, "municipio", "municipio_nome", "municipioNome")
            or unidade.get("municipioNome")
        )
        uf = cls._text(cls._first(mapping, "uf", "ufSigla") or unidade.get("ufSigla"))
        return "/".join(part for part in (municipio, uf) if part) or None

    @staticmethod
    def _resource_state(result: Any) -> str:
        if result is None or result.state == ResourceState.UNATTEMPTED:
            return "not_available"
        return result.state.value

    @staticmethod
    def _searchable(value: Any) -> str:
        raw = unicodedata.normalize("NFKD", str(value or "").casefold())
        return "".join(char for char in raw if not unicodedata.combining(char))

    @classmethod
    def _matches(cls, row: Mapping[str, Any], query: Optional[str]) -> bool:
        needle = cls._searchable(query).strip()
        if not needle:
            return True
        return needle in cls._searchable(" ".join(str(value or "") for value in row.values()))

    @staticmethod
    def _payload(occurrence: CandidateDiscoveryOccurrence) -> dict[str, Any]:
        try:
            value = json.loads(occurrence.payload_json or "{}")
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    @classmethod
    def _ata_fields(cls, entity: Mapping[str, Any]) -> dict[str, Any]:
        orgao = cls._nested(entity, "orgaoEntidade")
        return {
            "numero_ata": cls._text(
                cls._first(entity, "numero_ata", "numeroAtaRegistroPreco", "numero", "title")
            ),
            "data_atualizacao": cls._text(
                cls._first(
                    entity,
                    "data_atualizacao",
                    "data_atualizacao_pncp",
                    "dataAtualizacao",
                    "dataAtualizacaoPncp",
                    "dataPublicacaoPncp",
                    "data_publicacao_pncp",
                )
            ),
            "orgao_nome": cls._text(
                cls._first(entity, "orgao_nome") or orgao.get("razaoSocial")
            ),
            "modalidade": cls._text(
                cls._first(
                    entity,
                    "modalidade_licitacao_nome",
                    "modalidadeNome",
                    "modalidade_nome",
                    "modalidade",
                )
            ),
            "local": cls._text(entity.get("local")) or cls._local(entity),
            "data_publicacao": cls._text(
                cls._first(entity, "dataPublicacaoPncp", "data_publicacao_pncp", "data_publicacao")
            ),
            "permite_adesao": cls._first(
                entity, "permite_adesao", "permiteAdesao", "possibilidadeAdesao"
            ),
            "objeto": cls._text(
                cls._first(entity, "objeto", "objetoContratacao", "objetoCompra", "description")
            ),
            "source_url": cls._text(
                cls._first(entity, "link_sistema_origem", "linkSistemaOrigem")
            ),
        }

    @classmethod
    def _prefer_discovery_ata_number(cls, discovery_value: Any, cache_value: Any) -> bool:
        """Keep the discovered label/year when cache only repeats the same number."""
        discovery = cls._text(discovery_value)
        cached = cls._text(cache_value)
        if not discovery or not cached or not cached.isdecimal():
            return False
        number_with_year = re.search(r"(?<!\d)(\d+)\s*/\s*\d{4}\s*$", discovery)
        return bool(number_with_year and int(number_with_year[1]) == int(cached))

    def _editais_rows(self, candidates, cache_snapshots) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for position, candidate in enumerate(candidates, start=1):
            hydration = cache_snapshots.get(candidate.numero_controle_pncp)
            metadata_result = hydration.get(ResourceKind.METADATA) if hydration else None
            metadata = (
                metadata_result.data
                if metadata_result and metadata_result.usable and isinstance(metadata_result.data, Mapping)
                else {}
            )
            orgao = self._nested(metadata, "orgaoEntidade")
            metadata_valor_estimado = self._first(
                metadata, "valorTotalEstimado", "valor_total_estimado"
            )
            metadata_valor_homologado = self._first(
                metadata, "valorTotalHomologado", "valor_total_homologado"
            )
            edital_occurrences = [
                occurrence
                for occurrence in candidate.discovery_occurrences
                if occurrence.source_type == "edital"
            ]
            edital_occurrence = min(
                edital_occurrences,
                key=lambda occurrence: (
                    int(occurrence.source_rank or 0),
                    int(occurrence.id or 0),
                ),
                default=None,
            )
            discovery = self._payload(edital_occurrence) if edital_occurrence else {}
            metadata_srp = self._first(metadata, "srp", "sistemaRegistroPrecos")
            discovery_srp = self._first(discovery, "srp")
            metadata_sigiloso = self._first(
                metadata,
                "indicador_orcamento_sigiloso",
                "indicadorOrcamentoSigiloso",
                "sigiloso",
                "orcamentoSigiloso",
            )
            rows.append(
                {
                    "kind": "edital",
                    "candidate_id": candidate.id,
                    "numero_controle_pncp": candidate.numero_controle_pncp,
                    "title": self._text(self._first(metadata, "title"))
                    or candidate.title
                    or f"Contratação {candidate.numero_controle_pncp}",
                    "objeto": self._text(
                        self._first(metadata, "objetoCompra", "objetoContratacao", "objeto", "description")
                    )
                    or candidate.description,
                    "orgao_nome": self._text(
                        self._first(metadata, "orgao_nome") or orgao.get("razaoSocial")
                    )
                    or candidate.orgao_nome,
                    "local": self._local(metadata)
                    or self._text(discovery.get("local"))
                    or candidate.uf,
                    "data_publicacao": self._text(
                        self._first(metadata, "dataPublicacaoPncp", "data_publicacao_pncp")
                    ) or candidate.data_publicacao,
                    "modalidade": self._text(
                        self._first(metadata, "modalidadeNome", "modalidade_nome", "modalidade")
                    )
                    or self._text(
                        self._first(
                            discovery,
                            "modalidade_licitacao_nome",
                            "modalidade_nome",
                            "modalidade",
                        )
                    ),
                    "srp": (
                        metadata_srp
                        if metadata_srp is not None
                        else discovery_srp
                    ),
                    "valor_estimado": (
                        metadata_valor_estimado
                        if metadata_valor_estimado is not None
                        else candidate.valor_estimado
                    ),
                    "valor_homologado": (
                        metadata_valor_homologado
                        if metadata_valor_homologado is not None
                        else candidate.valor_homologado
                    ),
                    "sigiloso": bool(
                        metadata_sigiloso
                        if metadata_sigiloso is not None
                        else candidate.sigiloso
                    ),
                    "data_atualizacao": self._text(
                        self._first(
                            metadata,
                            "dataAtualizacaoPncp",
                            "data_atualizacao_pncp",
                            "dataAtualizacao",
                            "data_atualizacao",
                        )
                    )
                    or self._text(
                        self._first(
                            discovery,
                            "data_atualizacao_pncp",
                            "data_atualizacao",
                        )
                    )
                    or candidate.data_publicacao,
                    "position": position,
                    "pncp_url": self._identity.edital_url(candidate.numero_controle_pncp),
                    "base_state": (
                        self._resource_state(metadata_result)
                        if metadata_result and metadata_result.state != ResourceState.UNATTEMPTED
                        else ("fresh" if edital_occurrence else "not_available")
                    ),
                }
            )
        return rows

    def _atas_rows(self, candidates, editais_by_candidate, cache_snapshots) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for candidate in candidates:
            hydration = cache_snapshots.get(candidate.numero_controle_pncp)
            ata_result = hydration.get(ResourceKind.ATA_ENTITIES) if hydration else None
            resource_state = self._resource_state(ata_result)
            by_id: dict[str, dict[str, Any]] = {}
            for occurrence in candidate.discovery_occurrences:
                if occurrence.source_type != "ata":
                    continue
                ata_id = self._text(occurrence.source_entity_id)
                if not ata_id or not self._identity.ata_belongs_to_parent(
                    ata_id,
                    candidate.numero_controle_pncp,
                ):
                    continue
                payload = self._payload(occurrence)
                fields = self._ata_fields(payload)
                by_id[ata_id] = {
                    "kind": "ata",
                    "candidate_id": candidate.id,
                    "numero_controle_pncp": candidate.numero_controle_pncp,
                    "ata_pncp_id": ata_id,
                    **fields,
                    "parent_summary": editais_by_candidate[candidate.id],
                    "resource_state": resource_state,
                    "metadata_source": "discovery",
                    "pncp_url": self._identity.ata_url(ata_id),
                }

            if ata_result and ata_result.usable and isinstance(ata_result.data, list):
                for entity in ata_result.data:
                    if not isinstance(entity, Mapping):
                        continue
                    ata_id = self._identity.ata_identity(entity)
                    if not ata_id or not self._identity.ata_belongs_to_parent(
                        ata_id,
                        candidate.numero_controle_pncp,
                        entity,
                    ):
                        continue
                    row = by_id.setdefault(
                        ata_id,
                        {
                            "kind": "ata",
                            "candidate_id": candidate.id,
                            "numero_controle_pncp": candidate.numero_controle_pncp,
                            "ata_pncp_id": ata_id,
                            "numero_ata": None,
                            "data_atualizacao": None,
                            "orgao_nome": None,
                             "modalidade": None,
                            "local": None,
                            "data_publicacao": None,
                            "permite_adesao": None,
                            "objeto": None,
                            "parent_summary": editais_by_candidate[candidate.id],
                            "resource_state": resource_state,
                            "metadata_source": "cache",
                            "pncp_url": self._identity.ata_url(ata_id),
                        },
                    )
                    for key, value in self._ata_fields(entity).items():
                        if value is not None and value != "":
                            if key == "numero_ata" and self._prefer_discovery_ata_number(
                                row.get(key), value
                            ):
                                continue
                            row[key] = value
                    row["resource_state"] = resource_state
                    row["metadata_source"] = "cache"
            rows.extend(by_id.values())

        parent_positions = {
            candidate_id: row["position"] for candidate_id, row in editais_by_candidate.items()
        }
        rows.sort(
            key=lambda row: (
                parent_positions[row["candidate_id"]],
                self._searchable(row["ata_pncp_id"]),
            )
        )
        for position, row in enumerate(rows, start=1):
            row["position"] = position
        return rows

    @staticmethod
    def _target_result(rows, *, target_key: str, target_value: Any, filtered_rows, limit: int):
        if target_value is None:
            return None, None
        target_row = next((row for row in rows if row.get(target_key) == target_value), None)
        if target_row is None:
            return {
                "found": False,
                "hidden_by_filter": False,
                "position": None,
                "page_offset": None,
            }, None
        filtered_index = next(
            (index for index, row in enumerate(filtered_rows) if row.get(target_key) == target_value),
            None,
        )
        if filtered_index is None:
            return {
                "found": True,
                "hidden_by_filter": True,
                "position": target_row["position"],
                "page_offset": None,
            }, None
        page_offset = (filtered_index // limit) * limit
        return {
            "found": True,
            "hidden_by_filter": False,
            "position": target_row["position"],
            "page_offset": page_offset,
        }, page_offset

    def _local_rows(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        self._authorize(context, action="workspace.browser.read", workspace_id=workspace_id)
        if self._service.get_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .order_by(WorkspaceCandidate.es_rank.asc().nullslast(), WorkspaceCandidate.id.asc())
            .all()
        )
        snapshots = self._procurement.read_cached_batch(
            db,
            [candidate.numero_controle_pncp for candidate in candidates],
            [ResourceKind.METADATA, ResourceKind.ATA_ENTITIES],
        )
        editais = self._editais_rows(candidates, snapshots)
        atas = self._atas_rows(
            candidates, {row["candidate_id"]: row for row in editais}, snapshots
        )
        return editais, atas

    def population(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        view: str,
        q: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Return the same ordered, text-filtered local rows used by the browser."""
        if view not in {"editais", "atas"}:
            raise ValueError("view deve ser editais ou atas")
        editais, atas = self._local_rows(db, context, workspace_id)
        return [row for row in (editais if view == "editais" else atas) if self._matches(row, q)]

    def page(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        view: str,
        limit: int = 50,
        offset: int = 0,
        q: Optional[str] = None,
        target_candidate_id: Optional[int] = None,
        target_ata_pncp_id: Optional[str] = None,
    ) -> dict[str, Any]:
        if view not in {"editais", "atas"}:
            raise ValueError("view deve ser editais ou atas")
        if limit < 1 or limit > 200:
            raise ValueError("limit deve estar entre 1 e 200")
        if offset < 0:
            raise ValueError("offset deve ser não negativo")
        if target_candidate_id is not None and view != "editais":
            raise ValueError("target_candidate_id só é válido para Editais")
        if target_ata_pncp_id is not None and view != "atas":
            raise ValueError("target_ata_pncp_id só é válido para Atas")
        editais_rows, atas_rows = self._local_rows(db, context, workspace_id)
        all_rows = editais_rows if view == "editais" else atas_rows
        filtered_rows = [row for row in all_rows if self._matches(row, q)]
        target_key = "candidate_id" if view == "editais" else "ata_pncp_id"
        target_value = target_candidate_id if view == "editais" else self._text(target_ata_pncp_id)
        target, target_offset = self._target_result(
            all_rows,
            target_key=target_key,
            target_value=target_value,
            filtered_rows=filtered_rows,
            limit=limit,
        )
        effective_offset = target_offset if target_offset is not None else offset
        page_rows = filtered_rows[effective_offset : effective_offset + limit]
        next_offset = effective_offset + limit
        if next_offset >= len(filtered_rows):
            next_offset = None
        return {
            "view": view,
            "rows": page_rows,
            "total": len(filtered_rows),
            "total_candidates": len(editais_rows),
            "total_atas": len(atas_rows),
            "offset": effective_offset,
            "limit": limit,
            "next_offset": next_offset,
            "target": target,
        }

    def references(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        q: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="workspace.browser.references.read",
            workspace_id=workspace_id,
        )
        if limit < 1 or limit > 100:
            raise ValueError("limit deve estar entre 1 e 100")
        if offset < 0:
            raise ValueError("offset deve ser não negativo")
        if self._service.get_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")

        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .order_by(WorkspaceCandidate.es_rank.asc().nullslast(), WorkspaceCandidate.id.asc())
            .all()
        )
        snapshots = self._procurement.read_cached_batch(
            db,
            [candidate.numero_controle_pncp for candidate in candidates],
            [ResourceKind.METADATA, ResourceKind.ATA_ENTITIES],
        )
        editais_rows = self._editais_rows(candidates, snapshots)
        editais_by_candidate = {row["candidate_id"]: row for row in editais_rows}
        atas_rows = self._atas_rows(candidates, editais_by_candidate, snapshots)

        needle = self._searchable(q).strip()
        ata_only = needle == "ata"
        if needle.startswith("ata "):
            needle = needle[4:].strip()
            ata_only = True

        results: list[dict[str, Any]] = []
        if not ata_only:
            for row in editais_rows:
                searchable = " ".join(
                    str(row.get(key) or "")
                    for key in ("title", "objeto", "numero_controle_pncp")
                )
                if needle and needle not in self._searchable(searchable):
                    continue
                results.append(
                    {
                        "candidate_id": row["candidate_id"],
                        "title": row["title"],
                        "numero_controle_pncp": row["numero_controle_pncp"],
                        "reference": f'@candidate-{row["candidate_id"]}',
                        "ata_pncp_id": None,
                        "ata_numero": None,
                    }
                )

        for row in atas_rows:
            searchable = " ".join(
                str(row.get(key) or "")
                for key in ("numero_ata", "ata_pncp_id", "objeto")
            )
            if needle and needle not in self._searchable(searchable):
                continue
            parent = editais_by_candidate[row["candidate_id"]]
            results.append(
                {
                    "candidate_id": row["candidate_id"],
                    "title": parent["title"],
                    "numero_controle_pncp": parent["numero_controle_pncp"],
                    "reference": f'@candidate-{row["candidate_id"]}',
                    "ata_pncp_id": row["ata_pncp_id"],
                    "ata_numero": row["numero_ata"],
                }
            )

        page = results[offset : offset + limit]
        next_offset = offset + limit
        if next_offset >= len(results):
            next_offset = None
        return {
            "results": page,
            "total": len(results),
            "offset": offset,
            "limit": limit,
            "next_offset": next_offset,
        }


class ConversationCases(_ScopedCases):
    def __init__(
        self,
        service: WorkspaceCoreService,
        policy: AuthorizationPolicy,
        retention: ConversationRetentionPort,
    ) -> None:
        super().__init__(policy)
        self._service = service
        self._retention = retention

    def list(self, db: Session, context: ExecutionContext, workspace_id: str):
        self._authorize(context, action="conversation.list", workspace_id=workspace_id)
        if self._service.get_workspace(db, workspace_id) is None:
            return None
        return self._service.list_conversations(db, workspace_id)

    def get(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ):
        self._authorize(
            context,
            action="conversation.read",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.get_conversation(
            db,
            workspace_id,
            conversation_id,
        )

    def create(
        self, db: Session, context: ExecutionContext, workspace_id: str, title: str
    ):
        self._authorize(context, action="conversation.create", workspace_id=workspace_id)
        return self._service.create_conversation(db, workspace_id, title)

    def rename(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
        title: str,
    ):
        self._authorize(
            context,
            action="conversation.rename",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.rename_conversation(db, workspace_id, conversation_id, title)

    def delete(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ):
        self._authorize(
            context,
            action="conversation.delete",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        conversation = self._service.prepare_conversation_deletion(
            db, workspace_id, conversation_id
        )
        if conversation is None:
            return None
        try:
            self._retention.preserve_before_delete(
                db,
                context,
                workspace_id,
                conversation.id,
            )
            result = self._service.delete_conversation(db, workspace_id, conversation.id)
            if result is None:
                db.rollback()
            return result
        except Exception:
            db.rollback()
            raise

    def history(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ):
        conversation = self.get(db, context, workspace_id, conversation_id)
        if conversation is None:
            return None
        return self._service.get_workspace_chat_history(db, workspace_id, conversation.id)



    def persist_assistant_turn_message(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        conversation_id: str,
        turn_id: str,
        content: str,
    ):
        self._authorize(
            context,
            action="conversation.history.update",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.upsert_workspace_assistant_turn_message(
            db,
            workspace_id,
            conversation_id,
            turn_id,
            content,
        )

    def acquire_lease(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        lease_token: str,
        conversation_id: str,
        ttl_seconds: int = 300,
    ) -> bool:
        self._authorize(
            context,
            action="conversation.lease.acquire",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.acquire_conversation_lease(
            db,
            workspace_id,
            lease_token,
            conversation_id,
            ttl_seconds,
        )

    def renew_lease(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        lease_token: str,
        conversation_id: str,
        ttl_seconds: int = 300,
    ) -> bool:
        self._authorize(
            context,
            action="conversation.lease.renew",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.renew_conversation_lease(
            db,
            workspace_id,
            lease_token,
            ttl_seconds,
            conversation_id,
        )

    def release_lease(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        lease_token: str,
        conversation_id: str,
        *,
        confirm_readiness: bool = False,
    ) -> bool:
        self._authorize(
            context,
            action="conversation.lease.release",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.release_conversation_lease(
            db,
            workspace_id,
            lease_token,
            conversation_id,
            confirm_readiness=confirm_readiness,
        )


class AgentTurnCases(_ScopedCases):
    """Scoped application seam for long-running agent turn persistence."""

    def __init__(self, service: WorkspaceCoreService, policy: AuthorizationPolicy) -> None:
        super().__init__(policy)
        self._service = service

    def runtime_binding(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ) -> Optional[dict[str, Any]]:
        self._authorize(
            context,
            action="agent_turn.begin",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.agent_runtime_binding(
            db, workspace_id, conversation_id
        )

    def save_runtime_identity(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        sdk_conversation_id: str,
        conversation_id: str,
    ) -> bool:
        self._authorize(
            context,
            action="agent_turn.identity.update",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.save_agent_runtime_identity(
            db,
            workspace_id,
            sdk_conversation_id,
            conversation_id,
        )

    def turn_snapshot(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        turn_id: str,
    ) -> Optional[dict[str, Any]]:
        self._authorize(
            context,
            action="agent_turn.control.read",
            workspace_id=workspace_id,
            resource_kind="turn",
            resource_id=turn_id,
        )
        return self._service.agent_turn_snapshot(db, workspace_id, turn_id)


class BackgroundCases(_ScopedCases):
    """Scheduler-facing scoped reads and writes; pacing remains in scheduler."""

    def __init__(self, service: WorkspaceCoreService, policy: AuthorizationPolicy) -> None:
        super().__init__(policy)
        self._service = service

    def list_candidates(
        self,
        db: Session,
        context: ExecutionContext,
        active_workspace_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="background.candidates.read",
            workspace_id=active_workspace_id,
        )
        return self._service.background_candidates(db, active_workspace_id)

    def iter_candidate_batches(
        self,
        db: Session,
        context: ExecutionContext,
        active_workspace_id: Optional[str] = None,
        *,
        batch_size: int = 256,
    ) -> Iterable[list[dict[str, Any]]]:
        self._authorize(
            context,
            action="background.candidates.read",
            workspace_id=active_workspace_id,
        )
        return self._service.background_candidate_batches(
            db,
            active_workspace_id,
            batch_size=batch_size,
        )

    def workspace_order(
        self,
        db: Session,
        context: ExecutionContext,
    ) -> list[str]:
        self._authorize(
            context,
            action="background.candidates.read",
            workspace_id=None,
        )
        return self._service.background_workspace_order(db)

    def candidate(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[dict[str, Any]]:
        self._authorize(
            context,
            action="background.candidate.read",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        candidate = self._service.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return None
        return self._service._background_candidate_payload(candidate)

    def apply_hydration(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        hydration: Any,
    ) -> bool:
        self._authorize(
            context,
            action="background.candidate.hydrate",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        return self._service.apply_background_hydration(
            db, workspace_id, candidate_id, hydration
        )


class CandidateDecisionCases(_ScopedCases):
    def __init__(
        self,
        decisions: CandidateDecisionService,
        policy: AuthorizationPolicy,
        referentials: ReferentialRevisionService,
    ) -> None:
        super().__init__(policy)
        self._decisions = decisions
        self._referentials = referentials

    def list(self, db: Session, context: ExecutionContext, workspace_id: str) -> list[dict[str, Any]]:
        self._authorize(context, action="candidate_decision.list", workspace_id=workspace_id)
        states = self._decisions.list_states(db, workspace_id)
        candidate_ids = [int(state.candidate_id) for state in states]
        canonical_ids = {
            int(row[0])
            for row in (
                db.query(WorkspaceCandidate.id)
                .filter(
                    WorkspaceCandidate.workspace_id == workspace_id,
                    WorkspaceCandidate.id.in_(candidate_ids),
                    WorkspaceCandidate.merged_into_candidate_id.is_(None),
                )
                .all()
                if candidate_ids
                else []
            )
        }
        payloads = []
        for state in states:
            payload = self._decisions.state_payload(state)
            payload["is_canonical"] = int(state.candidate_id) in canonical_ids
            payloads.append(payload)
        return payloads

    def get(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.read",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        state = self._decisions.get_state(db, workspace_id, candidate_id)
        events = self._decisions.list_events(db, workspace_id, candidate_id)
        return {
            "candidate_id": candidate_id,
            "state": self._decisions.state_payload(state) if state else None,
            "events": [
                {
                    "id": event.id,
                    "dimension": event.dimension,
                    "previous_value": event.previous_value,
                    "new_value": event.new_value,
                    "reason": event.reason,
                    "actor": event.actor,
                    "referential_revision": event.referential_revision,
                    "occurred_at": event.occurred_at,
                }
                for event in events
            ],
        }

    def record_quick_viability(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        status: Any,
        reason: Optional[str],
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.quick_viability",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        state = self._decisions.record_quick_viability(
            db,
            workspace_id,
            candidate_id,
            status,
            reason,
            actor=context.audit_actor(client_actor),
        )
        return self._decisions.state_payload(state)

    def record_semantic_triage(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        result: str,
        rationale: Optional[str],
        referential_revision: str,
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.semantic_triage",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        revision = self._referentials.require_active(
            db,
            workspace_id,
            referential_revision,
            actor=context.audit_actor(client_actor),
        )
        state = self._decisions.record_semantic_triage(
            db,
            workspace_id,
            candidate_id,
            result,
            rationale,
            revision,
            actor=context.audit_actor(client_actor),
        )
        return self._decisions.state_payload(state)

    def set_disposition(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        disposition: str,
        reason: str,
        referential_revision: str,
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.disposition",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        actor = context.audit_actor(client_actor)
        revision = self._referentials.require_active(
            db,
            workspace_id,
            referential_revision,
            actor=actor,
        )
        state = self._decisions.set_user_disposition(
            db,
            workspace_id,
            candidate_id,
            disposition,
            reason,
            actor,
            revision,
        )
        return self._decisions.state_payload(state)

    def set_analysis_lifecycle(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        status: str,
        reason: Optional[str],
        referential_revision: Optional[str],
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.analysis_lifecycle",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        actor = context.audit_actor(client_actor)
        revision = referential_revision
        if revision:
            revision = self._referentials.require_active(
                db,
                workspace_id,
                revision,
                actor=actor,
            )
        state = self._decisions.set_analysis_lifecycle(
            db,
            workspace_id,
            candidate_id,
            status,
            reason,
            actor=actor,
            referential_revision=revision,
        )
        return self._decisions.state_payload(state)

    def set_evidence_eligibility(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        status: str,
        reason: Optional[str],
        referential_revision: str,
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="candidate_decision.evidence_eligibility",
            workspace_id=workspace_id,
            resource_kind="candidate",
            resource_id=str(candidate_id),
        )
        actor = context.audit_actor(client_actor)
        revision = self._referentials.require_active(
            db,
            workspace_id,
            referential_revision,
            actor=actor,
        )
        state = self._decisions.set_evidence_eligibility(
            db,
            workspace_id,
            candidate_id,
            status,
            reason,
            revision,
            actor=actor,
        )
        return self._decisions.state_payload(state)

    def advance_referential(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        revision_id: str,
    ) -> list[dict[str, Any]]:
        self._authorize(context, action="workspace.referential.confirm", workspace_id=workspace_id)
        if self._referentials.lock_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        active = self._referentials.active_revision_id(db, workspace_id)
        requested = " ".join(str(revision_id or "").split())
        if active is not None and requested != active:
            raise ReferentialDraftConflict("formal_draft_required")
        self._referentials.confirm_revision(
            db,
            workspace_id,
            revision_id,
            actor=context.audit_actor(),
        )
        return [self._decisions.state_payload(state) for state in self._decisions.list_states(db, workspace_id)]


class ResearchCohortCases(_ScopedCases):
    def __init__(
        self,
        decisions: CandidateDecisionService,
        policy: AuthorizationPolicy,
    ) -> None:
        super().__init__(policy)
        self._decisions = decisions

    def _scoped_cohort(self, db: Session, workspace_id: str, cohort_id: str):
        cohort = self._decisions.get_cohort(db, cohort_id)
        if cohort.workspace_id != workspace_id:
            raise ValueError("Cohort não pertence ao workspace")
        return cohort

    def list(self, db: Session, context: ExecutionContext, workspace_id: str) -> list[dict[str, Any]]:
        self._authorize(context, action="cohort.list", workspace_id=workspace_id)
        cohorts = self._decisions.list_cohorts(db, workspace_id)
        return [
            {
                "id": cohort.id,
                "workspace_id": cohort.workspace_id,
                "name": cohort.name,
                "description": cohort.description,
                "created_by": cohort.created_by,
                "referential_revision": cohort.referential_revision,
                "created_at": cohort.created_at,
                "updated_at": cohort.updated_at,
                "candidate_ids": self._decisions.get_cohort_candidate_ids(db, cohort.id),
            }
            for cohort in cohorts
        ]

    def create(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        name: str,
        candidate_ids: Sequence[int],
        *,
        description: Optional[str] = None,
        referential_revision: Optional[str] = None,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(context, action="cohort.create", workspace_id=workspace_id)
        cohort = self._decisions.create_cohort(
            db,
            workspace_id,
            name,
            candidate_ids,
            description=description,
            created_by=context.audit_actor(client_actor),
            referential_revision=referential_revision,
        )
        return {
            "id": cohort.id,
            "workspace_id": cohort.workspace_id,
            "name": cohort.name,
            "description": cohort.description,
            "created_by": cohort.created_by,
            "referential_revision": cohort.referential_revision,
            "candidate_ids": self._decisions.get_cohort_candidate_ids(db, cohort.id),
        }

    def add_member(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        cohort_id: str,
        candidate_id: int,
        *,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="cohort.member.add",
            workspace_id=workspace_id,
            resource_kind="cohort",
            resource_id=cohort_id,
        )
        self._scoped_cohort(db, workspace_id, cohort_id)
        member = self._decisions.add_to_cohort(
            db,
            cohort_id,
            candidate_id,
            added_by=context.audit_actor(client_actor),
        )
        return {
            "cohort_id": member.cohort_id,
            "candidate_id": member.candidate_id,
            "position": member.position,
        }

    def remove_member(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        cohort_id: str,
        candidate_id: int,
    ) -> bool:
        self._authorize(
            context,
            action="cohort.member.remove",
            workspace_id=workspace_id,
            resource_kind="cohort",
            resource_id=cohort_id,
        )
        self._scoped_cohort(db, workspace_id, cohort_id)
        return self._decisions.remove_from_cohort(db, cohort_id, candidate_id)

    def download(self, db: Session, context: ExecutionContext, workspace_id: str, cohort_id: str):
        self._authorize(
            context,
            action="cohort.files.download",
            workspace_id=workspace_id,
            resource_kind="cohort",
            resource_id=cohort_id,
        )
        self._scoped_cohort(db, workspace_id, cohort_id)
        return self._decisions.download_cohort_zip(db, cohort_id)
