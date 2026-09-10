"""Workspace Core lifecycle and durable conversation behavior."""

from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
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
        db.refresh(workspace)

        termo_busca = criterios.get("objeto") or descricao_necessidade
        sinonimos = criterios.get("sinonimos_tecnicos", [])
        search_terms = [termo_busca] + [
            item for item in sinonimos if item and item != termo_busca
        ][:3]
        ingestion = self.get_ingestion_service(db)
        raw_by_identity: dict[str, dict[str, Any]] = {}
        limit_per_term = min(100, max_pncp_results)

        def ata_payload(ata: Any) -> dict[str, Any]:
            return {
                "numero_controle_pncp": ata.numero_controle_pncp_ata,
                "title": f"Ata {ata.numero_ata or ''}",
                "description": ata.objeto,
                "valor_estimado": ata.valor_estimado,
                "valor_homologado": ata.valor_homologado,
                "sigiloso": False,
                "orgao_nome": ata.orgao_nome,
                "uf": ata.uf,
                "data_publicacao": getattr(ata, "data_publicacao_pncp", None),
                "tipo_documento": "ata",
                "permite_adesao": ata.permite_adesao,
                "data_encerramento_proposta": None,
                "tem_resultado": True,
                "situacao": ata.situacao,
            }

        def edital_payload(edital: Any) -> dict[str, Any]:
            return {
                "numero_controle_pncp": edital.numero_controle_pncp,
                "title": edital.title,
                "description": edital.description,
                "valor_estimado": edital.valorTotalEstimado,
                "valor_homologado": edital.valorTotalHomologado,
                "sigiloso": getattr(edital, "sigiloso", False),
                "orgao_nome": edital.orgao_nome,
                "uf": edital.uf,
                "data_publicacao": edital.data_publicacao_pncp,
                "tipo_documento": "edital",
                "permite_adesao": None,
                "data_encerramento_proposta": getattr(
                    edital, "data_encerramento_proposta", None
                ),
                "tem_resultado": getattr(edital, "existe_resultado", False),
                "situacao": getattr(edital, "situacao", None),
            }

        for term in search_terms:
            if len(raw_by_identity) >= max_pncp_results:
                break
            try:
                if tipo_busca in ("editais", "ambos"):
                    for edital in ingestion.buscar_lista_contratacoes(
                        termo_busca=term, max_resultados=limit_per_term
                    ):
                        raw_by_identity.setdefault(
                            edital.numero_controle_pncp, edital_payload(edital)
                        )
                if tipo_busca in ("atas", "ambos"):
                    for ata in ingestion.buscar_atas_rp(
                        palavra_chave=term, tamanho_pagina=limit_per_term
                    ):
                        raw_by_identity.setdefault(
                            ata.numero_controle_pncp, ata_payload(ata)
                        )
            except Exception as exc:
                logger.error("Error searching for term '%s': %s", term, exc)

        if not raw_by_identity:
            stop_words = {
                "compra",
                "contratacao",
                "empresa",
                "especializada",
                "prestacao",
                "servicos",
                "para",
                "festa",
                "cidade",
                "estado",
                "orgao",
                "municipio",
                "aquisicao",
                "projeto",
                "fornecimento",
            }
            words = [
                word.lower()
                for word in re.findall(
                    r"\b[a-zA-ZáéíóúãõâêîôûçÁÉÍÓÚÃÕÂÊÎÔÛÇ]{4,}\b",
                    termo_busca,
                )
                if word.lower() not in stop_words
            ]
            for keyword in words:
                try:
                    for edital in ingestion.buscar_lista_contratacoes(
                        termo_busca=keyword, max_resultados=limit_per_term
                    ):
                        raw_by_identity.setdefault(
                            edital.numero_controle_pncp, edital_payload(edital)
                        )
                        if len(raw_by_identity) >= max_pncp_results:
                            break
                except Exception as exc:
                    logger.error("Error in keyword fallback '%s': %s", keyword, exc)

        candidates = list(raw_by_identity.values())[:max_pncp_results]
        for index, payload in enumerate(candidates):
            rank = index + 1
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
                len(candidates),
            )
        workspace.total_candidates = len(candidates)
        workspace.status = "ready"
        db.commit()
        db.refresh(workspace)
        return workspace

    @staticmethod
    def get_workspace(db: Session, workspace_id: str) -> Optional[Workspace]:
        return db.query(Workspace).filter_by(id=workspace_id).first()

    def get_candidates(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 50,
        offset: int = 0,
        triagem_resultado: Optional[str] = None,
        slm_tier: Optional[str] = None,
        user_flag: Optional[str] = None,
        exclude_discarded: bool = False,
    ) -> List[WorkspaceCandidate]:
        return (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )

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

    def flag_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        user_flag: Optional[str],
    ) -> Optional[WorkspaceCandidate]:
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )
        if candidate is None:
            return None
        candidate.user_flag = user_flag
        candidate.user_flag_at = datetime.now(timezone.utc) if user_flag else None
        db.commit()
        self.rerank_workspace(db, workspace_id)
        db.refresh(candidate)
        return candidate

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
