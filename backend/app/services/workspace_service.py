import json
import logging
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Dict, Any, Mapping, Optional, Sequence
from urllib.parse import urlsplit
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only

from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceConversationLease,
)
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.price_evidence_models import PriceObservation
from app.domain.models import ContratacaoPNCP, CriteriosBusca
from app.services.ingestion import IngestionService
from app.services.quick_discard import avaliar_descarte_rapido
from app.services.triage import TriageService
from app.llm.router import RouterLLM
from app.domain.ranking import CandidateRankingEngine, RankingCandidateInput
from app.services.embeddings import HelBERTAEmbeddingProvider
from app.domain.procurement_repository import PNCPProcurementRepository
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.archive_manifest import ArchiveManifestInspector, ArchiveMemberRejected
from app.services.focus_packet import FocusPacketService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.workspace_context import WorkspaceContextAssembler, WorkspaceTurnContext

logger = logging.getLogger(__name__)

class WorkspaceService:
    CONVERSATION_TITLE_MAX_LENGTH = 120
    DEFAULT_CONVERSATION_TITLE = "Conversa Principal"
    CANONICAL_SOURCE_TYPES = frozenset(("contratacao", "ata", "contrato"))

    def __init__(
        self,
        ingestion_service: Optional[IngestionService] = None,
        triage_service: Optional[TriageService] = None,
        decision_service: Optional[CandidateDecisionService] = None,
        context_assembler: Optional[WorkspaceContextAssembler] = None,
    ):
        self._ingestion_service = ingestion_service
        self._triage_service = triage_service
        self._decision_service = decision_service or CandidateDecisionService()
        self._price_evidence_service = PriceEvidenceService()
        self._archive_inspector = ArchiveManifestInspector()
        self._context_assembler = context_assembler or WorkspaceContextAssembler(
            focus_service=FocusPacketService(
                archive_manifest_loader=self._load_archive_manifests
            )
        )
        self._embedding_provider = None
        self._ranking_engine = None

    @property
    def decision_service(self) -> CandidateDecisionService:
        """Application-owned candidate decisions, cohorts and report samples."""
        return self._decision_service

    @property
    def context_assembler(self) -> WorkspaceContextAssembler:
        return self._context_assembler

    def choose_autonomous_candidate_id(
        self, db: Session, workspace_id: str
    ) -> Optional[int]:
        """Choose one queue candidate without hydrating document JSON.

        Autonomous focus follows the same priority contract as the transient
        focus queue: user priority, semantic triage, then natural PNCP rank.
        Explicitly excluded candidates (including the legacy flag) are not
        selected, while remaining candidates stay visible in the directory.
        """
        candidates = (
            db.query(WorkspaceCandidate)
            .options(
                load_only(
                    WorkspaceCandidate.id,
                    WorkspaceCandidate.workspace_id,
                    WorkspaceCandidate.es_rank,
                    WorkspaceCandidate.triagem_resultado,
                    WorkspaceCandidate.user_flag,
                )
            )
            .filter_by(workspace_id=workspace_id)
            .all()
        )
        states = {
            state.candidate_id: state
            for state in self._decision_service.list_states(db, workspace_id)
        }
        triage_order = {
            "MATCH": 0,
            "COMPLETO": 0,
            "PARTIAL": 1,
            "PARCIAL": 1,
            "UNKNOWN": 2,
            "PENDENTE": 2,
            "DISCARD": 3,
        }

        eligible = [
            candidate
            for candidate in candidates
            if self._effective_user_disposition(candidate, states.get(candidate.id))
            != "excluded"
        ]

        def priority_key(candidate: WorkspaceCandidate) -> tuple[int, int, int, int]:
            state = states.get(candidate.id)
            disposition = self._effective_user_disposition(candidate, state)
            disposition_rank = (
                0 if disposition == "prioritized" else 1
            )
            triage = (
                state.semantic_triage
                if state and state.semantic_triage != "unknown"
                else candidate.triagem_resultado or "PENDENTE"
            )
            natural_rank = (
                candidate.es_rank
                if candidate.es_rank is not None
                else 2**31 - 1
            )
            return (
                disposition_rank,
                triage_order.get(str(triage).upper(), 2),
                natural_rank,
                candidate.id,
            )

        return min(eligible, key=priority_key).id if eligible else None

    def _load_archive_manifests(
        self, _candidate_id: str, loaded: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Inspect cached archive files only when a Focus Packet is requested."""
        manifests = []
        for item in loaded.get("files", []) or ():
            if not isinstance(item, dict):
                continue
            source = (
                item.get("path")
                or item.get("local_path")
                or item.get("caminho_disco")
                or item.get("caminho_local")
            )
            if not source:
                continue
            suffix = Path(str(source)).suffix.lower()
            if suffix not in {".zip", ".7z", ".rar"}:
                continue
            try:
                manifest = self._archive_inspector.inspect(
                    source, name=item.get("name") or item.get("filename")
                )
            except (ArchiveMemberRejected, OSError, ValueError) as exc:
                logger.warning("Unable to inspect cached archive %s: %s", source, exc)
                continue
            manifests.append(manifest.to_dict())
        if not manifests:
            return {}
        if len(manifests) == 1:
            return manifests[0]
        return {"archives": manifests}

    @staticmethod
    def _archive_type_for_file(item: Mapping[str, Any]) -> Optional[str]:
        """Infer an archive type from a safe file name or MIME type."""
        names = (
            item.get("name"),
            item.get("filename"),
            item.get("nome"),
            item.get("nome_arquivo"),
            item.get("titulo"),
            item.get("nomeArquivo"),
            item.get("tipoDocumentoNome"),
            item.get("url"),
            item.get("uri"),
        )
        for raw_name in names:
            if not raw_name:
                continue
            suffix = Path(urlsplit(str(raw_name)).path).suffix.lower()
            archive_type = {".zip": "zip", ".7z": "7z", ".rar": "rar"}.get(suffix)
            if archive_type:
                return archive_type
        mime = str(item.get("type") or item.get("mime_type") or "").lower()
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
            if value and str(value).lower().startswith(("http://", "https://")):
                return str(value)
        return None

    @staticmethod
    def _canonical_source_type(value: Any) -> str:
        """Return only a PNCP-supported source type for ingestion routing."""
        source_type = str(value or "").strip().lower()
        if source_type in WorkspaceService.CANONICAL_SOURCE_TYPES:
            return source_type
        return "contratacao"

    @staticmethod
    def _deferred_archive_manifest(
        item: Mapping[str, Any], archive_type: str, reason: str
    ) -> Dict[str, Any]:
        name = (
            item.get("name")
            or item.get("filename")
            or item.get("nome")
            or item.get("nome_arquivo")
            or item.get("titulo")
            or item.get("nomeArquivo")
            or item.get("tipoDocumentoNome")
            or "archive"
        )
        manifest = {
            "source_name": str(name),
            "archive_type": archive_type,
            "status": "deferred",
            "members": [],
            "expanded_bytes": 0,
            "warnings": [reason],
            "truncated": False,
        }
        url = WorkspaceService._archive_source_url(item)
        if url:
            manifest["source_url"] = url
        return manifest

    def _materialize_remote_archive_manifests(
        self,
        db: Session,
        candidate: Optional[WorkspaceCandidate],
        files: list[Any],
    ) -> list[Dict[str, Any]]:
        """Download and inspect focused remote archives, or mark them deferred.

        URL-only file metadata has no local path for the lazy archive
        inspector. On explicit focus, use the normal bounded ingestion cache
        to materialize it. A failed/missing download remains visible as a
        deferred manifest instead of silently disappearing from the packet.
        """
        if candidate is None:
            return []
        ingestion = self.get_ingestion_service(db)
        manifests: list[Dict[str, Any]] = []
        for index, raw_item in enumerate(files):
            if not isinstance(raw_item, Mapping):
                continue
            archive_type = self._archive_type_for_file(raw_item)
            url = self._archive_source_url(raw_item)
            if not archive_type or not url:
                continue
            item = dict(raw_item)
            files[index] = item
            source_name = (
                item.get("name")
                or item.get("filename")
                or item.get("nome")
                or item.get("nome_arquivo")
                or item.get("titulo")
                or item.get("nomeArquivo")
                or item.get("tipoDocumentoNome")
                or Path(urlsplit(url).path).name
                or "archive"
            )
            document_id = (
                item.get("id")
                or item.get("sequencial_documento")
                or item.get("sequencialDocumento")
                or item.get("document_id")
                or item.get("idDocumento")
            )
            if document_id is None:
                item["cache_state"] = "deferred"
                item["archive_status"] = "deferred"
                manifests.append(
                    self._deferred_archive_manifest(
                        item,
                        archive_type,
                        "archive download deferred: document id is missing",
                    )
                )
                continue
            source_type = self._canonical_source_type(item.get("source_type"))
            item["source_type"] = source_type
            try:
                local_path = ingestion.download_e_armazenar_arquivo(
                    numero_controle_pncp=candidate.numero_controle_pncp,
                    id_documento=int(document_id),
                    nome_arquivo=str(source_name),
                    url_direta=url,
                    source_type=source_type,
                )
            except Exception as exc:
                logger.warning(
                    "Unable to materialize focused remote archive %s: %s", url, exc
                )
                local_path = None
            if not local_path:
                item["cache_state"] = "deferred"
                item["archive_status"] = "deferred"
                manifests.append(
                    self._deferred_archive_manifest(
                        item, archive_type, "archive download deferred"
                    )
                )
                continue
            try:
                manifest = self._archive_inspector.inspect(
                    local_path, name=str(source_name)
                )
                item["cache_state"] = "downloaded"
                item["archive_status"] = manifest.status
                manifest_payload = manifest.to_dict()
                url = self._archive_source_url(item)
                if url:
                    manifest_payload["source_url"] = url
                manifests.append(manifest_payload)
            except (ArchiveMemberRejected, OSError, ValueError) as exc:
                item["cache_state"] = "deferred"
                item["archive_status"] = "deferred"
                manifests.append(
                    self._deferred_archive_manifest(
                        item, archive_type, f"archive inspection deferred: {exc}"
                    )
                )
        return manifests

    @staticmethod
    def _combine_archive_manifests(
        *groups: Any,
    ) -> Dict[str, Any]:
        manifests: list[Dict[str, Any]] = []
        for group in groups:
            if not group:
                continue
            if isinstance(group, (list, tuple)):
                manifests.extend(
                    item for item in group if isinstance(item, Mapping)
                )
            elif isinstance(group, Mapping) and isinstance(group.get("archives"), list):
                manifests.extend(
                    item for item in group["archives"] if isinstance(item, Mapping)
                )
            elif isinstance(group, Mapping):
                manifests.append(dict(group))
        if not manifests:
            return {}
        if len(manifests) == 1:
            return manifests[0]
        return {"archives": manifests}

    def build_workspace_turn_context(
        self,
        db: Session,
        workspace_id: str,
        *,
        at_reference: Optional[str] = None,
        selected_candidate_id: Optional[int] = None,
        autonomous_candidate_id: Optional[int] = None,
    ) -> WorkspaceTurnContext:
        """Build the compact directory and optional lazy Focus Packet for Maestro.

        Candidate-card fields are projected from scalar ORM columns only.  The
        detail loader is passed to ``WorkspaceContextAssembler`` and therefore
        runs only when one of the three focus routes is explicitly requested.
        """
        workspace = self.get_workspace(db, workspace_id)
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
                    WorkspaceCandidate.triagem_resultado,
                    WorkspaceCandidate.user_flag,
                    WorkspaceCandidate.es_rank,
                    WorkspaceCandidate.metadata_fetched_at,
                    WorkspaceCandidate.arquivos_fetched_at,
                    WorkspaceCandidate.analise_profunda_status,
                    WorkspaceCandidate.analise_profunda_updated_at,
                )
            )
            .filter_by(workspace_id=workspace_id)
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

        def detail_loader(candidate_id: str) -> Dict[str, Any]:
            try:
                numeric_id = int(candidate_id)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"candidate reference is not a persisted candidate: {candidate_id}") from exc
            # File/archive manifests are focused detail. Fetch their metadata
            # only here, never while assembling the all-candidate directory.
            detail = self.get_candidate_detail(
                db, workspace_id, numeric_id, fetch_files=True
            )
            if detail is None:
                raise KeyError(f"candidate reference not found: {candidate_id}")
            candidate = (
                db.query(WorkspaceCandidate)
                .filter_by(id=numeric_id, workspace_id=workspace_id)
                .first()
            )
            metadata = detail.get("metadata")
            metadata = metadata if isinstance(metadata, dict) else {}
            items = metadata.get("itens", metadata.get("items", []))
            files = detail.get("arquivos", detail.get("files", []))
            if not isinstance(files, list):
                files = []
            if not files and candidate is not None:
                files = self._cached_records(
                    getattr(candidate, "arquivos_json", None),
                    ("files", "arquivos", "documents"),
                ) or []
            for source_name, source_type in (
                ("atas_json", "ata"),
                ("contratos_json", "contrato"),
            ):
                files.extend(
                    [
                        {**record, "source_type": source_type}
                        if isinstance(record, Mapping)
                        else record
                        for record in (
                            self._cached_records(
                                getattr(candidate, source_name, None),
                                ("files", "arquivos", "documents"),
                            )
                            or []
                        )
                    ]
                )
            files = [
                {
                    **record,
                    "source_type": self._canonical_source_type(
                        record.get("source_type", "contratacao")
                    ),
                }
                if isinstance(record, Mapping)
                else record
                for record in files
            ]
            extractions = self._cached_extractions(candidate, detail, metadata)
            loaded: Dict[str, Any] = {
                "candidate": detail.get("candidate", {}),
                "metadata": metadata,
                "items": items if isinstance(items, list) else [],
                "files": files,
                "extractions": extractions,
                "freshness": {
                    "metadata": candidate.metadata_fetched_at if candidate else None,
                    "files": candidate.arquivos_fetched_at if candidate else None,
                },
            }
            state = states.get(numeric_id)
            active_revision = (
                state.current_referential_revision
                if state is not None and state.current_referential_revision
                else self._price_evidence_service.latest_referential_revision(
                    db, workspace_id
                )
            )
            if active_revision is not None:
                loaded["active_referential_revision"] = active_revision
            if state is not None:
                loaded["decision_state"] = self._decision_service.state_payload(state)
            loaded["evidence"] = self._focus_evidence(db, workspace_id, numeric_id)
            loaded["memory"] = self._relevant_memory(workspace, candidate)
            if candidate is not None and candidate.analise_profunda_json:
                try:
                    analysis = json.loads(candidate.analise_profunda_json)
                except (TypeError, json.JSONDecodeError):
                    analysis = {}
                loaded["analyses"] = [analysis] if isinstance(analysis, dict) else analysis
                loaded["focused_findings"] = self._focused_child_findings(analysis)
            else:
                loaded["focused_findings"] = []
            local_archives = self._load_archive_manifests(str(numeric_id), loaded)
            remote_archives = self._materialize_remote_archive_manifests(
                db, candidate, files
            )
            loaded["archive_manifest"] = self._combine_archive_manifests(
                local_archives, remote_archives
            )
            return loaded

        return self._context_assembler.build_turn_context(
            directory_records,
            statistics,
            detail_loader=detail_loader,
            at_reference=at_reference,
            selected_candidate_id=(
                str(selected_candidate_id)
                if selected_candidate_id is not None
                else None
            ),
            autonomous_candidate_id=(
                str(autonomous_candidate_id)
                if autonomous_candidate_id is not None
                else None
            ),
        )

    @staticmethod
    def _effective_user_disposition(
        candidate: WorkspaceCandidate,
        state: Optional[CandidateDecisionState],
    ) -> str:
        """Keep legacy flags visible until an additive disposition is explicit."""
        legacy_disposition = {
            "applicable": "prioritized",
            "prioritized": "prioritized",
            "unapplicable": "excluded",
            "excluded": "excluded",
        }.get((candidate.user_flag or "").strip().lower(), "neutral")
        if state is None:
            return legacy_disposition
        explicitly_decided = any(
            getattr(state, field, None) is not None
            for field in (
                "disposition_reason",
                "disposition_actor",
                "disposition_at",
                "disposition_referential_revision",
            )
        )
        if state.user_disposition in (None, "neutral") and not explicitly_decided:
            return legacy_disposition
        return state.user_disposition or legacy_disposition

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
            "triagem_resultado": (
                state.semantic_triage if state and state.semantic_triage != "unknown"
                else candidate.triagem_resultado or "PENDENTE"
            ),
            "evidence_status": state.evidence_eligibility if state else "unknown",
            "user_disposition": WorkspaceService._effective_user_disposition(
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
            record = WorkspaceService._directory_record(
                candidate, state, (counts or {}).get(candidate.id)
            )
            records.append(record)
            triage = record["triagem_resultado"]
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
    def _json_payload(value: Any) -> Any:
        if isinstance(value, (dict, list, tuple)):
            return value
        if value is None or value == "":
            return None
        try:
            return json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None

    @classmethod
    def _cached_extractions(
        cls,
        candidate: Optional[WorkspaceCandidate],
        detail: Mapping[str, Any],
        metadata: Mapping[str, Any],
    ) -> list[Any]:
        """Load cached structured extraction only for a focused candidate."""
        value = detail.get(
            "extractions",
            detail.get("cached_extractions", detail.get("extracoes")),
        )
        if value is None and candidate is not None:
            # ``extracoes_json`` is present in older/deployed schemas even
            # though some installations predate that optional column.
            value = getattr(candidate, "extracoes_json", None)
        if value is None:
            value = metadata.get(
                "extractions",
                metadata.get("cached_extractions", metadata.get("extracoes")),
            )
        payload = cls._json_payload(value)
        if payload is None:
            return []
        return payload if isinstance(payload, list) else [payload]

    @classmethod
    def _focused_child_findings(cls, analysis: Any) -> list[dict[str, Any]]:
        """Project persisted child results into bounded summary/citation records."""
        analysis_entries = (
            [analysis]
            if isinstance(analysis, Mapping)
            else analysis
            if isinstance(analysis, list)
            else []
        )
        result: list[dict[str, Any]] = []
        for analysis_entry in analysis_entries:
            if not isinstance(analysis_entry, Mapping):
                continue
            raw_findings = analysis_entry.get(
                "focused_findings",
                analysis_entry.get("child_findings", analysis_entry.get("findings", [])),
            )
            if isinstance(raw_findings, Mapping):
                raw_findings = [raw_findings]
            if not isinstance(raw_findings, list):
                continue
            for raw_finding in raw_findings[:32]:
                if not isinstance(raw_finding, Mapping):
                    continue
                summary = next(
                    (
                        raw_finding.get(key)
                        for key in ("summary", "finding", "title")
                        if isinstance(raw_finding.get(key), str)
                        and raw_finding[key].strip()
                    ),
                    None,
                )
                if summary is None:
                    continue
                finding: dict[str, Any] = {"summary": summary.strip()[:1_000]}
                for key in ("status", "severity", "dimension"):
                    value = raw_finding.get(key)
                    if isinstance(value, str) and value.strip():
                        finding[key] = value.strip()[:100]
                score = raw_finding.get("score")
                if isinstance(score, (int, float)) and not isinstance(score, bool):
                    if 0 <= score <= 100:
                        finding["score"] = score
                citations = cls._focused_finding_citations(
                    raw_finding.get("citations", raw_finding.get("references", []))
                )
                if citations:
                    finding["citations"] = citations
                result.append(finding)
                if len(result) >= 32:
                    return result
        return result

    @staticmethod
    def _focused_finding_citations(value: Any) -> list[dict[str, Any]]:
        if isinstance(value, Mapping):
            value = [value]
        if not isinstance(value, list):
            return []
        citations: list[dict[str, Any]] = []
        for raw_citation in value[:8]:
            if not isinstance(raw_citation, Mapping):
                continue
            citation: dict[str, Any] = {}
            for key in ("file", "path", "source", "section", "clause"):
                field = raw_citation.get(key)
                if isinstance(field, str) and field.strip():
                    citation[key] = field.strip()[:300]
            for key in ("page", "pages"):
                field = raw_citation.get(key)
                if isinstance(field, int) and not isinstance(field, bool) and 0 <= field <= 100_000:
                    citation[key] = field
            if citation:
                citations.append(citation)
        return citations

    @classmethod
    def _cached_records(cls, value: Any, keys: Sequence[str]) -> Optional[list[Any]]:
        payload = cls._json_payload(value)
        if isinstance(payload, list):
            return payload
        if isinstance(payload, Mapping):
            for key in keys:
                nested = payload.get(key)
                if isinstance(nested, list):
                    return nested
        return None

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

    def _focus_evidence(
        self, db: Session, workspace_id: str, candidate_id: int
    ) -> list[dict[str, Any]]:
        observations = self._price_evidence_service.list_observations(
            db, workspace_id, candidate_id=candidate_id
        )
        evidence = []
        for observation in observations:
            payload = self._price_evidence_service.observation_payload(observation)
            # Assessments are revisioned and workspace-wide. Query only the
            # focused observation so a large workspace cannot inflate a
            # single candidate's Focus Packet assembly.
            payload["assessments"] = [
                self._price_evidence_service.assessment_payload(assessment)
                for assessment in self._price_evidence_service.list_assessments(
                    db, workspace_id, observation_id=observation.id
                )
            ]
            evidence.append(payload)
        return evidence

    @staticmethod
    def _relevant_memory(
        workspace: Workspace, candidate: Optional[WorkspaceCandidate]
    ) -> list[dict[str, Any]]:
        """Read only bounded, allowlisted experiential-memory fields.

        ``maestro_instructions`` and ``duvidas_pendentes`` are case/workflow
        state, not experiential memory, so they must not be replayed here.
        """
        raw = getattr(workspace, "experiential_memory_json", None)
        payload = WorkspaceService._json_payload(raw)
        if payload is None:
            return []
        if isinstance(payload, Mapping):
            # Memory is stored as a versioned envelope so future schemas can
            # evolve without confusing it with a single memory entry.
            entries = payload.get("entries", payload.get("memories", []))
        else:
            entries = payload
        if not isinstance(entries, list):
            return []
        candidate_id = str(candidate.id) if candidate is not None else None
        result: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            entry_candidate = entry.get("candidate_id")
            if entry_candidate is not None and str(entry_candidate) != candidate_id:
                continue
            # Keep the public memory contract deliberately narrow.  The
            # legacy ``instruction`` alias is normalized to ``insight``;
            # arbitrary persisted keys (including private reasoning and
            # provider payloads) never cross into model context.
            insight = entry.get("insight", entry.get("instruction"))
            if not isinstance(insight, str) or not insight.strip():
                continue
            projected: dict[str, Any] = {"insight": insight.strip()[:2000]}
            category = entry.get("category")
            if isinstance(category, str) and category.strip():
                projected["category"] = category.strip()[:100]
            created_at = entry.get("created_at", entry.get("timestamp"))
            if created_at is not None and isinstance(
                created_at, (str, int, float, bool)
            ):
                projected["created_at"] = str(created_at)
            elif created_at is not None:
                isoformat = getattr(created_at, "isoformat", None)
                if callable(isoformat):
                    projected["created_at"] = isoformat()
            if entry_candidate is not None and isinstance(
                entry_candidate, (str, int)
            ):
                projected["candidate_id"] = entry_candidate
            if projected:
                result.append(projected)
            if len(result) >= 32:
                break
        return result

    @property
    def embedding_provider(self) -> HelBERTAEmbeddingProvider:
        if self._embedding_provider is None:
            self._embedding_provider = HelBERTAEmbeddingProvider()
        return self._embedding_provider

    @property
    def ranking_engine(self) -> CandidateRankingEngine:
        if self._ranking_engine is None:
            self._ranking_engine = CandidateRankingEngine(embedding_provider=self.embedding_provider)
        return self._ranking_engine

    @property
    def procurement_repo(self) -> PNCPProcurementRepository:
        if not hasattr(self, "_procurement_repo") or self._procurement_repo is None:
            self._procurement_repo = PNCPProcurementRepository(
                ingestion_service=self._ingestion_service,
                embedding_provider=self.embedding_provider
            )
        return self._procurement_repo

    def get_ingestion_service(self, db: Optional[Session] = None) -> IngestionService:
        if self._ingestion_service is not None:
            return self._ingestion_service
        return IngestionService(db_session=db)

    @property
    def triage_service(self) -> TriageService:
        if self._triage_service is None:
            llm = RouterLLM()
            self._triage_service = TriageService(llm=llm)
        return self._triage_service

    def create_workspace(
        self,
        db: Session,
        descricao_necessidade: str,
        criterios: Dict[str, Any],
        max_pncp_results: int = 200,
        tipo_busca: str = "editais",
        estimated_value_min: Optional[float] = None,
        estimated_value_max: Optional[float] = None
    ) -> Workspace:
        """
        Creates a new Workspace, calls LLM to generate structured criteria,
        fetches candidates from PNCP across primary query and synonyms, deduplicates them,
        computes embeddings, calculates initial blended ranks, and persists candidates.
        """
        # Call LLM to generate criteria if not provided or incomplete
        if not criterios or list(criterios.keys()) == ["objeto"] or "criterio_completo" not in criterios:
            try:
                criterios_obj = self.triage_service.gerar_criterios_de_busca(descricao_necessidade)
                if criterios_obj:
                    criterios = criterios_obj.model_dump()
            except Exception as e:
                logger.warning(f"Could not generate criteria via LLM, using fallback: {e}")

        criterios_str = json.dumps(criterios, ensure_ascii=False) if isinstance(criterios, dict) else str(criterios)
        
        workspace = Workspace(
            descricao_necessidade=descricao_necessidade,
            criterios_json=criterios_str,
            estimated_value_min=estimated_value_min,
            estimated_value_max=estimated_value_max,
            status="fetching",
            tipo_busca=tipo_busca,
            auto_triage_enabled=False
        )
        db.add(workspace)
        db.commit()
        db.refresh(workspace)

        # Extract search terms: primary object + up to 3 synonyms
        termo_busca = criterios.get("objeto") if isinstance(criterios, dict) and criterios.get("objeto") else descricao_necessidade
        sinonimos = criterios.get("sinonimos_tecnicos", []) if isinstance(criterios, dict) else []
        search_terms = [termo_busca] + [s for s in sinonimos if s and s != termo_busca][:3]

        ingestion_svc = self.get_ingestion_service(db)
        candidatos_brutos_map: Dict[str, Dict[str, Any]] = {}
        limit_per_term = min(100, max_pncp_results)

        def parse_ata_to_dict(ata):
            return {
                "numero_controle_pncp": ata.numero_controle_pncp_ata,
                "title": f"Ata {ata.numero_ata or ''}",
                "description": ata.objeto,
                "valor_estimado": ata.valor_estimado,
                "valor_homologado": ata.valor_homologado,
                "sigiloso": False,
                "orgao_nome": ata.orgao_nome,
                "uf": ata.uf,
                "data_publicacao": ata.data_publicacao_pncp if hasattr(ata, 'data_publicacao_pncp') else None,
                "tipo_documento": "ata",
                "permite_adesao": ata.permite_adesao,
                "data_encerramento_proposta": None,
                "tem_resultado": True,
                "situacao": ata.situacao
            }

        def parse_edital_to_dict(ed):
            return {
                "numero_controle_pncp": ed.numero_controle_pncp,
                "title": ed.title,
                "description": ed.description,
                "valor_estimado": ed.valorTotalEstimado,
                "valor_homologado": ed.valorTotalHomologado,
                "sigiloso": getattr(ed, "sigiloso", False),
                "orgao_nome": ed.orgao_nome,
                "uf": ed.uf,
                "data_publicacao": ed.data_publicacao_pncp,
                "tipo_documento": "edital",
                "permite_adesao": None,
                "data_encerramento_proposta": getattr(ed, "data_encerramento_proposta", None),
                "tem_resultado": getattr(ed, "existe_resultado", False),
                "situacao": getattr(ed, "situacao", None)
            }

        # Multi-term fetch & deduplication across search terms
        for term in search_terms:
            if len(candidatos_brutos_map) >= max_pncp_results:
                break
            try:
                if tipo_busca in ("editais", "ambos"):
                    eds = ingestion_svc.buscar_lista_contratacoes(termo_busca=term, max_resultados=limit_per_term)
                    for ed in eds:
                        if ed.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ed.numero_controle_pncp] = parse_edital_to_dict(ed)

                if tipo_busca in ("atas", "ambos"):
                    atas = ingestion_svc.buscar_atas_rp(palavra_chave=term, tamanho_pagina=limit_per_term)
                    for ata in atas:
                        if ata.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ata.numero_controle_pncp] = parse_ata_to_dict(ata)
            except Exception as e:
                logger.error(f"Error searching for term '{term}': {e}")

        # Fallback if 0 candidates found: extract key words
        if not candidatos_brutos_map:
            import re
            STOP_WORDS = {"compra", "contratacao", "empresa", "especializada", "prestacao", "servicos", "para", "festa", "cidade", "estado", "orgao", "municipio", "aquisicao", "projeto", "fornecimento"}
            words = [w.lower() for w in re.findall(r'\b[a-zA-ZáéíóúãõâêîôûçÁÉÍÓÚÃÕÂÊÎÔÛÇ]{4,}\b', termo_busca) if w.lower() not in STOP_WORDS]
            for kw in words:
                try:
                    eds = ingestion_svc.buscar_lista_contratacoes(termo_busca=kw, max_resultados=limit_per_term)
                    for ed in eds:
                        if ed.numero_controle_pncp not in candidatos_brutos_map:
                            candidatos_brutos_map[ed.numero_controle_pncp] = parse_edital_to_dict(ed)
                            if len(candidatos_brutos_map) >= max_pncp_results:
                                break
                except Exception as e:
                    logger.error(f"Error in keyword fallback '{kw}': {e}")

        candidatos_list = list(candidatos_brutos_map.values())[:max_pncp_results]

        # Create WorkspaceCandidate DB objects preserving natural PNCP search order:
        # 1. Primary search term results (in PNCP search relevance order)
        # 2. Technical synonym results (in PNCP search relevance order)
        total_candidates = len(candidatos_list)
        for idx, cand_dict in enumerate(candidatos_list):
            seq_rank = idx + 1
            db_cand = WorkspaceCandidate(
                workspace_id=workspace.id,
                numero_controle_pncp=cand_dict["numero_controle_pncp"],
                title=cand_dict["title"],
                description=cand_dict["description"],
                valor_estimado=cand_dict["valor_estimado"],
                valor_homologado=cand_dict.get("valor_homologado"),
                sigiloso=cand_dict.get("sigiloso", False),
                orgao_nome=cand_dict["orgao_nome"],
                uf=cand_dict["uf"],
                data_publicacao=cand_dict["data_publicacao"],
                tipo_documento=cand_dict["tipo_documento"],
                permite_adesao=cand_dict["permite_adesao"],
                data_encerramento_proposta=cand_dict.get("data_encerramento_proposta"),
                tem_resultado=cand_dict.get("tem_resultado", False),
                situacao=cand_dict.get("situacao"),
                es_rank=seq_rank,
                semantic_similarity=None,
                blended_rank=float(seq_rank),
                embedding_json=None
            )
            db.add(db_cand)

        # Quick Discard — apply deterministic heuristics before commit
        all_candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace.id).all()
        discarded_count = 0
        for cand in all_candidates:
            evaluation = avaliar_descarte_rapido(
                situacao=cand.situacao,
                data_publicacao=cand.data_publicacao,
                data_encerramento_proposta=cand.data_encerramento_proposta,
                title=cand.title,
                description=cand.description,
                sigiloso=cand.sigiloso or False,
                arquivos_json=cand.arquivos_json,
                query_text=descricao_necessidade,
            )
            if evaluation.discard:
                self._decision_service.record_quick_discard(
                    db,
                    workspace.id,
                    cand.id,
                    discarded=True,
                    reason=evaluation.justification,
                )
                discarded_count += 1
            else:
                self._decision_service.record_quick_discard(
                    db,
                    workspace.id,
                    cand.id,
                    discarded=False,
                )

        if discarded_count > 0:
            logger.info(f"Quick Discard: {discarded_count}/{total_candidates} candidatos descartados deterministicamente")

        workspace.total_candidates = total_candidates
        workspace.status = "ready"
        db.commit()
        db.refresh(workspace)

        return workspace

    def prefetch_candidate_values_sequential(
        self,
        workspace_id: str,
        fast_n: int = 5,
        slow_n: int = 30,
        db_session=None,
        top_n=None
    ):
        """
        DEPRECATED: This method is replaced by MetadataScheduler.
        Kept as no-op for backward compatibility during transition.
        The scheduler handles all background metadata enrichment now.
        """
        logger.info(
            f"prefetch_candidate_values_sequential called for ws={workspace_id}, "
            f"but this is now handled by MetadataScheduler. No-op."
        )
        return



    def get_workspace(self, db: Session, workspace_id: str) -> Optional[Workspace]:
        """
        Retrieves a workspace by ID.
        """
        return db.query(Workspace).filter_by(id=workspace_id).first()

    @classmethod
    def validate_conversation_title(cls, title: str) -> str:
        """Normalize a user-visible conversation title at the domain seam."""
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
        from app.services.maestro_agent import default_sdk_storage_path

        return default_sdk_storage_path(workspace_id)

    def _conversation_storage_path(self, workspace_id: str, conversation_id: str) -> str:
        """Return a dedicated child target for conversations created after migration."""
        return str(Path(self._default_conversation_storage_path(workspace_id)) / conversation_id)

    def ensure_default_conversation(
        self, db: Session, workspace_id: str
    ) -> Optional[WorkspaceConversation]:
        """Materialize the legacy workspace chat as its default conversation."""
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        conversation = (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id)
            .order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc())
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

        # Rows written by versions before #92 have no conversation foreign key.
        # They belong to this materialized default and must not disappear.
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
            .order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc())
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
                    # GET /chat is also allowed to materialize a legacy
                    # workspace history; do not lose that resource on request
                    # close when no later write happens.
                    db.commit()
            else:
                conversation = (
                    db.query(WorkspaceConversation)
                    .filter_by(workspace_id=workspace_id)
                    .order_by(
                        WorkspaceConversation.created_at.asc(),
                        WorkspaceConversation.id.asc(),
                    )
                    .first()
                )
        else:
            conversation = (
                db.query(WorkspaceConversation)
                .filter_by(workspace_id=workspace_id, id=conversation_id)
                .first()
            )
        return conversation

    def create_conversation(
        self, db: Session, workspace_id: str, title: Optional[str] = None
    ) -> Optional[WorkspaceConversation]:
        workspace = self.get_workspace(db, workspace_id)
        if workspace is None:
            return None
        # Ensure the legacy/default row exists before adding a second resource.
        self.ensure_default_conversation(db, workspace_id)
        normalized_title = self.validate_conversation_title(
            "Nova Conversa" if title is None else title
        )
        conversation = WorkspaceConversation(
            workspace_id=workspace_id,
            title=normalized_title,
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
        leases = db.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace_id
        ).all()
        for lease in leases:
            # Null rows only exist on pre-migration schemas and refer to the
            # legacy default conversation. SDK identities are accepted during
            # rolling upgrades; the current schema stores the durable ID.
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
        """Remove only a target under this workspace's AGY storage root."""
        target = Path(
            storage_path
            or self._conversation_storage_path(workspace_id, conversation_id)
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
        deleted_conversation_id = conversation.id
        deleted_storage_path = conversation.sdk_storage_path

        conversations = (
            db.query(WorkspaceConversation)
            .filter_by(workspace_id=workspace_id)
            .order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc())
            .all()
        )
        was_only_conversation = len(conversations) == 1
        was_default_conversation = conversations[0].id == conversation.id
        replacement = next((item for item in conversations if item.id != conversation.id), None)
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
        if workspace and was_default_conversation:
            workspace.sdk_conversation_id = replacement.sdk_conversation_id
            workspace.sdk_storage_path = replacement.sdk_storage_path
        db.delete(conversation)
        db.commit()
        self._remove_conversation_storage(
            workspace_id,
            deleted_conversation_id,
            deleted_storage_path,
            allow_workspace_root=was_only_conversation,
        )
        db.refresh(replacement)
        return {
            "deleted_conversation_id": deleted_conversation_id,
            "replacement_conversation": replacement,
        }

    def acquire_conversation_lease(
        self,
        db: Session,
        workspace_id: str,
        lease_token: str,
        conversation_id: Optional[str] = None,
        ttl_seconds: int = 300,
    ) -> bool:
        """Atomically reserve one conversation for one active turn."""
        if conversation_id is None:
            conversation = self.ensure_default_conversation(db, workspace_id)
            if conversation is None:
                db.rollback()
                return False
            conversation_id = conversation.id
        else:
            conversation = self.get_conversation(
                db,
                workspace_id,
                conversation_id,
                create_default=False,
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
            lease.conversation_id = conversation_id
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
        """Release only the lease owned by this turn."""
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
        """Extend an owned lease without allowing another turn to claim it."""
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

    def get_workspace_stats(self, db: Session, workspace_id: str) -> Dict[str, Any]:
        """
        Computes aggregate statistics and summary metrics for a workspace.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return {}

        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        total_candidates = len(candidates)

        triagem_counts = {"MATCH": 0, "COMPLETO": 0, "PARCIAL": 0, "DISCARD": 0, "PENDENTE": 0}
        user_flag_counts = {"applicable": 0, "unapplicable": 0, "sem_flag": 0}
        
        valor_total_matches = 0.0
        match_candidates_summary = []

        for cand in candidates:
            res = cand.triagem_resultado
            if res in triagem_counts:
                triagem_counts[res] += 1
            else:
                triagem_counts["PENDENTE"] += 1

            flag = cand.user_flag
            if flag in user_flag_counts:
                user_flag_counts[flag] += 1
            else:
                user_flag_counts["sem_flag"] += 1

            if res in ("MATCH", "COMPLETO", "PARCIAL"):
                if cand.valor_estimado:
                    valor_total_matches += cand.valor_estimado
                match_candidates_summary.append({
                    "id": cand.id,
                    "numero_pncp": cand.numero_controle_pncp,
                    "title": cand.title,
                    "valor_estimado": cand.valor_estimado,
                    "triagem_resultado": cand.triagem_resultado,
                    "user_flag": cand.user_flag,
                    "orgao_nome": cand.orgao_nome
                })

        total_matches = triagem_counts["MATCH"] + triagem_counts["COMPLETO"] + triagem_counts["PARCIAL"]
        total_avaliados = total_candidates - triagem_counts["PENDENTE"]

        return {
            "workspace_id": workspace_id,
            "total_candidates": total_candidates,
            "total_avaliados": total_avaliados,
            "total_pendentes": triagem_counts["PENDENTE"],
            "total_matches": total_matches,
            "triagem_counts": triagem_counts,
            "user_flag_counts": user_flag_counts,
            "valor_total_matches": valor_total_matches,
            "match_candidates": match_candidates_summary
        }


    def get_candidates(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 50,
        offset: int = 0,
        triagem_resultado: Optional[str] = None,
        slm_tier: Optional[str] = None,
        user_flag: Optional[str] = None,
        exclude_discarded: bool = False
    ) -> List[WorkspaceCandidate]:
        """
        Retrieves workspace candidates in the decision-aware queue when the
        additive projection has state, retaining the legacy blended-rank
        query for workspaces that have not opted into a decision projection.
        """
        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        effective_filter = triagem_resultado or slm_tier

        decision_states = self._decision_service.list_states(db, workspace_id)
        if decision_states:
            state_by_candidate = {
                state.candidate_id: state for state in decision_states
            }
            ordered_candidates = self._decision_service.schedule_candidates(
                db, workspace_id
            )
            # The workspace candidates endpoint is the complete directory, not
            # the transient automatic focus queue. User-excluded candidates
            # therefore remain visible (and reversible) even though the
            # scheduler intentionally omits them from automatic work.
            scheduled_ids = {candidate.id for candidate in ordered_candidates}
            excluded_candidates = [
                candidate
                for candidate in query.all()
                if candidate.id not in scheduled_ids
            ]
            excluded_candidates.sort(
                key=lambda candidate: (
                    candidate.es_rank if candidate.es_rank is not None else 2**31 - 1,
                    candidate.id,
                )
            )
            ordered_candidates.extend(excluded_candidates)
            if effective_filter:
                requested_triage = effective_filter.upper()
                ordered_candidates = [
                    candidate
                    for candidate in ordered_candidates
                    if (
                        (
                            state_by_candidate.get(candidate.id).semantic_triage
                            if state_by_candidate.get(candidate.id)
                            and state_by_candidate.get(candidate.id).semantic_triage != "unknown"
                            else candidate.triagem_resultado
                        )
                        or ""
                    ).upper()
                    == requested_triage
                ]
            elif exclude_discarded:
                # This is the legacy quick-discard filter; semantic triage is
                # recall-first and must not become an irreversible queue gate.
                ordered_candidates = [
                    candidate
                    for candidate in ordered_candidates
                    if candidate.triagem_resultado != "DISCARD"
                ]
            if user_flag:
                ordered_candidates = [
                    candidate
                    for candidate in ordered_candidates
                    if candidate.user_flag == user_flag
                ]
            return ordered_candidates[offset : offset + limit]

        if effective_filter:
            query = query.filter_by(triagem_resultado=effective_filter)
        elif exclude_discarded:
            query = query.filter(
                (WorkspaceCandidate.triagem_resultado != "DISCARD") |
                (WorkspaceCandidate.triagem_resultado.is_(None))
            )
        if user_flag:
            query = query.filter_by(user_flag=user_flag)
            
        return query.order_by(WorkspaceCandidate.blended_rank.asc()).offset(offset).limit(limit).all()

    def update_criteria(
        self,
        db: Session,
        workspace_id: str,
        new_criterios: Dict[str, Any]
    ) -> Optional[Workspace]:
        """
        Updates criteria for an existing workspace and re-computes similarity scores.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        ws.criterios_json = json.dumps(new_criterios, ensure_ascii=False)
        ws.updated_at = datetime.utcnow()

        # Re-compute query vector and blended ranks via CandidateRankingEngine & HelBERTAEmbeddingProvider
        self.rerank_workspace(db, workspace_id)
        db.refresh(ws)
        return ws

    def flag_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        user_flag: Optional[str]
    ) -> Optional[WorkspaceCandidate]:
        """
        Sets user_flag ("applicable" | "unapplicable" | None) and triggers queue re-sort.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return None

        cand.user_flag = user_flag
        cand.user_flag_at = datetime.utcnow() if user_flag else None

        db.commit()

        self.rerank_workspace(db, workspace_id)
        db.refresh(cand)
        return cand

    def rerank_workspace(self, db: Session, workspace_id: str) -> List[WorkspaceCandidate]:
        """
        Returns workspace candidates ordered by natural PNCP search relevance order.
        Primary query term candidates first, followed by technical synonym candidates.
        """
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).order_by(WorkspaceCandidate.blended_rank.asc(), WorkspaceCandidate.id.asc()).all()
        if not candidates:
            return []

        for idx, cand in enumerate(candidates):
            seq_rank = idx + 1
            if cand.es_rank is None:
                cand.es_rank = seq_rank
            if cand.blended_rank is None or cand.blended_rank != float(seq_rank):
                cand.blended_rank = float(seq_rank)

        db.commit()
        return db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).order_by(WorkspaceCandidate.blended_rank.asc()).all()

    def get_candidate_detail(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        fetch_files: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Lazy fetches PNCP metadata and files for a candidate if not already cached.
        """
        cand = db.query(WorkspaceCandidate).filter_by(id=candidate_id, workspace_id=workspace_id).first()
        if not cand:
            return None

        # Fetch metadata if missing
        if not cand.metadata_json:
            try:
                meta_obj = self.get_ingestion_service(db).buscar_metadados_com_cache(cand.numero_controle_pncp)
                if meta_obj:
                    metadata_payload = meta_obj.model_dump()
                    cand.metadata_json = json.dumps(metadata_payload, ensure_ascii=False)
                    cand.metadata_fetched_at = datetime.utcnow()
                    
                    # Update valor_estimado, valor_homologado and sigiloso if missing on candidate
                    val = meta_obj.valorTotalEstimado
                    val_hom = getattr(meta_obj, "valorTotalHomologado", None)
                    if val_hom is None:
                        val_hom = metadata_payload.get("valorTotalHomologado")
                    is_sig = getattr(meta_obj, "sigiloso", False)

                    if not val and meta_obj.itens:
                        val = sum((it.get('valorUnitarioEstimado') or 0.0) * (it.get('quantidade') or 1.0) for it in meta_obj.itens if it.get('valorUnitarioEstimado'))
                    if val and (cand.valor_estimado is None or cand.valor_estimado == 0.0):
                        cand.valor_estimado = val
                    if val_hom is not None and cand.valor_homologado is None:
                        cand.valor_homologado = val_hom
                    if is_sig and not cand.sigiloso:
                        cand.sigiloso = True
            except Exception as e:
                logger.error(f"Error fetching metadata for {cand.numero_controle_pncp}: {e}")

        # Keep the homologated-value projection in sync when metadata was already cached.
        if cand.metadata_json and cand.valor_homologado is None:
            cached_metadata = json.loads(cand.metadata_json)
            if isinstance(cached_metadata, dict):
                cached_val_hom = cached_metadata.get("valorTotalHomologado")
                if cached_val_hom is not None:
                    cand.valor_homologado = cached_val_hom


        # Fetch files only if explicitly requested (e.g. opening file drawer)
        if fetch_files and not cand.arquivos_json:
            try:
                arquivos = self.get_ingestion_service(db).buscar_arquivos_com_cache(
                    cand.numero_controle_pncp
                )
                if arquivos is not None:
                    cand.arquivos_json = json.dumps(arquivos, ensure_ascii=False)
                    cand.arquivos_fetched_at = datetime.utcnow()
            except Exception as e:
                logger.error(f"Error fetching files for {cand.numero_controle_pncp}: {e}")


        db.commit()

        metadata_dict = json.loads(cand.metadata_json) if cand.metadata_json else None
        arquivos_list = json.loads(cand.arquivos_json) if cand.arquivos_json else []

        return {
            "candidate": {
                "id": cand.id,
                "numero_controle_pncp": cand.numero_controle_pncp,
                "title": cand.title,
                "description": cand.description,
                "valor_estimado": cand.valor_estimado,
                "valor_homologado": cand.valor_homologado,
                "sigiloso": cand.sigiloso,
                "orgao_nome": cand.orgao_nome,
                "uf": cand.uf,
                "data_publicacao": cand.data_publicacao,
                "triagem_resultado": cand.triagem_resultado,
                "triagem_justificativa": cand.triagem_justificativa,
                "slm_tier": cand.triagem_resultado,
                "slm_reasoning": cand.triagem_justificativa,
                "user_flag": cand.user_flag,
                "blended_rank": cand.blended_rank
            },
            "metadata": metadata_dict,
            "arquivos": arquivos_list
        }

    def download_all_files_zip(self, db: Session, workspace_id: str, max_candidates: int = 50) -> Optional[tuple[bytes, str]]:
        """
        Sequentially downloads all attached files for candidates in the workspace
        with a polite rate-limiting delay between downloads (400ms), packages them into a ZIP archive,
        and returns (zip_bytes, filename).
        """
        import io
        import os
        import re
        import time
        import zipfile

        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        candidates = self.get_candidates(db, workspace_id, limit=max_candidates)
        if not candidates:
            return None

        ingestion_svc = self.get_ingestion_service(db)
        zip_buffer = io.BytesIO()

        downloaded_count = 0
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for cand_idx, cand in enumerate(candidates):
                detail = self.get_candidate_detail(db, workspace_id, cand.id, fetch_files=True)
                arquivos = detail.get("arquivos", []) if detail else []
                if not arquivos:
                    continue

                safe_pncp = re.sub(r'[^a-zA-Z0-9_-]', '_', cand.numero_controle_pncp)
                cand_folder = f"cand_{cand_idx + 1}_{safe_pncp}"

                for arq in arquivos:
                    doc_id = arq.get("id") or arq.get("id_documento")
                    if not doc_id:
                        continue
                    nome_raw = arq.get("titulo") or arq.get("tipo_documento_nome") or f"doc_{doc_id}.pdf"
                    safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', str(nome_raw))
                    url_direta = arq.get("url")

                    start_dl = time.time()
                    file_path = ingestion_svc.download_e_armazenar_arquivo(
                        numero_controle_pncp=cand.numero_controle_pncp,
                        id_documento=doc_id,
                        nome_arquivo=safe_filename,
                        url_direta=url_direta
                    )
                    dl_elapsed = time.time() - start_dl

                    if file_path and os.path.exists(file_path):
                        zip_path = f"{cand_folder}/{doc_id}_{safe_filename}"
                        zf.write(file_path, arcname=zip_path)
                        downloaded_count += 1

                    # Apply polite download delay (400ms) if network request was executed
                    if dl_elapsed > 0.05:
                        time.sleep(0.4)

        if downloaded_count == 0:
            return None

        zip_buffer.seek(0)
        filename = f"workspace_{workspace_id[:8]}_arquivos.zip"
        return zip_buffer.getvalue(), filename

    def download_candidate_files_zip(self, db: Session, workspace_id: str, candidate_id: int) -> Optional[tuple[bytes, str]]:
        """
        Sequentially downloads all attached files for a single candidate/contratação
        with a polite rate-limiting delay between downloads (400ms), packages them into a ZIP archive,
        and returns (zip_bytes, filename).
        """
        import io
        import os
        import re
        import time
        import zipfile

        detail = self.get_candidate_detail(db, workspace_id, candidate_id, fetch_files=True)
        if not detail or not detail.get("candidate"):
            return None

        cand = detail["candidate"]
        arquivos = detail.get("arquivos", [])
        if not arquivos:
            return None

        ingestion_svc = self.get_ingestion_service(db)
        zip_buffer = io.BytesIO()

        safe_pncp = re.sub(r'[^a-zA-Z0-9_-]', '_', cand["numero_controle_pncp"])
        downloaded_count = 0

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for arq in arquivos:
                doc_id = arq.get("id") or arq.get("id_documento")
                if not doc_id:
                    continue
                nome_raw = arq.get("titulo") or arq.get("tipo_documento_nome") or f"doc_{doc_id}.pdf"
                safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', str(nome_raw))
                url_direta = arq.get("url")

                start_dl = time.time()
                file_path = ingestion_svc.download_e_armazenar_arquivo(
                    numero_controle_pncp=cand["numero_controle_pncp"],
                    id_documento=doc_id,
                    nome_arquivo=safe_filename,
                    url_direta=url_direta
                )
                dl_elapsed = time.time() - start_dl

                if file_path and os.path.exists(file_path):
                    zip_path = f"{doc_id}_{safe_filename}"
                    zf.write(file_path, arcname=zip_path)
                    downloaded_count += 1

                # Apply polite download delay (400ms) if network request was executed
                if dl_elapsed > 0.05:
                    time.sleep(0.4)

        if downloaded_count == 0:
            return None

        zip_buffer.seek(0)
        filename = f"contratacao_{safe_pncp}_arquivos.zip"
        return zip_buffer.getvalue(), filename

    def evaluate_batch(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        limit: int = 50
    ) -> List[WorkspaceCandidate]:
        """
        Runs SLM batch evaluation on candidates in the workspace.
        If candidate_ids is provided, evaluates those specific candidates.
        Otherwise, evaluates top `limit` un-evaluated candidates ordered by blended_rank.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return []

        # Parse criteria
        if isinstance(ws.criterios_json, dict):
            criterios_dict = ws.criterios_json
        else:
            try:
                criterios_dict = json.loads(ws.criterios_json) if ws.criterios_json else {}
            except Exception:
                criterios_dict = {}
        criterios_obj = CriteriosBusca(**criterios_dict) if isinstance(criterios_dict, dict) and criterios_dict else CriteriosBusca(objeto=ws.descricao_necessidade)

        query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if candidate_ids:
            candidates = query.filter(WorkspaceCandidate.id.in_(candidate_ids)).all()
        else:
            candidates = query.filter(WorkspaceCandidate.triagem_resultado.is_(None)).order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()

        evaluated_candidates = []
        
        # Verifica se o agrupamento por lote LLM está ativado na workspace ou passado explicitamente
        use_llm_batch = getattr(ws, "llm_batch_enabled", False)
        batch_size = getattr(ws, "llm_batch_size", 10) or 10

        if use_llm_batch:
            logger.info(f"[workspace_service] Triando {len(candidates)} candidatos via Lote LLM (batch_size={batch_size})")
            candidates_data = []
            for cand in candidates:
                detail = self.get_candidate_detail(db, workspace_id, cand.id)
                meta_dict = detail.get("metadata") if detail else None
                candidates_data.append({
                    "id": cand.id,
                    "title": cand.title,
                    "description": cand.description,
                    "valor": cand.valor_estimado,
                    "metadata_dict": meta_dict
                })

            resultados_map = self.triage_service.avaliar_candidatos_batch_llm(
                criterios=criterios_obj,
                candidates_data=candidates_data,
                llm_batch_size=batch_size
            )

            for cand in candidates:
                cand_id_str = str(cand.id)
                if cand_id_str in resultados_map:
                    triagem = resultados_map[cand_id_str]
                    cand.triagem_resultado = triagem.resultado.value
                    cand.triagem_justificativa = triagem.analysis
                    cand.triagem_avaliado_em = datetime.utcnow()

                    from app.services.embedding_service import compute_blended_score
                    score = compute_blended_score(
                        es_rank=cand.es_rank or 999,
                        total_count=max(ws.total_candidates or 100, 1),
                        semantic_similarity=cand.semantic_similarity,
                        user_flag=cand.user_flag,
                        triagem_resultado=cand.triagem_resultado
                    )
                    cand.blended_rank = 1000.0 - score * 100.0 + ((cand.es_rank or 999) * 0.1)
                    evaluated_candidates.append(cand)
        else:
            for cand in candidates:
                # Lazy fetch metadata detail first to enrich prompt
                detail = self.get_candidate_detail(db, workspace_id, cand.id)
                meta_dict = detail.get("metadata") if detail else None

                try:
                    triagem = self.triage_service.avaliar_candidato_single(
                        criterios=criterios_obj,
                        candidate_title=cand.title,
                        candidate_description=cand.description,
                        candidate_valor=cand.valor_estimado,
                        metadata_dict=meta_dict
                    )
                    
                    cand.triagem_resultado = triagem.resultado.value
                    cand.triagem_justificativa = triagem.analysis
                    cand.triagem_avaliado_em = datetime.utcnow()

                    # Re-calculate blended rank score with triagem_resultado modifier (DISCARD candidates pushed to bottom)
                    from app.services.embedding_service import compute_blended_score
                    score = compute_blended_score(
                        es_rank=cand.es_rank or 999,
                        total_count=max(ws.total_candidates or 100, 1),
                        semantic_similarity=cand.semantic_similarity,
                        user_flag=cand.user_flag,
                        triagem_resultado=cand.triagem_resultado
                    )
                    cand.blended_rank = 1000.0 - score * 100.0 + ((cand.es_rank or 999) * 0.1)

                    evaluated_candidates.append(cand)
                except Exception as e:
                    logger.error(f"Error evaluating candidate {cand.id} with triage service: {e}")

        db.commit()
        return evaluated_candidates

    def get_workspace_chat_history(
        self,
        db: Session,
        workspace_id: str,
        conversation_id: Optional[str] = None,
    ) -> List[WorkspaceChat]:
        """
        Retrieves one conversation's chat messages ordered chronologically.

        Omitting ``conversation_id`` preserves the legacy default-conversation
        API while allowing callers to address any durable conversation.
        """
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
        """
        Replaces one conversation's chat history and updates its SDK identity.
        """
        ws = self.get_workspace(db, workspace_id)
        if not ws:
            return None

        conversation = self.get_conversation(db, workspace_id, conversation_id)
        if conversation is None:
            return None

        if sdk_conversation_id is not None:
            from app.services.maestro_agent import validate_saved_agent_conversation_id

            validate_saved_agent_conversation_id(sdk_conversation_id)
            conversation.sdk_conversation_id = sdk_conversation_id
            if conversation.id == self.get_conversation(db, workspace_id).id:
                ws.sdk_conversation_id = sdk_conversation_id

        # Replace existing messages
        db.query(WorkspaceChat).filter_by(
            workspace_id=workspace_id, conversation_id=conversation.id
        ).delete(synchronize_session="fetch")

        new_chats = []
        for msg in messages:
            role = getattr(msg, "role", None) if hasattr(msg, "role") else (msg.get("role") if isinstance(msg, dict) else None)
            content = getattr(msg, "content", None) if hasattr(msg, "content") else (msg.get("content") if isinstance(msg, dict) else None)
            candidate_id = getattr(msg, "candidate_id", None) if hasattr(msg, "candidate_id") else (msg.get("candidate_id") if isinstance(msg, dict) else None)
            reasoning = getattr(msg, "reasoning", None) if hasattr(msg, "reasoning") else (msg.get("reasoning") if isinstance(msg, dict) else None)
            turn_id = getattr(msg, "turn_id", None) if hasattr(msg, "turn_id") else (msg.get("turn_id") if isinstance(msg, dict) else None)

            chat_item = WorkspaceChat(
                workspace_id=workspace_id,
                conversation_id=conversation.id,
                candidate_id=candidate_id,
                turn_id=turn_id,
                role=role,
                content=content,
                reasoning=reasoning if role == "assistant" else None,
            )
            db.add(chat_item)
            new_chats.append(chat_item)

        db.commit()
        for chat_item in new_chats:
            db.refresh(chat_item)

        db.refresh(ws)
        return new_chats
