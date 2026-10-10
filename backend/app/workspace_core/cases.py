"""Scoped application cases for Workspace Core.

Cases coordinate authorization and workspace membership, then delegate to the
module services that own persistence and business invariants. They are split by
use case family so no central application dispatcher is introduced.
"""

from __future__ import annotations

from typing import Any, Optional, Sequence

from sqlalchemy.orm import Session

from app.db.workspace_models import ResearchReferentialRevision, Workspace
from app.procurement import ExecutionClass, ProcurementAcquisition, ResourceKind
from app.procurement.discovery import ProcurementDiscovery
from app.services.candidate_decision_service import CandidateDecisionService

from .execution import AuthorizationPolicy, ExecutionContext
from .referential import ReferentialRevisionService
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
        workspace = self._service.update_criteria(db, workspace_id, criterios)
        return workspace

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
        return self._referentials.confirm_successor(
            db,
            workspace_id,
            actor=context.audit_actor(),
        )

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
        conversation_id: Optional[str] = None,
        *,
        create_default: bool = True,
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
            create_default=create_default,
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
        conversation_id: Optional[str] = None,
    ):
        conversation = self.get(db, context, workspace_id, conversation_id)
        if conversation is None:
            return None
        return self._service.get_workspace_chat_history(db, workspace_id, conversation.id)

    def save_history(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        messages: list[Any],
        *,
        sdk_conversation_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ):
        self._authorize(
            context,
            action="conversation.history.update",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        return self._service.save_workspace_chat_history(
            db,
            workspace_id,
            messages,
            sdk_conversation_id=sdk_conversation_id,
            conversation_id=conversation_id,
        )

    def acquire_lease(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        lease_token: str,
        conversation_id: Optional[str] = None,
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
        conversation_id: Optional[str] = None,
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
        conversation_id: Optional[str] = None,
    ) -> None:
        self._authorize(
            context,
            action="conversation.lease.release",
            workspace_id=workspace_id,
            resource_kind="conversation",
            resource_id=conversation_id,
        )
        self._service.release_conversation_lease(
            db,
            workspace_id,
            lease_token,
            conversation_id,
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
        conversation_id: Optional[str] = None,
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
        conversation_id: Optional[str] = None,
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

    def save_checkpoint(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        checkpoint_json: str,
    ) -> bool:
        self._authorize(
            context,
            action="agent_turn.checkpoint.write",
            workspace_id=workspace_id,
        )
        return self._service.save_agent_checkpoint(
            db, workspace_id, checkpoint_json
        )

    def consume_checkpoint(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
    ) -> Optional[str]:
        self._authorize(
            context,
            action="agent_turn.checkpoint.consume",
            workspace_id=workspace_id,
        )
        return self._service.consume_agent_checkpoint(db, workspace_id)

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
        return [self._decisions.state_payload(state) for state in self._decisions.list_states(db, workspace_id)]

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


class FrozenReportCases(_ScopedCases):
    def __init__(
        self,
        decisions: CandidateDecisionService,
        policy: AuthorizationPolicy,
        referentials: ReferentialRevisionService,
    ) -> None:
        super().__init__(policy)
        self._decisions = decisions
        self._referentials = referentials

    def freeze(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_ids: Sequence[int],
        *,
        exclusion_reasons: Optional[dict[int, str]] = None,
        referential_revision: str,
        metric: Optional[str] = None,
        client_actor: Optional[str] = None,
    ) -> dict[str, Any]:
        self._authorize(context, action="frozen_report.create", workspace_id=workspace_id)
        actor = context.audit_actor(client_actor)
        revision = self._referentials.require_active(
            db,
            workspace_id,
            referential_revision,
            actor=actor,
        )
        report = self._decisions.freeze_report_sample(
            db,
            workspace_id,
            candidate_ids,
            exclusion_reasons=exclusion_reasons,
            referential_revision=revision,
            created_by=actor,
            metric=metric,
        )
        return self._decisions.get_frozen_report(db, report.id)

    def get(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        report_id: str,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="frozen_report.read",
            workspace_id=workspace_id,
            resource_kind="frozen_report",
            resource_id=report_id,
        )
        report = self._decisions.get_frozen_report(db, report_id)
        if report["workspace_id"] != workspace_id:
            raise ValueError("Relatório não pertence ao workspace")
        return report
