import logging
from typing import Dict, Any, Mapping, Optional, Sequence
from sqlalchemy import func, text
from sqlalchemy.orm import Session, load_only

from app.candidate_dossier import CandidateDossierCases
from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
)
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.price_evidence_models import PriceObservation
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.workspace_context import WorkspaceContextAssembler, WorkspaceTurnContext
from app.procurement import (
    ProcurementAcquisition,
    ProcurementDocumentService,
    ProcurementFileService,
    get_procurement_acquisition,
)
from app.workspace_core import AuthorizationPolicy, ExecutionContext, PermitAllAuthorizationPolicy

logger = logging.getLogger(__name__)

class WorkspaceContextService:
    """Assemble bounded agent context from workspace, decision and Procurement state."""

    DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES = CandidateDossierCases.DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES

    def __init__(
        self,
        decision_service: Optional[CandidateDecisionService] = None,
        context_assembler: Optional[WorkspaceContextAssembler] = None,
        procurement_acquisition: Optional[ProcurementAcquisition] = None,
        procurement_files: Optional[ProcurementFileService] = None,
        procurement_documents: Optional[ProcurementDocumentService] = None,
        dossier_cases: Optional[CandidateDossierCases] = None,
        authorization_policy: Optional[AuthorizationPolicy] = None,
        focus_download_limit_bytes: int = DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES,
    ):
        self._policy = authorization_policy or PermitAllAuthorizationPolicy()
        self._decision_service = decision_service or CandidateDecisionService()
        if focus_download_limit_bytes < 1:
            raise ValueError("focus_download_limit_bytes must be positive")
        self._context_assembler = context_assembler or WorkspaceContextAssembler()
        acquisition = procurement_acquisition or get_procurement_acquisition()
        self._dossier_cases = dossier_cases or CandidateDossierCases(
            policy=self._policy,
            procurement_acquisition=acquisition,
            procurement_files=procurement_files,
            procurement_documents=procurement_documents,
            decision_service=self._decision_service,
            focus_download_limit_bytes=focus_download_limit_bytes,
        )

    @property
    def context_assembler(self) -> WorkspaceContextAssembler:
        return self._context_assembler

    def choose_autonomous_candidate_id(
        self, db: Session, workspace_id: str
    ) -> Optional[int]:
        """Choose from the canonical transient focus queue without hydration."""
        queue = self._decision_service.get_focus_queue(db, workspace_id)
        return queue[0].id if queue else None

    def resolve_candidate_ids(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Sequence[int],
    ) -> tuple[int, ...]:
        """Resolve explicit references to canonical candidates within one Workspace."""
        ordered_ids: list[int] = []
        seen_input: set[int] = set()
        for raw_id in candidate_ids:
            candidate_id = int(raw_id)
            if candidate_id in seen_input:
                continue
            seen_input.add(candidate_id)
            ordered_ids.append(candidate_id)
        if not ordered_ids:
            return ()

        rows = (
            db.query(WorkspaceCandidate.id, WorkspaceCandidate.merged_into_candidate_id)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id.in_(ordered_ids),
            )
            .all()
        )
        by_id = {int(row.id): row for row in rows}
        missing = [candidate_id for candidate_id in ordered_ids if candidate_id not in by_id]
        if missing:
            raise KeyError(f"candidate reference not found in workspace: {missing[0]}")

        canonical_ids = {
            int(row.merged_into_candidate_id or row.id)
            for row in rows
        }
        canonical_rows = (
            db.query(WorkspaceCandidate.id)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id.in_(canonical_ids),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .all()
        )
        valid_canonical_ids = {int(row[0]) for row in canonical_rows}
        if canonical_ids != valid_canonical_ids:
            raise KeyError("canonical candidate reference not found in workspace")

        resolved: list[int] = []
        seen_canonical: set[int] = set()
        for candidate_id in ordered_ids:
            row = by_id[candidate_id]
            canonical_id = int(row.merged_into_candidate_id or row.id)
            if canonical_id in seen_canonical:
                continue
            seen_canonical.add(canonical_id)
            resolved.append(canonical_id)
        return tuple(resolved)

    def build_maestro_turn_snapshot(
        self,
        db: Session,
        workspace_id: str,
        *,
        message: str,
        context: Optional[ExecutionContext] = None,
        authorization_policy: Optional[AuthorizationPolicy] = None,
        selected_candidate_id: Optional[int] = None,
        autonomous_candidate_id: Optional[int] = None,
        referenced_candidate_ids: Sequence[int] = (),
        investigation_id: Optional[str] = None,
        price_collection_goals: Optional[Mapping[str, int]] = None,
        previous_conversation_revision: Optional[str] = None,
    ) -> dict[str, Any]:
        """Read the current domain projection once, with no dossier hydration."""
        from app.services.workspace_context import MaestroSnapshotAssembler

        snapshot = MaestroSnapshotAssembler(
            self._decision_service, authorization_policy or self._policy,
        ).build(
            db, workspace_id, message=message,
            context=context or ExecutionContext.system(workspace_id, subject="workspace-context"),
            selected_candidate_id=selected_candidate_id,
            autonomous_candidate_id=autonomous_candidate_id,
            referenced_candidate_ids=referenced_candidate_ids,
            investigation_id=investigation_id,
            price_collection_goals=price_collection_goals or {},
            resolve_candidates=self.resolve_candidate_ids,
        )
        revision = snapshot["referential"]["revision"]
        snapshot["referential"]["previous_conversation_revision"] = previous_conversation_revision
        snapshot["referential"]["changed_since_previous_turn"] = (
            revision != previous_conversation_revision
            if revision and previous_conversation_revision else None
        )
        return snapshot

    def build_workspace_turn_context(
        self,
        db: Session,
        workspace_id: str,
        *,
        context: Optional[ExecutionContext] = None,
        at_reference: Optional[str] = None,
        selected_candidate_id: Optional[int] = None,
        autonomous_candidate_id: Optional[int] = None,
    ) -> WorkspaceTurnContext:
        """Build the compact directory and optional canonical Focus Packet."""
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")

        candidates = (
            db.query(WorkspaceCandidate)
            .options(
                load_only(
                    WorkspaceCandidate.id,
                    WorkspaceCandidate.workspace_id,
                    WorkspaceCandidate.numero_controle_pncp,
                    WorkspaceCandidate.title,
                    WorkspaceCandidate.description,
                    WorkspaceCandidate.orgao_nome,
                    WorkspaceCandidate.uf,
                    WorkspaceCandidate.tipo_documento,
                    WorkspaceCandidate.data_publicacao,
                    WorkspaceCandidate.data_encerramento_proposta,
                    WorkspaceCandidate.valor_estimado,
                    WorkspaceCandidate.valor_homologado,
                    WorkspaceCandidate.situacao,
                    WorkspaceCandidate.es_rank,
                    WorkspaceCandidate.metadata_fetched_at,
                    WorkspaceCandidate.arquivos_fetched_at,
                    WorkspaceCandidate.analise_profunda_status,
                    WorkspaceCandidate.analise_profunda_updated_at,
                )
            )
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .order_by(WorkspaceCandidate.es_rank.asc(), WorkspaceCandidate.id.asc())
            .all()
        )
        states = {
            state.candidate_id: state
            for state in self._decision_service.list_states(db, workspace_id)
        }
        counts = self._directory_counts(db, workspace_id, candidates)
        directory_records = [
            self._directory_record(candidate, states.get(candidate.id), counts.get(candidate.id))
            for candidate in candidates
        ]
        statistics = self._directory_statistics(candidates, states.values(), counts)
        directory = self._context_assembler.build_directory(directory_records, statistics)
        requested = at_reference
        if requested is None:
            requested = (
                str(selected_candidate_id)
                if selected_candidate_id is not None
                else str(autonomous_candidate_id)
                if autonomous_candidate_id is not None
                else None
            )
        if requested is None:
            return WorkspaceTurnContext(directory=directory)

        candidate_id = self._resolve_candidate_reference(
            db,
            workspace_id,
            directory,
            requested,
        )
        execution_context = context or ExecutionContext.system(
            workspace_id,
            subject="workspace-context",
        )
        focus_packet = self._dossier_cases.focus_packet(
            db,
            execution_context,
            workspace_id,
            candidate_id,
        )
        return WorkspaceTurnContext(directory=directory, focus_packet=focus_packet)

    @staticmethod
    def _resolve_candidate_reference(
        db: Session,
        workspace_id: str,
        directory: Any,
        reference: str,
    ) -> int:
        if not isinstance(reference, str):
            raise ValueError("candidate reference must be a string")
        normalized = reference.strip()
        if normalized.startswith("@"):
            normalized = normalized[1:]
        if normalized.startswith("candidate-"):
            normalized = normalized[len("candidate-") :]
        for card in directory.candidates:
            if str(card.candidate_id) == normalized:
                return int(card.candidate_id)
        try:
            candidate_id = int(normalized)
        except ValueError:
            candidate_id = None
        if candidate_id is not None:
            alias = (
                db.query(WorkspaceCandidate)
                .filter_by(id=candidate_id, workspace_id=workspace_id)
                .first()
            )
            if alias is not None and alias.merged_into_candidate_id is not None:
                canonical_id = int(alias.merged_into_candidate_id)
                if any(str(card.candidate_id) == str(canonical_id) for card in directory.candidates):
                    return canonical_id
        raise KeyError(f"candidate reference not found: {reference}")

    @staticmethod
    def _effective_user_disposition(
        candidate: WorkspaceCandidate,
        state: Optional[CandidateDecisionState],
    ) -> str:
        return CandidateDecisionService.effective_user_disposition(candidate, state)

    @staticmethod
    def _directory_record(
        candidate: WorkspaceCandidate,
        state: Optional[CandidateDecisionState],
        counts: Optional[Mapping[str, Optional[int]]] = None,
    ) -> Dict[str, Any]:
        """Map card fields and precomputed cache counts into the directory."""
        counts = counts or {}
        legacy_analysis_status = {
            "pending": "not_started",
            "scanning": "running",
            "analyzed": "completed",
        }.get(
            (candidate.analise_profunda_status or "").strip().lower(),
            candidate.analise_profunda_status or "not_started",
        )
        return {
            "id": candidate.id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "title": candidate.title,
            "description": candidate.description,
            "orgao_nome": candidate.orgao_nome,
            "uf": candidate.uf,
            "modality": candidate.tipo_documento,
            "data_publicacao": candidate.data_publicacao,
            "data_encerramento_proposta": candidate.data_encerramento_proposta,
            "valor_estimado": candidate.valor_estimado,
            "valor_homologado": candidate.valor_homologado,
            "situacao": candidate.situacao,
            "quick_viability": state.quick_viability if state else "unknown",
            "semantic_triage": (
                state.semantic_triage if state and state.semantic_triage != "unknown"
                else "PENDENTE"
            ),
            "evidence_status": state.evidence_eligibility if state else "unknown",
            "user_disposition": WorkspaceContextService._effective_user_disposition(
                candidate, state
            ),
            "analysis_status": (
                state.analysis_lifecycle
                if state
                else legacy_analysis_status
            ),
            "item_count": counts.get("item_count"),
            "evidence_count": counts.get("evidence_count"),
            "file_count": counts.get("file_count"),
            "file_size_bytes": counts.get("file_size_bytes"),
            "natural_rank": candidate.es_rank,
            "metadata_fetched_at": candidate.metadata_fetched_at,
            "files_fetched_at": candidate.arquivos_fetched_at,
            "updated_at": candidate.analise_profunda_updated_at,
        }
    @staticmethod
    def _directory_statistics(
        candidates: Sequence[WorkspaceCandidate],
        states: Sequence[CandidateDecisionState],
        counts: Optional[Mapping[int, Mapping[str, Optional[int]]]] = None,
    ) -> Dict[str, Any]:
        state_by_candidate = {state.candidate_id: state for state in states}
        triage_counts: Dict[str, int] = {}
        disposition_counts: Dict[str, int] = {}
        lifecycle_counts: Dict[str, int] = {}
        evidence_counts: Dict[str, int] = {}
        quick_viability_counts: Dict[str, int] = {}
        records: list[Dict[str, Any]] = []
        for candidate in candidates:
            state = state_by_candidate.get(candidate.id)
            record = WorkspaceContextService._directory_record(
                candidate, state, (counts or {}).get(candidate.id)
            )
            records.append(record)
            triage = record["semantic_triage"]
            triage_counts[triage] = triage_counts.get(triage, 0) + 1
            for target, value in (
                (quick_viability_counts, record["quick_viability"]),
                (disposition_counts, record["user_disposition"]),
                (lifecycle_counts, record["analysis_status"]),
                (evidence_counts, record["evidence_status"]),
            ):
                target[value] = target.get(value, 0) + 1
        return {
            "total_candidates": len(candidates),
            "triage_counts": triage_counts,
            "quick_viability_counts": quick_viability_counts,
            "user_disposition_counts": disposition_counts,
            "analysis_lifecycle_counts": lifecycle_counts,
            "evidence_eligibility_counts": evidence_counts,
            "total_items": sum(record.get("item_count") or 0 for record in records),
            "total_evidence": sum(record.get("evidence_count") or 0 for record in records),
            "total_files": sum(record.get("file_count") or 0 for record in records),
            "total_file_size_bytes": sum(
                record.get("file_size_bytes") or 0 for record in records
            ),
        }

    @staticmethod
    def _nonnegative_integer(value: Any) -> Optional[int]:
        if value is None or isinstance(value, bool):
            return None
        try:
            number = int(float(value))
        except (TypeError, ValueError, OverflowError):
            return None
        return number if number >= 0 else None

    @classmethod
    def _sqlite_cached_counts(
        cls, db: Session, workspace_id: str
    ) -> Dict[int, Dict[str, Optional[int]]]:
        """Project counts in SQL without deserializing ORM JSON columns.

        SQLite is the local test/development backend. Other backends may add
        denormalized scalar count columns; those are read by
        ``_directory_counts`` below without touching JSON payloads.
        """
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "sqlite":
            return {}
        try:
            rows = db.execute(
                text(
                    """
                    WITH normalized AS (
                        SELECT id, metadata_json,
                            CASE
                                WHEN arquivos_json IS NULL OR json_valid(arquivos_json) = 0 THEN NULL
                                WHEN json_type(arquivos_json) = 'array' THEN arquivos_json
                                ELSE COALESCE(
                                    json_extract(arquivos_json, '$.files'),
                                    json_extract(arquivos_json, '$.arquivos'),
                                    json_extract(arquivos_json, '$.documents')
                                )
                            END AS arquivos,
                            CASE
                                WHEN atas_json IS NULL OR json_valid(atas_json) = 0 THEN NULL
                                WHEN json_type(atas_json) = 'array' THEN atas_json
                                ELSE COALESCE(
                                    json_extract(atas_json, '$.files'),
                                    json_extract(atas_json, '$.arquivos'),
                                    json_extract(atas_json, '$.documents')
                                )
                            END AS atas,
                            CASE
                                WHEN contratos_json IS NULL OR json_valid(contratos_json) = 0 THEN NULL
                                WHEN json_type(contratos_json) = 'array' THEN contratos_json
                                ELSE COALESCE(
                                    json_extract(contratos_json, '$.files'),
                                    json_extract(contratos_json, '$.arquivos'),
                                    json_extract(contratos_json, '$.documents')
                                )
                            END AS contratos
                        FROM workspace_candidates
                        WHERE workspace_id = :workspace_id
                    )
                    SELECT id,
                        CASE
                            WHEN metadata_json IS NULL OR json_valid(metadata_json) = 0 THEN NULL
                            WHEN json_type(metadata_json) = 'array' THEN json_array_length(metadata_json)
                            ELSE COALESCE(
                                json_array_length(json_extract(metadata_json, '$.itens')),
                                json_array_length(json_extract(metadata_json, '$.items')),
                                json_array_length(json_extract(metadata_json, '$.line_items'))
                            )
                        END AS item_count,
                        CASE
                            WHEN arquivos IS NULL AND atas IS NULL AND contratos IS NULL THEN NULL
                            ELSE COALESCE(json_array_length(arquivos), 0)
                               + COALESCE(json_array_length(atas), 0)
                               + COALESCE(json_array_length(contratos), 0)
                        END AS file_count,
                        CASE
                            WHEN arquivos IS NULL AND atas IS NULL AND contratos IS NULL THEN NULL
                            ELSE COALESCE((SELECT SUM(CASE
                                WHEN json_type(value) IN ('integer', 'real') THEN CAST(value AS INTEGER)
                                ELSE COALESCE(
                                    CAST(json_extract(value, '$.size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size') AS INTEGER),
                                    CAST(json_extract(value, '$.original_size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho_original') AS INTEGER),
                                    CAST(json_extract(value, '$.size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho') AS INTEGER)
                                )
                            END) FROM json_each(arquivos)), 0)
                            + COALESCE((SELECT SUM(CASE
                                WHEN json_type(value) IN ('integer', 'real') THEN CAST(value AS INTEGER)
                                ELSE COALESCE(
                                    CAST(json_extract(value, '$.size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size') AS INTEGER),
                                    CAST(json_extract(value, '$.original_size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho_original') AS INTEGER),
                                    CAST(json_extract(value, '$.size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho') AS INTEGER)
                                )
                            END) FROM json_each(atas)), 0)
                            + COALESCE((SELECT SUM(CASE
                                WHEN json_type(value) IN ('integer', 'real') THEN CAST(value AS INTEGER)
                                ELSE COALESCE(
                                    CAST(json_extract(value, '$.size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size_bytes') AS INTEGER),
                                    CAST(json_extract(value, '$.file_size') AS INTEGER),
                                    CAST(json_extract(value, '$.original_size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho_original') AS INTEGER),
                                    CAST(json_extract(value, '$.size') AS INTEGER),
                                    CAST(json_extract(value, '$.tamanho') AS INTEGER)
                                )
                            END) FROM json_each(contratos)), 0)
                        END AS file_size_bytes
                    FROM normalized
                    """
                ),
                {"workspace_id": workspace_id},
            ).mappings()
            return {
                int(row["id"]): {
                    "item_count": row["item_count"],
                    "file_count": row["file_count"],
                    "file_size_bytes": row["file_size_bytes"],
                }
                for row in rows
            }
        except Exception as exc:
            logger.warning("Unable to project cached directory counts: %s", exc)
            return {}

    @classmethod
    def _postgres_cached_counts(
        cls, db: Session, workspace_id: str
    ) -> Dict[int, Dict[str, Optional[int]]]:
        """Project the same compact counts with PostgreSQL JSONB functions."""
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            return {}
        try:
            rows = db.execute(
                text(
                    """
                    WITH source AS (
                        SELECT id,
                            CASE WHEN pg_input_is_valid(NULLIF(metadata_json, ''), 'jsonb')
                                THEN NULLIF(metadata_json, '')::jsonb END AS metadata,
                            CASE WHEN pg_input_is_valid(NULLIF(arquivos_json, ''), 'jsonb')
                                THEN NULLIF(arquivos_json, '')::jsonb END AS arquivos_raw,
                            CASE WHEN pg_input_is_valid(NULLIF(atas_json, ''), 'jsonb')
                                THEN NULLIF(atas_json, '')::jsonb END AS atas_raw,
                            CASE WHEN pg_input_is_valid(NULLIF(contratos_json, ''), 'jsonb')
                                THEN NULLIF(contratos_json, '')::jsonb END AS contratos_raw
                        FROM workspace_candidates
                        WHERE workspace_id = :workspace_id
                    ), normalized AS (
                        SELECT id, metadata,
                            CASE
                                WHEN arquivos_raw IS NULL THEN NULL
                                WHEN jsonb_typeof(arquivos_raw) = 'array' THEN arquivos_raw
                                ELSE COALESCE(
                                    CASE WHEN jsonb_typeof(arquivos_raw -> 'files') = 'array'
                                        THEN arquivos_raw -> 'files' END,
                                    CASE WHEN jsonb_typeof(arquivos_raw -> 'arquivos') = 'array'
                                        THEN arquivos_raw -> 'arquivos' END,
                                    CASE WHEN jsonb_typeof(arquivos_raw -> 'documents') = 'array'
                                        THEN arquivos_raw -> 'documents' END
                                )
                            END AS arquivos,
                            CASE
                                WHEN atas_raw IS NULL THEN NULL
                                WHEN jsonb_typeof(atas_raw) = 'array' THEN atas_raw
                                ELSE COALESCE(
                                    CASE WHEN jsonb_typeof(atas_raw -> 'files') = 'array'
                                        THEN atas_raw -> 'files' END,
                                    CASE WHEN jsonb_typeof(atas_raw -> 'arquivos') = 'array'
                                        THEN atas_raw -> 'arquivos' END,
                                    CASE WHEN jsonb_typeof(atas_raw -> 'documents') = 'array'
                                        THEN atas_raw -> 'documents' END
                                )
                            END AS atas,
                            CASE
                                WHEN contratos_raw IS NULL THEN NULL
                                WHEN jsonb_typeof(contratos_raw) = 'array' THEN contratos_raw
                                ELSE COALESCE(
                                    CASE WHEN jsonb_typeof(contratos_raw -> 'files') = 'array'
                                        THEN contratos_raw -> 'files' END,
                                    CASE WHEN jsonb_typeof(contratos_raw -> 'arquivos') = 'array'
                                        THEN contratos_raw -> 'arquivos' END,
                                    CASE WHEN jsonb_typeof(contratos_raw -> 'documents') = 'array'
                                        THEN contratos_raw -> 'documents' END
                                )
                            END AS contratos
                        FROM source
                    )
                    SELECT id,
                        CASE
                            WHEN metadata IS NULL THEN NULL
                            WHEN jsonb_typeof(metadata) = 'array' THEN jsonb_array_length(metadata)
                            ELSE COALESCE(
                                CASE WHEN jsonb_typeof(metadata -> 'itens') = 'array'
                                    THEN jsonb_array_length(metadata -> 'itens') END,
                                CASE WHEN jsonb_typeof(metadata -> 'items') = 'array'
                                    THEN jsonb_array_length(metadata -> 'items') END,
                                CASE WHEN jsonb_typeof(metadata -> 'line_items') = 'array'
                                    THEN jsonb_array_length(metadata -> 'line_items') END
                            )
                        END AS item_count,
                        CASE
                            WHEN arquivos IS NULL AND atas IS NULL AND contratos IS NULL THEN NULL
                            ELSE COALESCE(jsonb_array_length(arquivos), 0)
                               + COALESCE(jsonb_array_length(atas), 0)
                               + COALESCE(jsonb_array_length(contratos), 0)
                        END AS file_count,
                        CASE
                            WHEN arquivos IS NULL AND atas IS NULL AND contratos IS NULL THEN NULL
                            ELSE COALESCE((SELECT SUM(CASE
                                WHEN jsonb_typeof(value) = 'number'
                                    AND pg_input_is_valid(value #>> '{}', 'int8')
                                    THEN (value #>> '{}')::bigint
                                ELSE COALESCE(
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'original_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'original_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho_original', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho_original', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size', ''), 'int8')
                                        THEN NULLIF(value ->> 'size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho', '')::bigint END
                                )
                            END) FROM jsonb_array_elements(arquivos)), 0)
                            + COALESCE((SELECT SUM(CASE
                                WHEN jsonb_typeof(value) = 'number'
                                    AND pg_input_is_valid(value #>> '{}', 'int8')
                                    THEN (value #>> '{}')::bigint
                                ELSE COALESCE(
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'original_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'original_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho_original', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho_original', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size', ''), 'int8')
                                        THEN NULLIF(value ->> 'size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho', '')::bigint END
                                )
                            END) FROM jsonb_array_elements(atas)), 0)
                            + COALESCE((SELECT SUM(CASE
                                WHEN jsonb_typeof(value) = 'number'
                                    AND pg_input_is_valid(value #>> '{}', 'int8')
                                    THEN (value #>> '{}')::bigint
                                ELSE COALESCE(
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size_bytes', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size_bytes', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'file_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'file_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'original_size', ''), 'int8')
                                        THEN NULLIF(value ->> 'original_size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho_original', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho_original', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'size', ''), 'int8')
                                        THEN NULLIF(value ->> 'size', '')::bigint END,
                                    CASE WHEN pg_input_is_valid(NULLIF(value ->> 'tamanho', ''), 'int8')
                                        THEN NULLIF(value ->> 'tamanho', '')::bigint END
                                )
                            END) FROM jsonb_array_elements(contratos)), 0)
                        END AS file_size_bytes
                    FROM normalized
                    """
                ),
                {"workspace_id": workspace_id},
            ).mappings()
            return {
                int(row["id"]): {
                    "item_count": row["item_count"],
                    "file_count": row["file_count"],
                    "file_size_bytes": row["file_size_bytes"],
                }
                for row in rows
            }
        except Exception as exc:
            logger.warning("Unable to project PostgreSQL directory counts: %s", exc)
            return {}

    @classmethod
    def _directory_counts(
        cls,
        db: Session,
        workspace_id: str,
        candidates: Sequence[WorkspaceCandidate],
    ) -> Dict[int, Dict[str, Optional[int]]]:
        evidence_rows = (
            db.query(PriceObservation.candidate_id, func.count(PriceObservation.id))
            .filter(PriceObservation.workspace_id == workspace_id)
            .group_by(PriceObservation.candidate_id)
            .all()
        )
        evidence_by_candidate = {
            candidate_id: int(count) for candidate_id, count in evidence_rows
        }
        sql_counts = cls._sqlite_cached_counts(db, workspace_id)
        if not sql_counts:
            sql_counts = cls._postgres_cached_counts(db, workspace_id)
        return {
            candidate.id: {
                **sql_counts.get(
                    candidate.id,
                    {
                        "item_count": getattr(candidate, "item_count", None),
                        "file_count": getattr(candidate, "file_count", None),
                        "file_size_bytes": getattr(candidate, "file_size_bytes", None),
                    },
                ),
                "evidence_count": evidence_by_candidate.get(candidate.id, 0),
            }
            for candidate in candidates
        }
