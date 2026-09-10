"""Workspace Core lifecycle and durable conversation behavior."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
)
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.services.quick_discard import avaliar_descarte_rapido


logger = logging.getLogger(__name__)


class WorkspaceCoreService:
    """Own workspace/candidate membership and durable conversation invariants."""

    CONVERSATION_TITLE_MAX_LENGTH = 120
    DEFAULT_CONVERSATION_TITLE = "Conversa Principal"

    def __init__(
        self,
        *,
        ingestion_service: Optional[IngestionService] = None,
        decision_service: Optional[CandidateDecisionService] = None,
        default_storage_path_provider: Optional[Callable[[str], str]] = None,
    ) -> None:
        self._ingestion_service = ingestion_service
        self._decisions = decision_service or CandidateDecisionService()
        self._default_storage_path_provider = default_storage_path_provider

    def get_ingestion_service(self, db: Optional[Session] = None) -> IngestionService:
        if self._ingestion_service is not None:
            return self._ingestion_service
        return IngestionService(db_session=db)

    def create_workspace(
        self,
        db: Session,
        descricao_necessidade: str,
        criterios: Dict[str, Any],
        max_pncp_results: int = 200,
        tipo_busca: str = "editais",
        estimated_value_min: Optional[float] = None,
        estimated_value_max: Optional[float] = None,
    ) -> Workspace:
        """Create only durable Workspace state; remote discovery is an application-case concern."""
        criterios = dict(criterios or {})
        if not criterios.get("objeto"):
            criterios["objeto"] = descricao_necessidade

        workspace = Workspace(
            descricao_necessidade=descricao_necessidade,
            criterios_json=json.dumps(criterios, ensure_ascii=False),
            estimated_value_min=estimated_value_min,
            estimated_value_max=estimated_value_max,
            status="fetching",
            tipo_busca=tipo_busca,
            auto_triage_enabled=False,
        )
        db.add(workspace)
        db.commit()
        return workspace

    def persist_discovered_candidates(
        self,
        db: Session,
        workspace_id: str,
        candidates: Sequence[dict[str, Any]],
        *,
        descricao_necessidade: str,
    ) -> Workspace:
        """Persist a Procurement-owned discovery result after revalidating workspace scope."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")

        existing_identities = {
            identity
            for (identity,) in (
                db.query(WorkspaceCandidate.numero_controle_pncp)
                .filter_by(workspace_id=workspace_id)
                .all()
            )
            if identity
        }
        next_rank = len(existing_identities) + 1
        for payload in candidates:
            identity = payload.get("numero_controle_pncp")
            if not identity or identity in existing_identities:
                continue
            rank = next_rank
            next_rank += 1
            existing_identities.add(identity)
            db.add(
                WorkspaceCandidate(
                    workspace_id=workspace.id,
                    numero_controle_pncp=payload["numero_controle_pncp"],
                    title=payload["title"],
                    description=payload["description"],
                    valor_estimado=payload["valor_estimado"],
                    valor_homologado=payload.get("valor_homologado"),
                    sigiloso=payload.get("sigiloso", False),
                    orgao_nome=payload["orgao_nome"],
                    uf=payload["uf"],
                    data_publicacao=payload["data_publicacao"],
                    tipo_documento=payload["tipo_documento"],
                    permite_adesao=payload["permite_adesao"],
                    data_encerramento_proposta=payload.get(
                        "data_encerramento_proposta"
                    ),
                    tem_resultado=payload.get("tem_resultado", False),
                    situacao=payload.get("situacao"),
                    es_rank=rank,
                    semantic_similarity=None,
                    blended_rank=float(rank),
                    embedding_json=None,
                )
            )

        persisted_candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace.id)
            .order_by(WorkspaceCandidate.es_rank.asc(), WorkspaceCandidate.id.asc())
            .all()
        )
        attention_count = 0
        for candidate in persisted_candidates:
            evaluation = avaliar_descarte_rapido(
                situacao=candidate.situacao,
                data_publicacao=candidate.data_publicacao,
                data_encerramento_proposta=candidate.data_encerramento_proposta,
                title=candidate.title,
                description=candidate.description,
                sigiloso=candidate.sigiloso or False,
                arquivos_json=candidate.arquivos_json,
                query_text=descricao_necessidade,
            )
            self._decisions.record_quick_discard(
                db,
                workspace.id,
                candidate.id,
                discarded=evaluation.discard,
                reason=evaluation.justification if evaluation.discard else None,
            )
            attention_count += int(evaluation.discard)

        if attention_count:
            logger.info(
                "Quick Viability: %s/%s candidatos receberam sinal consultivo de atenção",
                attention_count,
                len(persisted_candidates),
            )
        workspace.total_candidates = len(persisted_candidates)
        workspace.status = "ready"
        db.commit()
        db.refresh(workspace)
        return workspace

    @staticmethod
    def get_workspace(db: Session, workspace_id: str) -> Optional[Workspace]:
        return db.query(Workspace).filter_by(id=workspace_id).first()

    def get_candidate_projection(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[Dict[str, Any]]:
        """Return the Workspace-owned fields needed by another application case."""
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )
        if candidate is None:
            return None
        return {
            "id": candidate.id,
            "workspace_id": candidate.workspace_id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "title": candidate.title,
            "orgao_nome": candidate.orgao_nome,
            "uf": candidate.uf,
            "valor_estimado": candidate.valor_estimado,
            "valor_homologado": candidate.valor_homologado,
            "data_publicacao": candidate.data_publicacao,
        }

    def get_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[WorkspaceCandidate]:
        """Return a workspace-owned candidate after enforcing membership in the query."""
        return (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )

    def append_experiential_memory(
        self,
        db: Session,
        workspace_id: str,
        *,
        category: str,
        insight: str,
        max_entries: int = 32,
    ) -> Optional[int]:
        """Append one bounded workspace-memory entry and return the durable count."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        payload = workspace.experiential_memory_json
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (TypeError, json.JSONDecodeError):
                payload = None
        entries = payload.get("entries", []) if isinstance(payload, dict) else []
        if not isinstance(entries, list):
            entries = []
        entries = [entry for entry in entries if isinstance(entry, dict)][-(max_entries - 1) :]
        entries.append(
            {
                "category": category,
                "insight": insight,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        workspace.experiential_memory_json = json.dumps(
            {"schema_version": 1, "entries": entries},
            ensure_ascii=False,
        )
        db.commit()
        return len(entries)

    def save_candidate_analysis(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        *,
        analysis: Dict[str, Any],
        comparison_reasoning: Optional[Dict[str, Any]] = None,
        pending_questions: Optional[str] = None,
        status: str = "analyzed",
    ) -> bool:
        """Persist the supported focused-analysis projection for one scoped candidate."""
        candidate = self.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return False
        candidate.analise_profunda_json = json.dumps(analysis, ensure_ascii=False)
        if comparison_reasoning is not None:
            candidate.raciocinio_comparacao = json.dumps(
                comparison_reasoning, ensure_ascii=False
            )
        if pending_questions is not None:
            candidate.duvidas_pendentes = pending_questions
        candidate.analise_profunda_status = status
        db.commit()
        return True

    def candidate_comparison_snapshot(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[Dict[str, Any]]:
        """Return the local inputs required for model-backed candidate comparison."""
        workspace = self.get_workspace(db, workspace_id)
        candidate = self.get_candidate(db, workspace_id, candidate_id)
        if workspace is None or candidate is None:
            return None
        return {
            "candidate_id": candidate.id,
            "candidate_title": candidate.title,
            "extractions_json": candidate.extracoes_json,
            "criteria_json": workspace.criterios_json,
        }

    def save_candidate_comparison(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        analysis: Dict[str, Any],
    ) -> bool:
        """Persist a model comparison only after the caller revalidates scoped membership."""
        candidate = self.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return False
        candidate.analise_profunda_json = json.dumps(analysis, ensure_ascii=False)
        candidate.analise_profunda_status = "analyzed"
        db.commit()
        return True

    def upsert_candidate_discoveries(
        self,
        db: Session,
        workspace_id: str,
        records: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Persist mode-neutral candidate membership from normalized source facts."""
        if self.get_workspace(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        existing = {
            row.numero_controle_pncp: row
            for row in db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .all()
        }
        projections: List[Dict[str, Any]] = []
        new_rows: List[WorkspaceCandidate] = []
        for record in records:
            identity = str(record.get("numero_controle_pncp") or "").strip()
            if not identity:
                continue
            row = existing.get(identity)
            is_new = row is None
            if row is None:
                row = WorkspaceCandidate(
                    workspace_id=workspace_id,
                    numero_controle_pncp=identity,
                    title=record.get("title") or identity,
                    description=record.get("description"),
                    valor_estimado=record.get("valor_estimado"),
                    valor_homologado=record.get("valor_homologado"),
                    sigiloso=bool(record.get("sigiloso") or False),
                    orgao_nome=record.get("orgao_nome"),
                    uf=record.get("uf"),
                    data_publicacao=record.get("data_publicacao"),
                    tipo_documento=record.get("tipo_documento") or "edital",
                    permite_adesao=record.get("permite_adesao"),
                    data_encerramento_proposta=record.get("data_encerramento_proposta"),
                    tem_resultado=bool(record.get("tem_resultado") or False),
                )
                db.add(row)
                existing[identity] = row
                new_rows.append(row)
            projections.append({"row": row, "new_candidate": is_new})

        if new_rows:
            db.commit()
            for row in new_rows:
                db.refresh(row)

        return [
            {
                "candidate_id": item["row"].id,
                "numero_controle_pncp": item["row"].numero_controle_pncp,
                "title": item["row"].title,
                "orgao_nome": item["row"].orgao_nome,
                "uf": item["row"].uf,
                "valor_estimado": item["row"].valor_estimado,
                "valor_homologado": item["row"].valor_homologado,
                "data_publicacao": item["row"].data_publicacao,
                "new_candidate": item["new_candidate"],
            }
            for item in projections
        ]

    def append_candidate_extraction(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        extraction: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Update the legacy extraction cache while Workspace Core owns the row."""
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )
        if candidate is None:
            return None
        try:
            existing = json.loads(candidate.extracoes_json) if candidate.extracoes_json else []
            if not isinstance(existing, list):
                existing = [existing]
        except (TypeError, ValueError):
            existing = []
        existing.append(extraction)
        candidate.extracoes_json = json.dumps(existing, ensure_ascii=False)
        db.commit()
        db.refresh(candidate)
        return self.get_candidate_projection(db, workspace_id, candidate_id)

    def get_candidates(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 50,
        offset: int = 0,
        exclude_discarded: bool = False,
    ) -> List[WorkspaceCandidate]:
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .all()
        )
        states = {
            state.candidate_id: state
            for state in self._decisions.list_states(db, workspace_id)
        }

        if exclude_discarded:
            candidates = [
                candidate
                for candidate in candidates
                if states.get(candidate.id) is None
                or states[candidate.id].quick_viability != "discarded"
            ]

        return candidates[offset : offset + limit]

    def background_candidates(
        self,
        db: Session,
        active_workspace_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return immutable scheduler candidates in the established queue order."""
        base = db.query(WorkspaceCandidate).filter(
            WorkspaceCandidate.tem_resultado == True  # noqa: E712
        )
        if active_workspace_id:
            active = (
                base.filter(WorkspaceCandidate.workspace_id == active_workspace_id)
                .order_by(
                    WorkspaceCandidate.es_rank.asc().nullslast(),
                    WorkspaceCandidate.id.asc(),
                )
                .all()
            )
            # A workspace-scoped read must never silently widen into a global
            # query. The scheduler may request a separately authorized global
            # fallback when the active workspace has no eligible candidates.
            return [self._background_candidate_payload(row) for row in active]
        rows = (
            db.query(WorkspaceCandidate)
            .join(Workspace, WorkspaceCandidate.workspace_id == Workspace.id)
            .filter(WorkspaceCandidate.tem_resultado == True)  # noqa: E712
            .order_by(
                Workspace.updated_at.desc(),
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .all()
        )
        return [self._background_candidate_payload(row) for row in rows]

    @staticmethod
    def _background_candidate_payload(candidate: WorkspaceCandidate) -> Dict[str, Any]:
        return {
            "id": candidate.id,
            "workspace_id": candidate.workspace_id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
        }

    def apply_background_hydration(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        hydration: Any,
    ) -> bool:
        candidate = self.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return False
        from app.services.candidate_detail import apply_procurement_hydration

        apply_procurement_hydration(candidate, hydration)
        db.commit()
        return True

    def update_criteria(
        self, db: Session, workspace_id: str, new_criterios: Dict[str, Any]
    ) -> Optional[Workspace]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        workspace.criterios_json = json.dumps(new_criterios, ensure_ascii=False)
        workspace.updated_at = datetime.now(timezone.utc)
        self.rerank_workspace(db, workspace_id)
        db.refresh(workspace)
        return workspace

    def rerank_workspace(
        self, db: Session, workspace_id: str
    ) -> List[WorkspaceCandidate]:
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .all()
        )
        for index, candidate in enumerate(candidates):
            if candidate.es_rank is None:
                candidate.es_rank = index + 1
        db.commit()
        return (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .all()
        )

    @classmethod
    def validate_conversation_title(cls, title: str) -> str:
        if not isinstance(title, str):
            raise ValueError("O título da conversa deve ser texto.")
        normalized = " ".join(title.split())
        if not normalized:
            raise ValueError("O título da conversa não pode ficar vazio.")
        if len(normalized) > cls.CONVERSATION_TITLE_MAX_LENGTH:
            raise ValueError(
                f"O título da conversa deve ter no máximo {cls.CONVERSATION_TITLE_MAX_LENGTH} caracteres."
            )
        return normalized

    def _default_conversation_storage_path(self, workspace_id: str) -> str:
        if self._default_storage_path_provider is not None:
            return self._default_storage_path_provider(workspace_id)
        from app.services.maestro_agent import default_sdk_storage_path

        return default_sdk_storage_path(workspace_id)

    def _conversation_storage_path(self, workspace_id: str, conversation_id: str) -> str:
        return str(Path(self._default_conversation_storage_path(workspace_id)) / conversation_id)

    def ensure_default_conversation(
        self, db: Session, workspace_id: str
    ) -> Optional[WorkspaceConversation]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        conversation = (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()
            )
            .first()
        )
        if conversation is not None:
            if not conversation.sdk_storage_path:
                conversation.sdk_storage_path = (
                    workspace.sdk_storage_path
                    or self._default_conversation_storage_path(workspace_id)
                )
            if conversation.sdk_conversation_id is None and workspace.sdk_conversation_id:
                conversation.sdk_conversation_id = workspace.sdk_conversation_id
            workspace.sdk_storage_path = conversation.sdk_storage_path
            return conversation

        conversation = WorkspaceConversation(
            workspace_id=workspace_id,
            title=self.DEFAULT_CONVERSATION_TITLE,
            sdk_conversation_id=workspace.sdk_conversation_id,
            sdk_storage_path=workspace.sdk_storage_path
            or self._default_conversation_storage_path(workspace_id),
        )
        db.add(conversation)
        db.flush()
        (
            db.query(WorkspaceChat)
            .filter(
                WorkspaceChat.workspace_id == workspace_id,
                WorkspaceChat.conversation_id.is_(None),
            )
            .update(
                {WorkspaceChat.conversation_id: conversation.id},
                synchronize_session=False,
            )
        )
        workspace.sdk_storage_path = conversation.sdk_storage_path
        return conversation

    def list_conversations(
        self, db: Session, workspace_id: str
    ) -> List[WorkspaceConversation]:
        if self.ensure_default_conversation(db, workspace_id) is None:
            return []
        db.commit()
        return (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()
            )
            .all()
        )

    def get_conversation(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: Optional[str] = None,
        *,
        create_default: bool = True,
    ) -> Optional[WorkspaceConversation]:
        if conversation_id is None:
            if create_default:
                conversation = self.ensure_default_conversation(db, workspace_id)
                if conversation is not None:
                    db.commit()
                return conversation
            return (
                db.query(WorkspaceConversation)
                .filter_by(workspace_id=workspace_id)
                .order_by(
                    WorkspaceConversation.created_at.asc(),
                    WorkspaceConversation.id.asc(),
                )
                .first()
            )
        return (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id, id=conversation_id)
            .first()
        )

    def agent_runtime_binding(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Return and durably initialize the small AGY conversation binding."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        if conversation_id is not None:
            conversation = self.get_conversation(
                db, workspace_id, conversation_id, create_default=False
            )
            if conversation is None:
                return None
            storage_path = conversation.sdk_storage_path
            if not storage_path:
                storage_path = self._conversation_storage_path(
                    workspace_id, conversation.id
                )
                conversation.sdk_storage_path = storage_path
                db.commit()
            return {
                "conversation_record_id": conversation.id,
                "sdk_conversation_id": conversation.sdk_conversation_id,
                "sdk_storage_path": storage_path,
            }

        storage_path = workspace.sdk_storage_path or self._default_conversation_storage_path(
            workspace_id
        )
        if workspace.sdk_storage_path != storage_path:
            workspace.sdk_storage_path = storage_path
            db.commit()
        return {
            "conversation_record_id": None,
            "sdk_conversation_id": workspace.sdk_conversation_id,
            "sdk_storage_path": storage_path,
        }

    def save_agent_runtime_identity(
        self,
        db: Session,
        workspace_id: str,
        sdk_conversation_id: str,
        conversation_id: Optional[str] = None,
    ) -> bool:
        """Persist an AGY identity to the scoped conversation/workspace binding."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return False
        if conversation_id is not None:
            conversation = self.get_conversation(
                db, workspace_id, conversation_id, create_default=False
            )
            if conversation is None:
                return False
            conversation.sdk_conversation_id = sdk_conversation_id
            default = self.get_conversation(
                db, workspace_id, create_default=False
            )
            if default is not None and default.id == conversation.id:
                workspace.sdk_conversation_id = sdk_conversation_id
                workspace.sdk_storage_path = conversation.sdk_storage_path
        else:
            workspace.sdk_conversation_id = sdk_conversation_id
        db.commit()
        return True

    def save_agent_checkpoint(
        self,
        db: Session,
        workspace_id: str,
        checkpoint_json: str,
    ) -> bool:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return False
        workspace.hitl_state_json = checkpoint_json
        db.commit()
        return True

    def consume_agent_checkpoint(
        self,
        db: Session,
        workspace_id: str,
    ) -> Optional[str]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None or not workspace.hitl_state_json:
            return None
        payload = workspace.hitl_state_json
        workspace.hitl_state_json = None
        db.commit()
        return payload

    def agent_turn_snapshot(
        self,
        db: Session,
        workspace_id: str,
        turn_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Return the small workspace-owned projection needed by live turn control."""
        turn = (
            db.query(WorkspaceTurn)
            .filter_by(id=turn_id, workspace_id=workspace_id)
            .one_or_none()
        )
        if turn is None:
            return None
        return {
            "id": turn.id,
            "conversation_id": turn.conversation_id,
            "outcome_status": turn.outcome_status,
        }

    def acquire_conversation_lease(
        self,
        db: Session,
        workspace_id: str,
        lease_token: str,
        conversation_id: Optional[str] = None,
        ttl_seconds: int = 300,
    ) -> bool:
        """Atomically reserve one scoped conversation for an active turn."""
        if conversation_id is None:
            conversation = self.ensure_default_conversation(db, workspace_id)
        else:
            conversation = self.get_conversation(
                db, workspace_id, conversation_id, create_default=False
            )
        if conversation is None:
            db.rollback()
            return False
        conversation_id = conversation.id
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=ttl_seconds)
        lease = (
            db.query(WorkspaceConversationLease)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
            )
            .with_for_update()
            .first()
        )
        if lease is not None:
            existing_expiry = lease.expires_at
            if existing_expiry.tzinfo is None:
                existing_expiry = existing_expiry.replace(tzinfo=timezone.utc)
            if existing_expiry > now and lease.lease_token != lease_token:
                db.rollback()
                return False
            lease.lease_token = lease_token
            lease.acquired_at = now
            lease.expires_at = expires_at
        else:
            db.add(
                WorkspaceConversationLease(
                    workspace_id=workspace_id,
                    conversation_id=conversation_id,
                    lease_token=lease_token,
                    acquired_at=now,
                    expires_at=expires_at,
                )
            )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return False
        return True

    def release_conversation_lease(
        self,
        db: Session,
        workspace_id: str,
        lease_token: str,
        conversation_id: Optional[str] = None,
    ) -> None:
        query = db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            lease_token=lease_token,
        )
        if conversation_id is not None:
            query = query.filter_by(conversation_id=conversation_id)
        query.delete(synchronize_session=False)
        db.commit()

    def renew_conversation_lease(
        self,
        db: Session,
        workspace_id: str,
        lease_token: str,
        ttl_seconds: int = 300,
        conversation_id: Optional[str] = None,
    ) -> bool:
        query = db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            lease_token=lease_token,
        )
        if conversation_id is not None:
            query = query.filter_by(conversation_id=conversation_id)
        lease = query.first()
        if lease is None:
            return False
        lease.expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        db.commit()
        return True

    def create_conversation(
        self, db: Session, workspace_id: str, title: Optional[str] = None
    ) -> Optional[WorkspaceConversation]:
        if self.get_workspace(db, workspace_id) is None:
            return None
        self.ensure_default_conversation(db, workspace_id)
        conversation = WorkspaceConversation(
            workspace_id=workspace_id,
            title=self.validate_conversation_title(
                "Nova Conversa" if title is None else title
            ),
        )
        db.add(conversation)
        db.flush()
        conversation.sdk_storage_path = self._conversation_storage_path(
            workspace_id, conversation.id
        )
        db.commit()
        db.refresh(conversation)
        return conversation

    def rename_conversation(
        self, db: Session, workspace_id: str, conversation_id: str, title: str
    ) -> Optional[WorkspaceConversation]:
        conversation = self.get_conversation(
            db, workspace_id, conversation_id, create_default=False
        )
        if conversation is None:
            return None
        conversation.title = self.validate_conversation_title(title)
        db.commit()
        db.refresh(conversation)
        return conversation

    def _conversation_lease_is_active(
        self, db: Session, workspace_id: str, conversation: WorkspaceConversation
    ) -> bool:
        default = self.get_conversation(db, workspace_id, create_default=False)
        is_default = default is not None and default.id == conversation.id
        identities = {
            value
            for value in (conversation.id, conversation.sdk_conversation_id)
            if value
        }
        now = datetime.now(timezone.utc)
        for lease in db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id
        ):
            if lease.conversation_id not in identities and not (
                lease.conversation_id is None and is_default
            ):
                continue
            expires_at = lease.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at > now:
                return True
        return False

    def _remove_conversation_storage(
        self,
        workspace_id: str,
        conversation_id: str,
        storage_path: Optional[str],
        *,
        allow_workspace_root: bool = False,
    ) -> None:
        target = Path(
            storage_path or self._conversation_storage_path(workspace_id, conversation_id)
        ).resolve()
        workspace_root = Path(
            self._default_conversation_storage_path(workspace_id)
        ).resolve()
        if target == workspace_root and not allow_workspace_root:
            logger.info(
                "Preserving legacy workspace AGY root while other conversations remain: %s",
                target,
            )
            return
        if target != workspace_root and workspace_root not in target.parents:
            logger.warning(
                "Skipping unsafe AGY storage cleanup for conversation %s: %s",
                conversation_id,
                target,
            )
            return
        if not target.exists():
            return
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()

    def delete_conversation(
        self, db: Session, workspace_id: str, conversation_id: str
    ) -> Optional[Dict[str, Any]]:
        conversation = self.get_conversation(
            db, workspace_id, conversation_id, create_default=False
        )
        if conversation is None:
            return None
        if self._conversation_lease_is_active(db, workspace_id, conversation):
            raise ValueError("Não é possível excluir uma conversa com turno ativo.")
        deleted_id = conversation.id
        deleted_storage_path = conversation.sdk_storage_path
        conversations = (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()
            )
            .all()
        )
        was_only = len(conversations) == 1
        was_default = conversations[0].id == conversation.id
        replacement = next(
            (item for item in conversations if item.id != conversation.id), None
        )
        if replacement is None:
            replacement = WorkspaceConversation(
                workspace_id=workspace_id,
                title=self.DEFAULT_CONVERSATION_TITLE,
            )
            db.add(replacement)
            db.flush()
            replacement.sdk_storage_path = self._conversation_storage_path(
                workspace_id, replacement.id
            )
        workspace = self.get_workspace(db, workspace_id)
        if workspace is not None and was_default:
            workspace.sdk_conversation_id = replacement.sdk_conversation_id
            workspace.sdk_storage_path = replacement.sdk_storage_path
        db.delete(conversation)
        db.commit()
        self._remove_conversation_storage(
            workspace_id,
            deleted_id,
            deleted_storage_path,
            allow_workspace_root=was_only,
        )
        db.refresh(replacement)
        return {
            "deleted_conversation_id": deleted_id,
            "replacement_conversation": replacement,
        }

    def get_workspace_chat_history(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: Optional[str] = None,
    ) -> List[WorkspaceChat]:
        conversation = self.get_conversation(db, workspace_id, conversation_id)
        if conversation is None:
            return []
        return (
            db.query(WorkspaceChat)
            .filter(
                WorkspaceChat.workspace_id == workspace_id,
                WorkspaceChat.conversation_id == conversation.id,
            )
            .order_by(WorkspaceChat.id.asc())
            .all()
        )

    def save_workspace_chat_history(
        self,
        db: Session,
        workspace_id: str,
        messages: List[Any],
        sdk_conversation_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> Optional[List[WorkspaceChat]]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        conversation = self.get_conversation(db, workspace_id, conversation_id)
        if conversation is None:
            return None
        if sdk_conversation_id is not None:
            from app.services.maestro_agent import validate_saved_agent_conversation_id

            validate_saved_agent_conversation_id(sdk_conversation_id)
            conversation.sdk_conversation_id = sdk_conversation_id
            default = self.get_conversation(db, workspace_id)
            if default is not None and conversation.id == default.id:
                workspace.sdk_conversation_id = sdk_conversation_id
        db.query(WorkspaceChat).filter_by(
            workspace_id=workspace_id, conversation_id=conversation.id
        ).delete(synchronize_session="fetch")
        new_chats: list[WorkspaceChat] = []
        for message in messages:
            if isinstance(message, dict):
                getter = message.get
            else:
                getter = lambda name, default=None, item=message: getattr(
                    item, name, default
                )
            role = getter("role")
            chat = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation.id,
                candidate_id=getter("candidate_id"),
                turn_id=getter("turn_id"),
                role=role,
                content=getter("content"),
                reasoning=getter("reasoning") if role == "assistant" else None,
            )
            db.add(chat)
            new_chats.append(chat)
        db.commit()
        for chat in new_chats:
            db.refresh(chat)
        db.refresh(workspace)
        return new_chats
