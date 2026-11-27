"""Workspace Core lifecycle and durable conversation behavior."""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

from sqlalchemy import exists, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.workspace_models import (
    CandidateDiscoveryOccurrence,
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
)
from app.procurement import ResourceKind, ResourceState
from app.integrations.pncp import canonicalizar_numero_controle_compra
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.services.quick_discard import avaliar_descarte_rapido


logger = logging.getLogger(__name__)
_RMTREE_AVOIDS_SYMLINK_ATTACKS = getattr(
    shutil.rmtree, "avoids_symlink_attacks", False
)


class WorkspaceCoreService:
    """Own workspace/candidate membership and durable conversation invariants."""

    CONVERSATION_TITLE_MAX_LENGTH = 120
    _CANDIDATE_WRITE_MAX_ATTEMPTS = 3
    _EDITAL_SEARCH_SUMMARY_KEYS = frozenset(
        {
            "local",
            "modalidade",
            "srp",
            "data_atualizacao",
            "valor_estimado",
            "valor_homologado",
            "sigiloso",
        }
    )
    _LEGACY_ANALYSIS_FIELDS = (
        "potencial_aprofundamento",
        "analise_profunda_json",
        "analise_profunda_status",
        "analise_profunda_updated_at",
        "raciocinio_comparacao",
        "duvidas_pendentes",
    )
    @staticmethod
    def _json_dict(value: Optional[str]) -> Dict[str, Any]:
        if not value:
            return {}
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    DEFAULT_CONVERSATION_TITLE = "Conversa Principal"

    def __init__(
        self,
        *,
        ingestion_service: Optional[IngestionService] = None,
        decision_service: Optional[CandidateDecisionService] = None,
        default_storage_path_provider: Optional[Callable[[str], str]] = None,
        candidate_commit_notifier: Optional[Callable[[str], None]] = None,
        candidate_commit_recorder: Optional[Callable[[Session, str], bool]] = None,
    ) -> None:
        self._ingestion_service = ingestion_service
        self._decisions = decision_service or CandidateDecisionService()
        self._default_storage_path_provider = default_storage_path_provider
        self._candidate_commit_notifier = candidate_commit_notifier
        self._candidate_commit_recorder = candidate_commit_recorder

    @staticmethod
    def _candidate_write_dialect(db: Session) -> str:
        return str(db.get_bind().dialect.name or "").lower()

    @staticmethod
    def _is_sqlite_busy(exc: OperationalError) -> bool:
        message = str(getattr(exc, "orig", exc)).lower()
        return "database is locked" in message or "database table is locked" in message

    @staticmethod
    def _is_canonical_identity_conflict(exc: IntegrityError) -> bool:
        message = str(getattr(exc, "orig", exc)).lower()
        return (
            "uq_workspace_candidate_canonical_identity" in message
            or (
                "workspace_candidates.workspace_id" in message
                and "workspace_candidates.numero_controle_pncp" in message
            )
        )

    def _lock_workspace_for_candidate_write(
        self,
        db: Session,
        workspace_id: str,
    ) -> Optional[Workspace]:
        """Serialize candidate rank assignment before reading the canonical population."""
        query = db.query(Workspace).filter_by(id=workspace_id)
        if self._candidate_write_dialect(db) == "sqlite":
            db.execute(
                text("UPDATE workspaces SET id = id WHERE id = :workspace_id"),
                {"workspace_id": workspace_id},
            )
            return query.first()
        return query.with_for_update().first()

    def _run_candidate_write_with_retry(
        self,
        db: Session,
        operation: Callable[[], Any],
    ) -> Any:
        dialect = self._candidate_write_dialect(db)
        for attempt in range(self._CANDIDATE_WRITE_MAX_ATTEMPTS):
            try:
                return operation()
            except OperationalError as exc:
                retryable = dialect == "sqlite" and self._is_sqlite_busy(exc)
                db.rollback()
                if not retryable or attempt + 1 >= self._CANDIDATE_WRITE_MAX_ATTEMPTS:
                    raise
            except IntegrityError as exc:
                retryable = self._is_canonical_identity_conflict(exc)
                db.rollback()
                if not retryable or attempt + 1 >= self._CANDIDATE_WRITE_MAX_ATTEMPTS:
                    raise
            time.sleep(0.01 * (attempt + 1))
        raise RuntimeError("candidate write retry loop exhausted")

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
        modo_operacao: str = "pesquisa_precos",
        display_title: Optional[str] = None,
        workspace_id: Optional[str] = None,
        commit: bool = True,
    ) -> Workspace:
        """Create only durable Workspace state; remote discovery is an application-case concern."""
        criterios = dict(criterios or {})
        if not criterios.get("objeto"):
            criterios["objeto"] = descricao_necessidade

        workspace_kwargs: Dict[str, Any] = {}
        if workspace_id is not None:
            workspace_kwargs["id"] = workspace_id
        workspace = Workspace(
            **workspace_kwargs,
            descricao_necessidade=descricao_necessidade,
            display_title=display_title,
            criterios_json=json.dumps(criterios, ensure_ascii=False),
            estimated_value_min=estimated_value_min,
            estimated_value_max=estimated_value_max,
            status="fetching",
            tipo_busca=tipo_busca,
            modo_operacao=modo_operacao,
        )
        db.add(workspace)
        if commit:
            db.commit()
            db.refresh(workspace)
        else:
            db.flush()
        return workspace

    @staticmethod
    def set_workspace_status(
        db: Session,
        workspace_id: str,
        status: str,
        *,
        commit: bool = True,
    ) -> Workspace:
        if status not in {"fetching", "ready", "archived"}:
            raise ValueError(f"Status de Workspace inválido: {status}")
        workspace = (
            db.query(Workspace)
            .filter_by(id=workspace_id)
            .with_for_update()
            .one_or_none()
        )
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        workspace.status = status
        if commit:
            db.commit()
            db.refresh(workspace)
        else:
            db.flush()
        return workspace

    def persist_discovered_candidates(
        self,
        db: Session,
        workspace_id: str,
        candidates: Sequence[dict[str, Any]],
        *,
        descricao_necessidade: str,
        commit: bool = True,
        mark_ready: bool = True,
    ) -> Workspace:
        return self._run_candidate_write_with_retry(
            db,
            lambda: self._persist_discovered_candidates_once(
                db,
                workspace_id,
                candidates,
                descricao_necessidade=descricao_necessidade,
                commit=commit,
                mark_ready=mark_ready,
            ),
        )

    def _persist_discovered_candidates_once(
        self,
        db: Session,
        workspace_id: str,
        candidates: Sequence[dict[str, Any]],
        *,
        descricao_necessidade: str,
        commit: bool = True,
        mark_ready: bool = True,
    ) -> Workspace:
        """Persist a Procurement-owned discovery result after revalidating workspace scope."""
        workspace = self._lock_workspace_for_candidate_write(db, workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")

        self._canonicalize_legacy_ata_candidates(db, workspace_id)
        candidates_by_identity = {
            candidate.numero_controle_pncp: candidate
            for candidate in (
                db.query(WorkspaceCandidate)
                .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
                .all()
            )
            if candidate.numero_controle_pncp
        }
        next_rank = max(
            (int(candidate.es_rank or 0) for candidate in candidates_by_identity.values()),
            default=0,
        ) + 1
        candidate_added = False
        for payload in candidates:
            identity = payload.get("numero_controle_pncp")
            if not identity:
                continue
            candidate = candidates_by_identity.get(identity)
            if candidate is None:
                rank = next_rank
                next_rank += 1
                # Hydration includes canonical candidates without published results.
                candidate_added = True
                candidate = WorkspaceCandidate(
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
                    embedding_json=None,
                )
                db.add(candidate)
                db.flush()
                candidates_by_identity[identity] = candidate

            existing_occurrence_keys = {
                (
                    occurrence.source_type,
                    occurrence.source_entity_id,
                    occurrence.query_text,
                )
                for occurrence in candidate.discovery_occurrences
            }
            for occurrence in payload.get("discovery_occurrences", []):
                occurrence_key = (
                    occurrence.get("source_type"),
                    occurrence.get("source_entity_id"),
                    occurrence.get("query_text"),
                )
                if not all(occurrence_key) or occurrence_key in existing_occurrence_keys:
                    continue
                candidate.discovery_occurrences.append(
                    CandidateDiscoveryOccurrence(
                        workspace_id=workspace.id,
                        source_type=occurrence_key[0],
                        source_entity_id=occurrence_key[1],
                        query_text=occurrence_key[2],
                        source_rank=int(occurrence.get("source_rank") or 0),
                        criteria_json=json.dumps(
                            occurrence.get("criteria") or {},
                            ensure_ascii=False,
                        ),
                        payload_json=json.dumps(
                            occurrence.get("source_payload") or {},
                            ensure_ascii=False,
                        ),
                    )
                )
                existing_occurrence_keys.add(occurrence_key)

        persisted_candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace.id, merged_into_candidate_id=None)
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
                commit=commit,
            )
            attention_count += int(evaluation.discard)

        if attention_count:
            logger.info(
                "Quick Viability: %s/%s candidatos receberam sinal consultivo de atenção",
                attention_count,
                len(persisted_candidates),
            )
        workspace.total_candidates = len(persisted_candidates)
        if mark_ready:
            workspace.status = "ready"
        durable_wake_recorded = False
        if candidate_added and self._candidate_commit_recorder is not None:
            durable_wake_recorded = bool(
                self._candidate_commit_recorder(db, workspace_id)
            )
        if commit:
            db.commit()
            db.refresh(workspace)
            if candidate_added and self._candidate_commit_notifier is not None:
                try:
                    self._candidate_commit_notifier(workspace_id)
                except Exception:
                    logger.exception(
                        "Candidate hydration dispatch failed for workspace %s",
                        workspace_id,
                    )
                    if not durable_wake_recorded:
                        raise
        else:
            db.flush()
        return workspace

    def _canonicalize_legacy_ata_candidates(
        self,
        db: Session,
        workspace_id: str,
    ) -> None:
        rows = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        by_identity = {
            row.numero_controle_pncp: row
            for row in rows
            if row.numero_controle_pncp
        }
        for legacy in rows:
            ata_identity = legacy.numero_controle_pncp
            parent_identity = canonicalizar_numero_controle_compra(ata_identity)
            if not parent_identity or parent_identity == ata_identity:
                continue
            parent = by_identity.get(parent_identity)
            if parent is None:
                payload = {
                    column.name: getattr(legacy, column.name)
                    for column in WorkspaceCandidate.__table__.columns
                    if column.name
                    not in {
                        "id",
                        "numero_controle_pncp",
                        "tipo_documento",
                        "merged_into_candidate_id",
                    }
                }
                parent = WorkspaceCandidate(
                    **payload,
                    numero_controle_pncp=parent_identity,
                    tipo_documento="edital",
                    merged_into_candidate_id=None,
                )
                db.add(parent)
                db.flush()
                self._merge_legacy_candidate_data(db, legacy, parent)
                legacy.merged_into_candidate_id = parent.id
                by_identity[parent_identity] = parent
            elif parent.id != legacy.id:
                self._merge_legacy_candidate_data(db, legacy, parent)
                legacy.merged_into_candidate_id = parent.id

            occurrence_key = ("ata", ata_identity, "__legacy_migration__")
            known = {
                (
                    occurrence.source_type,
                    occurrence.source_entity_id,
                    occurrence.query_text,
                )
                for occurrence in parent.discovery_occurrences
            }
            if occurrence_key not in known:
                parent.discovery_occurrences.append(
                    CandidateDiscoveryOccurrence(
                        workspace_id=workspace_id,
                        source_type="ata",
                        source_entity_id=ata_identity,
                        query_text="__legacy_migration__",
                        source_rank=int(legacy.es_rank or 0),
                        criteria_json="{}",
                        payload_json="{}",
                    )
                )
        db.flush()

    def _merge_legacy_candidate_data(
        self,
        db: Session,
        alias: WorkspaceCandidate,
        parent: WorkspaceCandidate,
    ) -> None:
        """Merge Workspace-owned live state while preserving historical owner records."""
        for field in self._LEGACY_ANALYSIS_FIELDS:
            if getattr(parent, field) is None and getattr(alias, field) is not None:
                setattr(parent, field, getattr(alias, field))
        db.flush()
        db.query(WorkspaceChat).filter_by(candidate_id=alias.id).update(
            {WorkspaceChat.candidate_id: parent.id},
            synchronize_session=False,
        )
        self._decisions.merge_candidate_alias(
            db,
            str(parent.workspace_id),
            int(alias.id),
            int(parent.id),
        )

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
        candidate = self.get_candidate(db, workspace_id, candidate_id)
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
            "discovery_occurrences": [
                {
                    "source_type": row.source_type,
                    "source_entity_id": row.source_entity_id,
                    "query_text": row.query_text,
                    "source_rank": row.source_rank,
                    "criteria": self._json_dict(row.criteria_json),
                }
                for row in candidate.discovery_occurrences
            ],
        }

    def get_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> Optional[WorkspaceCandidate]:
        """Return a workspace-owned candidate after enforcing membership in the query."""
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )
        if candidate is None or candidate.merged_into_candidate_id is None:
            return candidate
        canonical = (
            db.query(WorkspaceCandidate)
            .filter_by(
                id=candidate.merged_into_candidate_id,
                workspace_id=workspace_id,
                merged_into_candidate_id=None,
            )
            .first()
        )
        return canonical or candidate

    @staticmethod
    def candidate_alias_ids(
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> tuple[int, ...]:
        aliases = (
            db.query(WorkspaceCandidate.id)
            .filter_by(
                workspace_id=workspace_id,
                merged_into_candidate_id=candidate_id,
            )
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        return tuple(int(row[0]) for row in aliases)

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
        return self._run_candidate_write_with_retry(
            db,
            lambda: self._upsert_candidate_discoveries_once(
                db,
                workspace_id,
                records,
            ),
        )

    def _upsert_candidate_discoveries_once(
        self,
        db: Session,
        workspace_id: str,
        records: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Persist mode-neutral candidate membership from normalized source facts."""
        if self._lock_workspace_for_candidate_write(db, workspace_id) is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        canonical_rows = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .all()
        )
        existing = {
            row.numero_controle_pncp: row
            for row in canonical_rows
            if row.numero_controle_pncp
        }
        next_rank = max((int(row.es_rank or 0) for row in canonical_rows), default=0) + 1
        projections: List[Dict[str, Any]] = []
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
                    situacao=record.get("situacao"),
                    es_rank=next_rank,
                )
                next_rank += 1
                db.add(row)
                existing[identity] = row
            elif record.get("source_type") != "ata":
                for field in (
                    "title",
                    "description",
                    "valor_estimado",
                    "valor_homologado",
                    "sigiloso",
                    "orgao_nome",
                    "uf",
                    "data_publicacao",
                    "tipo_documento",
                    "permite_adesao",
                    "data_encerramento_proposta",
                    "tem_resultado",
                    "situacao",
                ):
                    if field in record:
                        setattr(row, field, record.get(field))
            projections.append({"row": row, "new_candidate": is_new})

        durable_wake_recorded = False
        if (
            any(item["new_candidate"] for item in projections)
            and self._candidate_commit_recorder is not None
        ):
            durable_wake_recorded = bool(
                self._candidate_commit_recorder(db, workspace_id)
            )
        db.commit()
        for item in projections:
            row = item["row"]
            db.refresh(row)
        if (
            self._candidate_commit_notifier is not None
            and any(item["new_candidate"] for item in projections)
        ):
            try:
                self._candidate_commit_notifier(workspace_id)
            except Exception:
                logger.exception(
                    "Candidate hydration dispatch failed for workspace %s",
                    workspace_id,
                )
                if not durable_wake_recorded:
                    raise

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
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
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
        return [
            candidate
            for batch in self.background_candidate_batches(db, active_workspace_id)
            for candidate in batch
        ]

    def background_candidate_batches(
        self,
        db: Session,
        active_workspace_id: Optional[str] = None,
        *,
        batch_size: int = 256,
    ) -> Iterator[List[Dict[str, Any]]]:
        """Stream small scheduler projections without materializing the full corpus."""
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        base = db.query(
            WorkspaceCandidate.id,
            WorkspaceCandidate.workspace_id,
            WorkspaceCandidate.numero_controle_pncp,
        ).filter(WorkspaceCandidate.merged_into_candidate_id.is_(None))
        if active_workspace_id:
            query = (
                base.filter(WorkspaceCandidate.workspace_id == active_workspace_id)
                .order_by(
                    WorkspaceCandidate.es_rank.asc().nullslast(),
                    WorkspaceCandidate.id.asc(),
                )
            )
        else:
            query = (
                base
                .join(Workspace, WorkspaceCandidate.workspace_id == Workspace.id)
                .order_by(
                    Workspace.updated_at.desc(),
                    WorkspaceCandidate.es_rank.asc().nullslast(),
                    WorkspaceCandidate.id.asc(),
                )
            )

        batch: list[Any] = []
        for candidate in query.execution_options(stream_results=True).yield_per(batch_size):
            batch.append(candidate)
            if len(batch) < batch_size:
                continue
            yield self._background_candidate_payloads(db, batch)
            batch = []
        if batch:
            yield self._background_candidate_payloads(db, batch)

    def background_workspace_order(self, db: Session) -> List[str]:
        """Return the small recency projection used when one workspace changes."""
        has_candidate = exists().where(
            WorkspaceCandidate.workspace_id == Workspace.id,
            WorkspaceCandidate.merged_into_candidate_id.is_(None),
        )
        return [
            str(workspace_id)
            for (workspace_id,) in (
                db.query(Workspace.id)
                .filter(has_candidate)
                .order_by(Workspace.updated_at.desc(), Workspace.id.asc())
                .all()
            )
        ]

    def _background_candidate_payloads(
        self,
        db: Session,
        candidates: Sequence[Any],
    ) -> List[Dict[str, Any]]:
        candidate_ids = [candidate.id for candidate in candidates]
        rich_edital_ids: set[int] = set()
        if candidate_ids:
            for offset in range(0, len(candidate_ids), 256):
                occurrences = (
                    db.query(
                        CandidateDiscoveryOccurrence.candidate_id,
                        CandidateDiscoveryOccurrence.payload_json,
                    )
                    .filter(
                        CandidateDiscoveryOccurrence.candidate_id.in_(
                            candidate_ids[offset : offset + 256]
                        ),
                        CandidateDiscoveryOccurrence.source_type == "edital",
                    )
                    .all()
                )
                for candidate_id, payload_json in occurrences:
                    payload = self._json_dict(payload_json)
                    if self._EDITAL_SEARCH_SUMMARY_KEYS.issubset(payload):
                        rich_edital_ids.add(int(candidate_id))

        return [
            self._background_candidate_payload(
                candidate,
                edital_search_summary_complete=candidate.id in rich_edital_ids,
            )
            for candidate in candidates
        ]

    @staticmethod
    def _background_candidate_payload(
        candidate: Any,
        *,
        edital_search_summary_complete: bool = False,
    ) -> Dict[str, Any]:
        return {
            "id": candidate.id,
            "workspace_id": candidate.workspace_id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "edital_search_summary_complete": edital_search_summary_complete,
        }

    def apply_procurement_hydration(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        hydration: Any,
    ) -> bool:
        candidate = self.get_candidate(db, workspace_id, candidate_id)
        if candidate is None:
            return False
        self._apply_procurement_hydration(candidate, hydration)
        db.commit()
        return True

    def apply_background_hydration(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        hydration: Any,
    ) -> bool:
        return self.apply_procurement_hydration(
            db,
            workspace_id,
            candidate_id,
            hydration,
        )

    @staticmethod
    def _apply_procurement_hydration(candidate: WorkspaceCandidate, hydration: Any) -> None:
        """Project owner-provided Procurement facts into legacy Workspace cache columns."""
        metadata_result = hydration.get(ResourceKind.METADATA)
        items_result = hydration.get(ResourceKind.ITEMS)

        def usable(result: Any) -> bool:
            return result.state in {
                ResourceState.FRESH,
                ResourceState.EMPTY,
                ResourceState.STALE,
            }

        try:
            metadata = json.loads(candidate.metadata_json) if candidate.metadata_json else {}
        except (TypeError, ValueError):
            metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}

        if usable(metadata_result):
            incoming = metadata_result.data if isinstance(metadata_result.data, dict) else {}
            incoming = dict(incoming)
            incoming.pop("itens", None)
            metadata.update(incoming)
            if metadata_result.fetched_at is not None:
                candidate.metadata_fetched_at = metadata_result.fetched_at
        if usable(items_result):
            incoming_items = items_result.data if isinstance(items_result.data, list) else []
            existing_items = metadata.get("itens") if isinstance(metadata.get("itens"), list) else []
            if incoming_items or not existing_items:
                metadata["itens"] = incoming_items

        if usable(metadata_result) or usable(items_result):
            candidate.metadata_json = json.dumps(metadata, ensure_ascii=False)
            estimated = metadata.get("valorTotalEstimado")
            if estimated is None:
                calculated = sum(
                    (item.get("valorUnitarioEstimado") or 0.0)
                    * (item.get("quantidade") or 1.0)
                    for item in metadata.get("itens", [])
                    if isinstance(item, dict) and item.get("valorUnitarioEstimado")
                )
                estimated = calculated if calculated else None
            if estimated is not None and candidate.valor_estimado is None:
                candidate.valor_estimado = estimated
            homologated = metadata.get("valorTotalHomologado")
            if homologated is not None and candidate.valor_homologado is None:
                candidate.valor_homologado = homologated
            if metadata.get("sigiloso"):
                candidate.sigiloso = True

        files_result = hydration.get(ResourceKind.CONTRATACAO_FILES)
        if usable(files_result):
            files = files_result.data if isinstance(files_result.data, list) else []
            try:
                existing_files = json.loads(candidate.arquivos_json) if candidate.arquivos_json else []
            except (TypeError, ValueError):
                existing_files = []
            if not isinstance(existing_files, list):
                existing_files = []
            if files or not existing_files:
                candidate.arquivos_json = json.dumps(files, ensure_ascii=False)
                if files_result.fetched_at is not None:
                    candidate.arquivos_fetched_at = files_result.fetched_at

    def update_criteria(
        self, db: Session, workspace_id: str, new_criterios: Dict[str, Any]
    ) -> Optional[Workspace]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        workspace.criterios_json = json.dumps(new_criterios, ensure_ascii=False)
        workspace.updated_at = datetime.now(timezone.utc)
        self._ensure_natural_candidate_order(db, workspace_id)
        db.refresh(workspace)
        return workspace

    def _ensure_natural_candidate_order(
        self, db: Session, workspace_id: str
    ) -> List[WorkspaceCandidate]:
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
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
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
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
        from app.services.agy_storage import default_sdk_storage_path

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
        if conversation_id == "default":
            conversation_id = None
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

    def _conversation_for_update(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: Optional[str],
        *,
        create_default: bool = False,
    ) -> Optional[WorkspaceConversation]:
        """Lock the durable conversation row used to serialize lease/delete races."""
        if conversation_id == "default":
            conversation_id = None
        if conversation_id is None:
            if create_default:
                conversation = self.ensure_default_conversation(db, workspace_id)
                if conversation is None:
                    return None
                conversation_id = conversation.id
            else:
                return (
                    db.query(WorkspaceConversation)
                    .filter_by(workspace_id=workspace_id)
                    .order_by(
                        WorkspaceConversation.created_at.asc(),
                        WorkspaceConversation.id.asc(),
                    )
                    .with_for_update()
                    .first()
                )
        return (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id, id=conversation_id)
            .with_for_update()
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
            "completed_at": turn.completed_at,
            "execution_ready_at": turn.execution_ready_at,
            "ready_for_next_run": turn.execution_ready_at is not None,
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
        conversation = self._conversation_for_update(
            db,
            workspace_id,
            conversation_id,
            create_default=conversation_id is None,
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
                # A terminal turn can still be running its finally/lease
                # cleanup. The lease row remains the exclusivity barrier
                # until its owner releases it.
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
        *,
        confirm_readiness: bool = False,
    ) -> bool:
        if not confirm_readiness:
            return False

        query = db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            lease_token=lease_token,
        )
        if conversation_id is not None:
            query = query.filter_by(conversation_id=conversation_id)
        lease = query.with_for_update().one_or_none()
        if lease is None:
            db.rollback()
            return False

        turn = (
            db.query(WorkspaceTurn)
            .filter_by(
                id=lease_token,
                workspace_id=workspace_id,
                conversation_id=lease.conversation_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if not (
            turn is not None
            and turn.parent_turn_id is None
            and turn.trajectory_kind == "main"
            and turn.trajectory_id == turn.id
            and turn.completed_at is not None
            and turn.outcome_status in {"completed", "failed", "stopped", "cancelled"}
        ):
            db.rollback()
            return False

        # Persist readiness atomically with lease release. A terminal status
        # or an unconfirmed cleanup is deliberately insufficient.
        turn.execution_ready_at = datetime.now(timezone.utc)
        db.delete(lease)
        db.commit()
        return True

    def renew_conversation_lease(
        self,
        db: Session,
        workspace_id: str,
        lease_token: str,
        ttl_seconds: int = 300,
        conversation_id: Optional[str] = None,
    ) -> bool:
        lookup = db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id,
            lease_token=lease_token,
        )
        if conversation_id is not None:
            lookup = lookup.filter_by(conversation_id=conversation_id)
        candidate = lookup.first()
        if candidate is None:
            return False
        conversation_id = candidate.conversation_id
        conversation = self._conversation_for_update(
            db,
            workspace_id,
            conversation_id,
            create_default=False,
        )
        if conversation is None:
            db.rollback()
            return False
        lease = (
            db.query(WorkspaceConversationLease)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                lease_token=lease_token,
            )
            .with_for_update()
            .first()
        )
        if lease is None:
            db.rollback()
            return False
        now = datetime.now(timezone.utc)
        expires_at = lease.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            db.rollback()
            return False
        lease.expires_at = now + timedelta(seconds=ttl_seconds)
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

    @staticmethod
    def _can_pin_directory_fd() -> bool:
        return all(
            (
                hasattr(os, "O_DIRECTORY"),
                hasattr(os, "O_NOFOLLOW"),
                os.open in os.supports_dir_fd,
                os.stat in os.supports_dir_fd,
                os.unlink in os.supports_dir_fd,
                _RMTREE_AVOIDS_SYMLINK_ATTACKS,
            )
        )

    @staticmethod
    def _rmtree_onerror(func, path, exc_info) -> None:
        """Retry read-only removals without allowing cleanup failures to break deletion."""
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception as exc:
            logger.warning(
                "Failed to remove %s during pinned storage cleanup: %s", path, exc
            )

    def _remove_pinned_descendant(self, workspace_root: Path, target: Path) -> None:
        """Remove a contained target relative to a pinned, no-follow workspace fd."""
        relative_target = target.relative_to(workspace_root)
        if not relative_target.parts:
            raise RuntimeError("workspace root must not be removed as a conversation target")

        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        root_fd = os.open(workspace_root, directory_flags)
        parent_fd = root_fd
        try:
            for component in relative_target.parts[:-1]:
                before_open = os.stat(
                    component, dir_fd=parent_fd, follow_symlinks=False
                )
                if not stat.S_ISDIR(before_open.st_mode):
                    raise RuntimeError(f"unsafe non-directory ancestor: {component}")
                child_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                if not os.path.samestat(before_open, os.fstat(child_fd)):
                    os.close(child_fd)
                    raise RuntimeError(f"ancestor changed while opening: {component}")
                if parent_fd != root_fd:
                    os.close(parent_fd)
                parent_fd = child_fd

            name = relative_target.name
            target_info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            if stat.S_ISLNK(target_info.st_mode) or not stat.S_ISDIR(
                target_info.st_mode
            ):
                os.unlink(name, dir_fd=parent_fd)
                return

            shutil.rmtree(name, dir_fd=parent_fd, onerror=self._rmtree_onerror)
        finally:
            if parent_fd != root_fd:
                os.close(parent_fd)
            os.close(root_fd)

    @staticmethod
    def _remove_revalidated_descendant(workspace_root: Path, target: Path) -> None:
        """Fail closed when secure descriptor-pinned cleanup is unavailable."""
        logger.warning(
            "Skipping AGY storage cleanup for %s under %s: secure directory handles "
            "with O_NOFOLLOW are unavailable; leaving the target intact to avoid a "
            "pathname TOCTOU deletion race.",
            target,
            workspace_root,
        )

    def _remove_contained_path(self, workspace_root: Path, target: Path) -> None:
        if self._can_pin_directory_fd():
            self._remove_pinned_descendant(workspace_root, target)
            return
        self._remove_revalidated_descendant(workspace_root, target)

    def _remove_conversation_storage(
        self,
        workspace_id: str,
        conversation_id: str,
        storage_path: Optional[str],
    ) -> None:
        raw_target = Path(
            storage_path or self._conversation_storage_path(workspace_id, conversation_id)
        )
        try:
            workspace_root = Path(
                self._default_conversation_storage_path(workspace_id)
            ).resolve()

            if raw_target.is_symlink():
                symlink_parent = raw_target.parent.resolve()
                if (
                    symlink_parent != workspace_root
                    and workspace_root not in symlink_parent.parents
                ):
                    logger.warning(
                        "Skipping unsafe AGY storage cleanup for conversation %s: foreign symlink %s",
                        conversation_id,
                        raw_target,
                    )
                    return
                self._remove_contained_path(
                    workspace_root, symlink_parent / raw_target.name
                )
                return

            if not raw_target.exists():
                return

            target = raw_target.resolve()
            if target != workspace_root and workspace_root not in target.parents:
                logger.warning(
                    "Skipping unsafe AGY storage cleanup for conversation %s: %s",
                    conversation_id,
                    target,
                )
                return

            if target == workspace_root:
                logger.info(
                    "Preserving workspace AGY root while cleaning conversation-owned state: %s",
                    target,
                )
                if target.is_dir():
                    for asset in (
                        ".system_generated",
                        ".scratch",
                        "trajectory.json",
                        "trajectory.jsonl",
                        "checkpoint.sqlite3",
                    ):
                        asset_path = target / asset
                        if asset_path.exists() or asset_path.is_symlink():
                            self._remove_contained_path(workspace_root, asset_path)
                return

            self._remove_contained_path(workspace_root, target)
        except (OSError, RuntimeError) as exc:
            logger.warning(
                "Skipping AGY storage cleanup for conversation %s after filesystem race: %s",
                conversation_id,
                exc,
            )

    def prepare_conversation_deletion(
        self, db: Session, workspace_id: str, conversation_id: str
    ) -> Optional[WorkspaceConversation]:
        conversation = self._conversation_for_update(
            db,
            workspace_id,
            conversation_id,
            create_default=False,
        )
        if conversation is None:
            return None
        if self._conversation_lease_is_active(db, workspace_id, conversation):
            raise ValueError("Não é possível excluir uma conversa com turno ativo.")
        return conversation

    def delete_conversation(
        self, db: Session, workspace_id: str, conversation_id: str
    ) -> Optional[Dict[str, Any]]:
        conversation = self.prepare_conversation_deletion(db, workspace_id, conversation_id)
        if conversation is None:
            return None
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

    def upsert_workspace_assistant_turn_message(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: str,
        turn_id: str,
        content: str,
    ) -> Optional[WorkspaceChat]:
        """Persist the durable assistant projection owned by the backend turn."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        conversation = self.get_conversation(db, workspace_id, conversation_id)
        if conversation is None:
            return None
        turn = db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
            conversation_id=conversation.id,
        ).one_or_none()
        if turn is None:
            return None
        chat = (
            db.query(WorkspaceChat)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation.id,
                turn_id=turn_id,
                role="assistant",
            )
            .order_by(WorkspaceChat.id.asc())
            .first()
        )
        if chat is None:
            chat = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation.id,
                turn_id=turn_id,
                role="assistant",
                content=content,
            )
            db.add(chat)
        else:
            chat.content = content
        chat.reasoning = None
        db.commit()
        db.refresh(chat)
        return chat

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
        # Server-owned user messages (active-turn steering and new root sends)
        # have a durable client identity. Preserve and reconcile those rows so
        # a late whole-history PUT cannot erase a message accepted earlier by
        # the steering endpoint.
        existing_identified = {
            row.client_message_id: row
            for row in db.query(WorkspaceChat).filter(
                WorkspaceChat.workspace_id == workspace_id,
                WorkspaceChat.conversation_id == conversation.id,
                WorkspaceChat.client_message_id.is_not(None),
            ).all()
        }
        db.query(WorkspaceChat).filter(
            WorkspaceChat.workspace_id == workspace_id,
            WorkspaceChat.conversation_id == conversation.id,
            WorkspaceChat.client_message_id.is_(None),
            ~((WorkspaceChat.role == "assistant") & WorkspaceChat.turn_id.is_not(None)),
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
            turn_id = getter("turn_id")
            client_message_id = getter("client_message_id")
            if role == "assistant" and turn_id:
                # The server owns turn answers, including their first write.
                # A browser snapshot cannot create one while the runtime is
                # still running, or replace an authoritative answer later.
                continue
            chat = existing_identified.get(client_message_id) if client_message_id else None
            if chat is None:
                chat = WorkspaceChat(
                    workspace_id=workspace_id,
                    conversation_id=conversation.id,
                    client_message_id=client_message_id,
                )
                db.add(chat)
            chat.candidate_id = getter("candidate_id")
            chat.turn_id = turn_id or chat.turn_id
            chat.role = role
            chat.content = getter("content")
            chat.reasoning = getter("reasoning") if role == "assistant" else None
            incoming_delivery = getter("delivery_state")
            # Delivery state for a server-owned steering message is monotonic.
            # A stale browser snapshot may still say ``pending`` after the
            # runtime has already applied/promoted the message; never let that
            # transitional PUT regress the authoritative server state.
            if chat.delivery_state is None:
                chat.delivery_state = incoming_delivery
            new_chats.append(chat)
        db.commit()
        db.refresh(workspace)
        return self.get_workspace_chat_history(db, workspace_id, conversation.id)
