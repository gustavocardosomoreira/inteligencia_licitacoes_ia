import json
import logging
from pathlib import Path
from typing import Dict, Any, Mapping, Optional, Sequence
from urllib.parse import urlsplit
from sqlalchemy import func, text
from sqlalchemy.orm import Session, load_only, sessionmaker

from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
)
from app.db.candidate_decision_models import CandidateDecisionState
from app.db.price_evidence_models import PriceObservation
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.archive_manifest import ArchiveManifestInspector, ArchiveMemberRejected
from app.services.focus_packet import FocusPacketService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.workspace_context import WorkspaceContextAssembler, WorkspaceTurnContext
from app.services.candidate_detail import CandidateDetailService
from app.services.file_enrichment import FileEnrichmentService
from app.procurement import (
    DocumentSizeLimitExceeded,
    ProcurementAcquisition,
    ProcurementDocumentService,
    ProcurementFileService,
    get_procurement_acquisition,
)

logger = logging.getLogger(__name__)

class WorkspaceContextService:
    """Assemble bounded agent context from workspace, decision and Procurement state."""

    CANONICAL_SOURCE_TYPES = frozenset(("contratacao", "ata", "contrato"))
    DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES = 500 * 1024 * 1024

    def __init__(
        self,
        decision_service: Optional[CandidateDecisionService] = None,
        context_assembler: Optional[WorkspaceContextAssembler] = None,
        procurement_acquisition: Optional[ProcurementAcquisition] = None,
        procurement_files: Optional[ProcurementFileService] = None,
        procurement_documents: Optional[ProcurementDocumentService] = None,
        candidate_detail_service: Optional[CandidateDetailService] = None,
        archive_inspector: Optional[ArchiveManifestInspector] = None,
        focus_download_limit_bytes: int = DEFAULT_FOCUS_DOWNLOAD_LIMIT_BYTES,
    ):
        self._decision_service = decision_service or CandidateDecisionService()
        self._price_evidence_service = PriceEvidenceService()
        self._archive_inspector = archive_inspector or ArchiveManifestInspector()
        if focus_download_limit_bytes < 1:
            raise ValueError("focus_download_limit_bytes must be positive")
        self._focus_download_limit_bytes = focus_download_limit_bytes
        self._context_assembler = context_assembler or WorkspaceContextAssembler(
            focus_service=FocusPacketService(
                archive_manifest_loader=self._load_archive_manifests
            )
        )
        acquisition = procurement_acquisition or get_procurement_acquisition()
        self._candidate_detail_service = candidate_detail_service or CandidateDetailService(
            procurement=acquisition
        )
        self._procurement_files = procurement_files or ProcurementFileService(acquisition)
        self._procurement_documents = procurement_documents or ProcurementDocumentService()

    @property
    def context_assembler(self) -> WorkspaceContextAssembler:
        return self._context_assembler

    def choose_autonomous_candidate_id(
        self, db: Session, workspace_id: str
    ) -> Optional[int]:
        """Choose from the canonical transient focus queue without hydration."""
        queue = self._decision_service.get_focus_queue(db, workspace_id)
        return queue[0].id if queue else None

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
        if source_type in WorkspaceContextService.CANONICAL_SOURCE_TYPES:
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
        url = WorkspaceContextService._archive_source_url(item)
        if url:
            manifest["source_url"] = url
        return manifest

    def _materialize_remote_archive_manifests(
        self,
        db: Session,
        candidate_ncp: Optional[str],
        files: list[Any],
    ) -> list[Dict[str, Any]]:
        """Download and inspect focused remote archives, or mark them deferred.

        URL-only file metadata has no local path for the lazy archive
        inspector. On explicit focus, use the normal bounded ingestion cache
        to materialize it. A failed/missing download remains visible as a
        deferred manifest instead of silently disappearing from the packet.
        """
        if not candidate_ncp:
            return []
        if db.in_transaction():
            db.rollback()
        short_sessions = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
        remaining_focus_bytes = self._focus_download_limit_bytes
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
                item.get("pncp_document_id")
                or item.get("sequencial_documento")
                or item.get("sequencialDocumento")
                or item.get("document_id")
                or item.get("idDocumento")
                or item.get("id")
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
                ref_item = dict(item)
                ref_item.setdefault("name", str(source_name))
                ref_item["url"] = url
                document_ref = self._procurement_files.document_ref(
                    candidate_ncp, ref_item
                )
                with short_sessions() as materialize_db:
                    if remaining_focus_bytes <= 0:
                        raise DocumentSizeLimitExceeded(
                            "candidate focus download byte limit reached"
                        )
                    max_bytes = min(
                        self._archive_inspector.policy.max_archive_bytes,
                        remaining_focus_bytes,
                    )
                    local_path = self._procurement_documents.materialize_bounded(
                        materialize_db,
                        document_ref,
                        max_bytes=max_bytes,
                    )
                    if local_path:
                        remaining_focus_bytes -= Path(local_path).stat().st_size
            except DocumentSizeLimitExceeded as exc:
                item["cache_state"] = "deferred"
                item["archive_status"] = "deferred"
                manifests.append(
                    self._deferred_archive_manifest(
                        item, archive_type, f"archive download deferred: {exc}"
                    )
                )
                continue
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
            detail = self._candidate_detail_service.get_candidate_detail(
                db, workspace_id, numeric_id, fetch_files=False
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
            if candidate is None:
                raise KeyError(f"candidate reference not found: {candidate_id}")
            file_result = FileEnrichmentService(
                procurement_files=self._procurement_files,
                db=db,
            ).enrich_candidate_files_result(candidate)
            files = file_result.files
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
                    "file_acquisition": file_result.status(),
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
            candidate_ncp = candidate.numero_controle_pncp if candidate is not None else None
            remote_archives = self._materialize_remote_archive_manifests(
                db, candidate_ncp, files
            )
            loaded["files"] = file_result.focus_files()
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
        payload = WorkspaceContextService._json_payload(raw)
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
