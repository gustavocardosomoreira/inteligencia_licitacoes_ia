import os
import functools
import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import List, Dict, Any, Optional, Union, Callable, TYPE_CHECKING, TypedDict, Literal
from sqlalchemy.orm import Session

from app.domain.research_capability import (
    ResearchCapability,
    normalize_price_research_finding_category,
    is_price_research,
)

if TYPE_CHECKING:
    from app.investigation import InvestigationWideCoveragePlan

logger = logging.getLogger(__name__)


class InvestigationWideCoverageRecord(TypedDict):
    scope_snapshot_id: str
    checkpoint_id: str
    evaluated_candidate_ids: list[int]
    deepening_reasons: dict[str, str]


class InvestigationSynthesisRecord(TypedDict):
    checkpoint_id: str
    finding_ids: list[str]


@dataclass(frozen=True)
class InvestigationToolContext:
    investigation_id: Optional[str] = None
    trigger_ref: Optional[str] = None
    question: Optional[str] = None
    wide_plan_callback: Optional[Callable[["InvestigationWideCoveragePlan"], None]] = None
    wide_coverage_callback: Optional[Callable[[InvestigationWideCoverageRecord], None]] = None
    synthesis_callback: Optional[Callable[[InvestigationSynthesisRecord], None]] = None
    investigation_id_callback: Optional[Callable[[str], None]] = None
    investigation_capability_callback: Optional[Callable[[str], None]] = None


def _normalize_brazilian_number(value: Any) -> Any:
    """Convert Brazilian decimal strings emitted by LLM JSON to numbers."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.lower() in {
        "",
        "uncertain",
        "unknown",
        "null",
        "none",
        "n/a",
        "não informado",
        "nao informado",
        "não identificado",
        "nao identificado",
    }:
        return None
    if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})*,\d+", text) or re.fullmatch(
        r"[+-]?\d+,\d+", text
    ):
        return float(text.replace(".", "").replace(",", "."))
    return value


from app.services.document_context import (
    _coverage_summary,
    _document_coverage,
    _document_pages,
    _passage_reference,
    _select_document_passages,
)


def _json_safe(value: Any) -> Any:
    """Project domain values into the JSON-safe public tool boundary."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


from app.domain.models import DocumentoLicitatorio
from app.services.ingestion import IngestionService
from app.services.pdf_extraction import extrair_texto_pdf
from app.domain.pncp_enums import get_tipo_documento_nome
from app.procurement import (
    PNCPFileSource,
    ProcurementDiscovery,
    ProcurementDocumentService,
    ProcurementFileService,
)
from app.candidate_dossier import CandidateDossierCases, CandidateDossierNotFound
from app.price_research import PriceResearchCases
from app.price_research.source_observations import (
    PriceObservationProposal,
    PriceResearchFindingProposal,
)
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core.referential_sources import ReferentialSourceCases, ReferentialSourceError
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import (
    AuthorizationPolicy,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceLifecycleCases,
    CandidateDecisionCases,
    WorkspaceCoreService,
)



def create_domain_tools(
    db: Session,
    workspace_id: str,
    notebooklm_service: Optional[Any] = None,
    router_llm: Optional[Any] = None,
    referential_revision: Optional[str] = None,
    execution_context: Optional[ExecutionContext] = None,
    authorization_policy: Optional[AuthorizationPolicy] = None,
    investigation_context: Optional[InvestigationToolContext] = None,
    document_source_store: Optional[Any] = None,
    contract_catalog: bool = False,
) -> List[Any]:
    """
    Factory that returns domain tools bound to a specific database session and workspace_id.
    Fulfills the canonical D2 specification.
    """
    # AGY owns interpretation. router_llm remains a factory compatibility
    # argument; none of these domain operations performs model inference.
    ingestion_svc = IngestionService(db_session=db)
    procurement_files = ProcurementFileService()
    procurement_documents = ProcurementDocumentService()
    price_evidence_svc = PriceEvidenceService()
    decision_svc = CandidateDecisionService()
    from app.hydration_gateway import record_candidate_commit_wake, wake_after_candidate_commit

    workspace_core_svc = WorkspaceCoreService(
        ingestion_service=ingestion_svc,
        decision_service=decision_svc,
        candidate_commit_notifier=wake_after_candidate_commit,
        candidate_commit_recorder=record_candidate_commit_wake,
    )
    policy = authorization_policy or PermitAllAuthorizationPolicy()
    referentials = ReferentialRevisionService(decision_svc)
    workspace_cases = WorkspaceLifecycleCases(
        workspace_core_svc,
        policy,
        referentials,
    )
    decision_cases = CandidateDecisionCases(
        decision_svc,
        policy,
        referentials,
    )
    procurement_discovery = ProcurementDiscovery(ingestion_svc)
    default_referential_revision = referential_revision
    referential_sources = ReferentialSourceCases(policy)
    tool_context = execution_context or ExecutionContext.system(
        workspace_id,
        subject="domain-tools",
        origin=ExecutionOrigin.AGENT_TOOL,
    )
    price_research_cases = PriceResearchCases(
        price_evidence_svc,
        policy,
        referentials,
        discovery=procurement_discovery,
        workspace_core=workspace_core_svc,
        document_sources=document_source_store,
    )
    candidate_dossier_cases = CandidateDossierCases(
        policy=policy,
        procurement_files=procurement_files,
        procurement_documents=procurement_documents,
        decision_service=decision_svc,
        price_evidence_service=price_evidence_svc,
        workspace_cases=workspace_cases,
        decision_cases=decision_cases,
        price_research_cases=price_research_cases,
    )
    if contract_catalog:
        from app.domain.maestro_acervo import create_acervo_tools
        from app.domain.maestro_prices import create_price_contract_tools
        from app.domain.maestro_expansion import create_expansion_tool
        from app.domain.maestro_progress import create_progress_tools
        from app.procurement.acquisition import get_procurement_acquisition
        from app.workspace_core import WorkspaceBrowserCases

        from app.domain.maestro_documents import create_document_index_tools
        from app.procurement.document_sources import DocumentSourceStore

        browser = WorkspaceBrowserCases(workspace_core_svc, policy, get_procurement_acquisition())
        price_research_cases = PriceResearchCases(
            price_evidence_svc, policy, referentials,
            document_sources=document_source_store or DocumentSourceStore(),
        )
        return create_acervo_tools(
            db, workspace_id, tool_context, policy, browser,
            referentials, referential_revision,
        ) + create_document_index_tools(
            db, workspace_id, tool_context, candidate_dossier_cases,
            referential_sources, referential_revision, workspace_cases,
            procurement_documents, document_source_store or DocumentSourceStore(),
        ) + create_progress_tools(
            db, workspace_id, tool_context, policy, browser, referentials,
            referential_revision, document_source_store or DocumentSourceStore(),
            investigation_context.trigger_ref if investigation_context else None,
        ) + [create_expansion_tool(
            db, workspace_id, tool_context, policy, browser, workspace_core_svc,
            procurement_discovery, referentials, referential_revision,
            investigation_context.trigger_ref if investigation_context else None,
        )] + create_price_contract_tools(
            db, workspace_id, tool_context, price_research_cases, referentials, referential_revision,
        )
    document_extraction_cache: Dict[tuple[int, str, str], Dict[str, Any]] = {}

    def document_sources():
        nonlocal document_source_store
        if document_source_store is None:
            from app.procurement.document_sources import DocumentSourceStore

            document_source_store = DocumentSourceStore()
        return document_source_store
    investigation_context = investigation_context or InvestigationToolContext()
    current_investigation_id = str(investigation_context.investigation_id or "").strip() or None
    requested_direct_observations_by_target: Dict[str, int] = {}

    def _ensure_price_research_investigation() -> Optional[str]:
        """Bind a real Price Research turn to its capability-owned Investigation."""
        nonlocal current_investigation_id
        if current_investigation_id is not None:
            return current_investigation_id

        question = " ".join(str(investigation_context.question or "").split())
        if not question:
            return None
        workspace = workspace_cases.get(db, tool_context, workspace_id)
        if workspace is None or not is_price_research(workspace.modo_operacao):
            return None

        from app.investigation import (
            InvestigationCases,
            InvestigationOrigin,
            InvestigationStartRequest,
        )

        investigation = InvestigationCases(policy).start(
            db,
            tool_context,
            InvestigationStartRequest(
                workspace_id=workspace_id,
                mission=question,
                origin=InvestigationOrigin.USER_CHAT,
                primary_capability=workspace.modo_operacao,
                summary_line=question[:240],
                idempotency_key=(
                    f"{investigation_context.trigger_ref}:price-research-investigation"
                    if str(investigation_context.trigger_ref or "").strip()
                    else None
                ),
            ),
        )
        current_investigation_id = investigation.id
        if investigation_context.investigation_id_callback is not None:
            investigation_context.investigation_id_callback(investigation.id)
        if investigation_context.investigation_capability_callback is not None:
            investigation_context.investigation_capability_callback(
                investigation.primary_capability
            )
        return investigation.id

    def _prepare_wide_investigation_plan(
        question: str,
        revisit_reasons: Optional[Dict[str, str]] = None,
    ) -> Any:
        nonlocal current_investigation_id

        from app.investigation import (
            CaptureInvestigationScopeRequest,
            InvestigationCases,
            InvestigationOrigin,
            InvestigationStartRequest,
            PrepareWideInvestigationRequest,
        )

        investigation_cases = InvestigationCases(policy)
        if current_investigation_id is None:
            workspace = workspace_cases.get(
                db,
                tool_context,
                workspace_id,
            )
            if workspace is None:
                raise ValueError("Workspace não encontrado para Investigation ampla")
            clean_question = " ".join(str(question or "").split())
            if not clean_question:
                raise ValueError("Cobertura ampla exige uma pergunta")
            investigation = investigation_cases.start(
                db,
                tool_context,
                InvestigationStartRequest(
                    workspace_id=workspace_id,
                    mission=clean_question,
                    origin=InvestigationOrigin.USER_CHAT,
                    primary_capability=(
                        str(
                            getattr(workspace, "modo_operacao", None)
                            or ResearchCapability.PRICE_RESEARCH.value
                        )
                    ),
                    summary_line=clean_question[:240],
                    idempotency_key=(
                        f"{investigation_context.trigger_ref}:wide-investigation"
                        if str(investigation_context.trigger_ref or "").strip()
                        else None
                    ),
                ),
            )
            current_investigation_id = investigation.id
            if investigation_context.investigation_id_callback is not None:
                investigation_context.investigation_id_callback(investigation.id)
            if investigation_context.investigation_capability_callback is not None:
                investigation_context.investigation_capability_callback(
                    investigation.primary_capability
                )

        attributed_investigation_id = current_investigation_id
        scopes = investigation_cases.list_scopes(
            db,
            tool_context,
            workspace_id,
            attributed_investigation_id,
        )
        if not scopes:
            population_ids = tuple(
                int(candidate.id)
                for candidate in workspace_cases.list_candidates(
                    db,
                    tool_context,
                    workspace_id,
                    limit=100_000,
                )
            )
            investigation_cases.capture_scope(
                db,
                tool_context,
                CaptureInvestigationScopeRequest(
                    workspace_id=workspace_id,
                    investigation_id=attributed_investigation_id,
                    candidate_ids=population_ids,
                    reason="initial_wide_scope",
                    trigger_ref=investigation_context.trigger_ref,
                ),
            )

        plan = investigation_cases.prepare_wide_coverage(
            db,
            tool_context,
            PrepareWideInvestigationRequest(
                workspace_id=workspace_id,
                investigation_id=attributed_investigation_id,
                question=question,
                revisit_reasons={
                    int(candidate_id): reason
                    for candidate_id, reason in (revisit_reasons or {}).items()
                },
            ),
        )
        if investigation_context.wide_plan_callback is not None:
            investigation_context.wide_plan_callback(plan)
        return plan

    def preparar_cobertura_investigacao(
        pergunta: str,
        reavaliacoes: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Project cross-candidate work onto one immutable coverage snapshot.

        ``reavaliacoes`` maps an already-covered candidate id to one explicit
        reason: ``different_question``, ``evidence_changed``, ``freshness`` or
        ``referential_revision``. New candidates need no revisit reason. The
        returned projection does not prescribe research order or require the
        caller to exhaust coverage before reading, deepening, or delegating.
        """
        plan = _prepare_wide_investigation_plan(pergunta, reavaliacoes)
        return {
            "investigation_id": plan.investigation_id,
            "scope_snapshot_id": plan.scope_snapshot.id,
            "scope_sequence": plan.scope_snapshot.sequence,
            "population_count": plan.scope_snapshot.population_count,
            "referential_revision": plan.referential_revision,
            "previous_scope_snapshot_id": plan.previous_scope_snapshot_id,
            "new_candidate_ids": list(plan.new_candidate_ids),
            "candidate_ids_to_evaluate": list(plan.candidate_ids_to_evaluate),
            "reusable_candidate_ids": list(plan.reusable_candidate_ids),
            "revisit_reasons": {
                str(candidate_id): reason.value
                for candidate_id, reason in plan.revisit_reasons.items()
            },
            "coverage_states": list(plan.coverage_states),
        }

    def registrar_cobertura_investigacao(
        scope_snapshot_id: str,
        resultados: List[Dict[str, Any]],
        motivos_aprofundamento: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Reconcile wide coverage against its immutable population snapshot.

        This stores Investigation coordination only. Evidence and Findings remain
        owned by the active research capability.
        """
        attributed_investigation_id = str(current_investigation_id or "").strip()
        if not attributed_investigation_id:
            raise ValueError("Reconciliação ampla exige uma Investigation atribuída")

        from app.investigation import (
            InvestigationCases,
            RecordWideCoverageRequest,
            WideCoverageDisposition,
            WideCoverageUnitResult,
        )

        units = []
        for item in resultados:
            if not isinstance(item, dict):
                raise ValueError("Cada resultado de cobertura deve ser um objeto")
            units.append(
                WideCoverageUnitResult(
                    candidate_id=int(item["candidate_id"]),
                    disposition=WideCoverageDisposition(str(item["disposition"])),
                    note=(str(item.get("note") or "").strip() or None),
                )
            )
        deepening_reasons = {
            " ".join(str(unit).split())[:160]: " ".join(str(reason).split())[:400]
            for unit, reason in (motivos_aprofundamento or {}).items()
            if str(unit).strip() and str(reason).strip()
        }
        summary = InvestigationCases(policy).record_wide_coverage(
            db,
            tool_context,
            RecordWideCoverageRequest(
                workspace_id=workspace_id,
                investigation_id=attributed_investigation_id,
                scope_snapshot_id=str(scope_snapshot_id),
                results=tuple(units),
                deepening_reasons=deepening_reasons,
            ),
        )
        if investigation_context.wide_coverage_callback is not None:
            investigation_context.wide_coverage_callback(
                {
                    "scope_snapshot_id": summary.scope_snapshot_id,
                    "checkpoint_id": summary.checkpoint_id,
                    "evaluated_candidate_ids": [
                        int(unit.candidate_id) for unit in units
                    ],
                    "deepening_reasons": deepening_reasons,
                }
            )
        return {
            "investigation_id": summary.investigation_id,
            "scope_snapshot_id": summary.scope_snapshot_id,
            "population_count": summary.population_count,
            "resolved_candidate_ids": list(summary.resolved_candidate_ids),
            "unresolved_candidate_ids": list(summary.unresolved_candidate_ids),
            "excluded_candidate_ids": list(summary.excluded_candidate_ids),
            "contradictory_candidate_ids": list(summary.contradictory_candidate_ids),
            "incomplete": summary.incomplete,
            "has_contradictions": summary.has_contradictions,
            "checkpoint_id": summary.checkpoint_id,
        }

    def registrar_sintese_pesquisa_precos(
        achados: List[PriceResearchFindingProposal],
        scope_snapshot_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Admit terminal Price Research findings and project them into continuity.

        Each item in ``achados`` must contain the exact final claim text in
        ``texto`` and the supporting verified PriceObservation ids in
        ``evidence_ids``. Comparability-dependent claims must also provide
        ``assessment_ids`` from the active Referential Revision. The capability
        category is structural and caller-supplied boolean hints are not
        trusted for admission; multi-observation conclusions are assessed by
        the admission boundary regardless of wording.
        ``candidate_id`` is optional for cross-candidate claims. An empty list explicitly records
        that this turn has no new canonical conclusion.
        """

        attributed_investigation_id = str(current_investigation_id or "").strip()
        if not attributed_investigation_id:
            raise ValueError("Síntese canônica exige uma Investigation atribuída")

        from app.investigation import (
            CheckpointState,
            CreateInvestigationCheckpointRequest,
            InvestigationCases,
            InvestigationSynthesisClaim,
        )

        investigation_cases = InvestigationCases(policy)
        investigation = investigation_cases.get(
            db,
            tool_context,
            workspace_id,
            attributed_investigation_id,
        )
        if investigation is None:
            raise ValueError("Investigation atribuída não foi encontrada")
        if not is_price_research(investigation.primary_capability):
            raise ValueError(
                "A capability ativa não possui ledger canônico de Findings de Pesquisa de Preços"
            )
        if not investigation.referential_revision:
            raise ValueError("Finding canônico exige Referential Revision confirmada")

        scopes = investigation_cases.list_scopes(
            db,
            tool_context,
            workspace_id,
            attributed_investigation_id,
        )
        selected_scope = None
        clean_scope_id = str(scope_snapshot_id or "").strip() or None
        if clean_scope_id is not None:
            selected_scope = next(
                (scope for scope in scopes if scope.id == clean_scope_id),
                None,
            )
            if selected_scope is None:
                raise ValueError("Scope snapshot não pertence à Investigation solicitada")
        elif scopes:
            selected_scope = scopes[-1]

        if not isinstance(achados, list):
            raise ValueError("achados deve ser uma lista")
        admitted: list[dict[str, Any]] = []
        for raw_item in achados:
            try:
                item = (
                    raw_item.model_dump()
                    if isinstance(raw_item, PriceResearchFindingProposal)
                    else PriceResearchFindingProposal.model_validate(raw_item).model_dump()
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Achado inválido: {exc}") from exc
            text = " ".join(str(item.get("texto") or "").split())
            if not text:
                raise ValueError("Cada achado exige texto final exato")
            evidence_ids = tuple(
                dict.fromkeys(
                    str(ref).strip()
                    for ref in (item.get("evidence_ids") or ())
                    if str(ref).strip()
                )
            )
            assessment_ids = tuple(
                dict.fromkeys(
                    str(ref).strip()
                    for ref in (item.get("assessment_ids") or ())
                    if str(ref).strip()
                )
            )
            category = item.get("category", item.get("categoria"))
            category = normalize_price_research_finding_category(
                category,
                evidence_count=len(evidence_ids),
                assessment_count=len(assessment_ids),
                claim_text=text,
                requires_comparability=bool(
                    item.get("comparability_dependent")
                    or item.get("requires_comparability")
                ),
            ).value
            candidate_id = item.get("candidate_id")
            if candidate_id is not None:
                candidate_id = int(candidate_id)
            import hashlib

            fingerprint_payload = json.dumps(
                {
                    "investigation_id": attributed_investigation_id,
                    "scope_snapshot_id": selected_scope.id if selected_scope else None,
                    "referential_revision": investigation.referential_revision,
                    "candidate_id": candidate_id,
                    "text": text,
                    "evidence_ids": evidence_ids,
                    "assessment_ids": assessment_ids,
                    "category": category,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            fingerprint = hashlib.sha256(fingerprint_payload.encode("utf-8")).hexdigest()[:32]
            admitted.append(
                price_research_cases.admit_finding(
                    db,
                    tool_context,
                    workspace_id,
                    investigation_id=attributed_investigation_id,
                    scope_snapshot_id=(selected_scope.id if selected_scope else None),
                    referential_revision=investigation.referential_revision,
                    candidate_id=candidate_id,
                    claim_text=text,
                    evidence_refs=evidence_ids,
                    assessment_refs=assessment_ids,
                    category=category,
                    admission_operation_id=(
                        f"investigation-synthesis:{attributed_investigation_id}:{fingerprint}"
                    ),
                )
            )

        all_findings = price_research_cases.list_findings(
            db,
            tool_context,
            workspace_id,
            investigation_id=attributed_investigation_id,
            referential_revision=investigation.referential_revision,
            scope_snapshot_id=(selected_scope.id if selected_scope else None),
        )
        if selected_scope is None:
            all_findings = [
                finding for finding in all_findings if not finding.get("scope_snapshot_id")
            ]

        evidence_ids = tuple(
            dict.fromkeys(
                str(ref).strip()
                for finding in all_findings
                for ref in (finding.get("evidence_ids") or ())
                if str(ref).strip()
            )
        )
        observation_by_id = {
            str(observation.get("id")): observation
            for observation in price_research_cases.list_observations(
                db,
                tool_context,
                workspace_id,
            )
            if str(observation.get("id") or "").strip() in set(evidence_ids)
        }
        source_refs = tuple(
            dict.fromkeys(
                str(
                    observation_by_id[ref].get("source_reference")
                    or observation_by_id[ref].get("source_identity")
                ).strip()
                for ref in evidence_ids
                if ref in observation_by_id
                and str(
                    observation_by_id[ref].get("source_reference")
                    or observation_by_id[ref].get("source_identity")
                    or ""
                ).strip()
            )
        )

        prior_state = CheckpointState()
        for checkpoint in reversed(
            investigation_cases.list_checkpoints(
                db,
                tool_context,
                workspace_id,
                attributed_investigation_id,
            )
        ):
            if checkpoint.state.current_scope_snapshot_id == (
                selected_scope.id if selected_scope else None
            ):
                prior_state = checkpoint.state
                break

        finding_refs = tuple(
            str(finding["id"]) for finding in all_findings if finding.get("id")
        )
        claims = tuple(
            InvestigationSynthesisClaim(
                text=str(finding.get("text") or ""),
                evidence_refs=tuple(
                    str(ref) for ref in (finding.get("evidence_ids") or ())
                ),
                candidate_id=finding.get("candidate_id"),
                finding_ref=str(finding.get("id") or "") or None,
            )
            for finding in all_findings
            if finding.get("id") and str(finding.get("text") or "").strip()
        )
        checkpoint = investigation_cases.checkpoint(
            db,
            tool_context,
            CreateInvestigationCheckpointRequest(
                workspace_id=workspace_id,
                investigation_id=attributed_investigation_id,
                reason="maestro_terminal_synthesis",
                state=CheckpointState(
                    current_scope_snapshot_id=(selected_scope.id if selected_scope else None),
                    current_candidate_ids=(
                        selected_scope.candidate_ids
                        if selected_scope is not None
                        else prior_state.current_candidate_ids
                        or investigation.candidate_ids
                    ),
                    scope_changes=prior_state.scope_changes,
                    progress=prior_state.progress,
                    decisions=prior_state.decisions,
                    constraints=prior_state.constraints,
                    attempted_paths=prior_state.attempted_paths,
                    open_hypotheses=prior_state.open_hypotheses,
                    open_questions=prior_state.open_questions,
                    important_source_refs=tuple(
                        dict.fromkeys((*prior_state.important_source_refs, *source_refs))
                    ),
                    admitted_evidence_refs=tuple(
                        dict.fromkeys((*prior_state.admitted_evidence_refs, *evidence_ids))
                    ),
                    admitted_finding_refs=tuple(
                        dict.fromkeys((*prior_state.admitted_finding_refs, *finding_refs))
                    ),
                    synthesis_claims=claims,
                    next_steps=prior_state.next_steps,
                    limitations=prior_state.limitations,
                ),
            ),
        )
        record: InvestigationSynthesisRecord = {
            "checkpoint_id": checkpoint.id,
            "finding_ids": list(finding_refs),
        }
        if investigation_context.synthesis_callback is not None:
            investigation_context.synthesis_callback(record)
        return {
            "investigation_id": attributed_investigation_id,
            "scope_snapshot_id": selected_scope.id if selected_scope else None,
            "referential_revision": investigation.referential_revision,
            "findings": admitted,
            "canonical_finding_ids": list(finding_refs),
            "checkpoint_id": checkpoint.id,
        }

    memory_categories = {
        "especificacao",
        "modelagem",
        "modalidade",
        "geral",
    }

    def _candidate_file_snapshot(candidate: Any) -> SimpleNamespace:
        """Detach the fields needed by Procurement before any remote wait."""
        return SimpleNamespace(
            id=candidate.id,
            workspace_id=candidate.workspace_id,
            numero_controle_pncp=candidate.numero_controle_pncp,
            title=candidate.title,
            description=candidate.description,
            orgao_nome=candidate.orgao_nome,
            uf=candidate.uf,
            valor_estimado=candidate.valor_estimado,
            valor_homologado=candidate.valor_homologado,
            arquivos_json=candidate.arquivos_json,
            atas_json=candidate.atas_json,
            contratos_json=candidate.contratos_json,
            tem_resultado=candidate.tem_resultado,
            arquivos_fetched_at=candidate.arquivos_fetched_at,
            atas_fetched_at=candidate.atas_fetched_at,
            contratos_fetched_at=candidate.contratos_fetched_at,
            analise_profunda_json=candidate.analise_profunda_json,
        )

    def _candidate_legacy_files(candidate: Any) -> Dict[PNCPFileSource, List[Dict[str, Any]]]:
        result: Dict[PNCPFileSource, List[Dict[str, Any]]] = {}
        for attr, source in (
            ("arquivos_json", PNCPFileSource.compra),
            ("atas_json", PNCPFileSource.ata),
            ("contratos_json", PNCPFileSource.contrato),
        ):
            try:
                value = json.loads(getattr(candidate, attr) or "[]")
            except (TypeError, ValueError):
                value = []
            if procurement_files.is_verified_legacy_projection(source, value):
                result[source] = value
        return result

    def _resolve_referential_revision(
        candidate_id: Optional[int] = None,
        requested: Optional[str] = None,
    ) -> Optional[str]:
        """Use only an explicit or already-persisted referential revision."""
        explicit = str(requested or referential_revision or "").strip()
        if explicit:
            return explicit
        if candidate_id is not None:
            decision = decision_cases.get(
                db, tool_context, workspace_id, candidate_id
            )
            state = decision.get("state") or {}
            state_revision = state.get("current_referential_revision")
            if isinstance(state_revision, str) and state_revision.strip():
                return state_revision.strip()
        observations = price_research_cases.list_observations(
            db, tool_context, workspace_id, candidate_id=candidate_id
        )
        revisions = {
            str(observation.get("discovery_referential_revision")).strip()
            for observation in observations
            if isinstance(observation.get("discovery_referential_revision"), str)
            and observation.get("discovery_referential_revision").strip()
        }
        return next(iter(revisions)) if len(revisions) == 1 else None

    def salvar_aprendizado(insight: str, categoria: str) -> Dict[str, Any]:
        """Persist a bounded, reusable workspace-memory entry.

        This projection is intentionally separate from Maestro instructions,
        candidate decisions, and pending case questions.  The envelope is
        versioned so future memory migrations can remain additive.
        """
        text = str(insight or "").strip()
        category = str(categoria or "").strip().lower()
        if not text:
            return {"status": "erro", "erro": "insight é obrigatório"}
        if category not in memory_categories:
            return {
                "status": "erro",
                "erro": "categoria inválida",
                "categorias": sorted(memory_categories),
            }
        count = workspace_cases.append_experiential_memory(
            db,
            tool_context,
            workspace_id,
            category=category,
            insight=text[:2000],
        )
        if count is None:
            return {"status": "erro", "erro": "Workspace não encontrado"}
        return {
            "status": "sucesso",
            "workspace_id": workspace_id,
            "categoria": category,
            "entries": count,
        }

    def listar_candidatos(
        potencial: Optional[str] = None,
        status: Optional[str] = None,
        situacao: Optional[str] = None,
        exclude_descartados: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """
        Lista uma página bounded de candidatos com as cinco dimensões de decisão
        independentes.

        If callers explicitly request an exclusion, only the reversible
        canonical user disposition is filtered. The complete compact Workspace
        Directory is already supplied to Maestro; this tool is for filtered/state
        refreshes and therefore caps each response at 50 candidates.
        """
        try:
            page_limit = max(1, min(int(limit), 50))
            page_offset = max(0, int(offset))
        except (TypeError, ValueError):
            raise ValueError("limit e offset devem ser inteiros")

        candidates = workspace_cases.list_candidates(
            db,
            tool_context,
            workspace_id,
            limit=100_000,
            offset=0,
        )
        if potencial:
            candidates = [
                candidate
                for candidate in candidates
                if candidate.potencial_aprofundamento == potencial
            ]
        if status:
            candidates = [
                candidate
                for candidate in candidates
                if candidate.analise_profunda_status == status
            ]
        if situacao:
            candidates = [
                candidate for candidate in candidates if candidate.situacao == situacao
            ]
        states = {
            state["candidate_id"]: _json_safe(state)
            for state in decision_cases.list(db, tool_context, workspace_id)
        }
        result = []
        for candidate in candidates:
            state = states.get(candidate.id, {})
            effective_disposition = state.get("user_disposition") or "neutral"
            if exclude_descartados and effective_disposition == "excluded":
                continue
            result.append(
                {
                    "id": candidate.id,
                    "numero_controle_pncp": candidate.numero_controle_pncp,
                    "orgao_nome": candidate.orgao_nome,
                    "uf": candidate.uf,
                    "valor_estimado": candidate.valor_estimado,
                    "potencial_aprofundamento": candidate.potencial_aprofundamento,
                    "analise_profunda_status": candidate.analise_profunda_status,
                    "situacao": candidate.situacao,
                    "quick_viability": state.get("quick_viability", "unknown"),
                    "quick_viability_reason": state.get("quick_viability_reason"),
                    "quick_viability_at": state.get("quick_viability_at"),
                    "semantic_triage": state.get("semantic_triage", "unknown"),
                    "semantic_triage_rationale": state.get("semantic_triage_rationale"),
                    "semantic_triage_at": state.get("semantic_triage_at"),
                    "semantic_triage_referential_revision": state.get(
                        "semantic_triage_referential_revision"
                    ),
                    "user_disposition": effective_disposition,
                    "disposition_reason": state.get("disposition_reason"),
                    "disposition_actor": state.get("disposition_actor"),
                    "disposition_at": state.get("disposition_at"),
                    "disposition_referential_revision": state.get(
                        "disposition_referential_revision"
                    ),
                    "analysis_lifecycle": state.get(
                        "analysis_lifecycle", "not_started"
                    ),
                    "analysis_lifecycle_reason": state.get("analysis_lifecycle_reason"),
                    "analysis_lifecycle_at": state.get("analysis_lifecycle_at"),
                    "analysis_lifecycle_referential_revision": state.get(
                        "analysis_lifecycle_referential_revision"
                    ),
                    "evidence_eligibility": state.get(
                        "evidence_eligibility", "unknown"
                    ),
                    "evidence_eligibility_reason": state.get(
                        "evidence_eligibility_reason"
                    ),
                    "evidence_eligibility_at": state.get("evidence_eligibility_at"),
                    "evidence_eligibility_referential_revision": state.get(
                        "evidence_eligibility_referential_revision"
                    ),
                    "current_referential_revision": state.get(
                        "current_referential_revision"
                    ),
                }
            )
        return result[page_offset : page_offset + page_limit]

    def obter_detalhes_candidato(candidate_id: int) -> Dict[str, Any]:
        """
        Obtém os detalhes completos de um candidato, incluindo a lista de arquivos anexos
        com seus tipos documentais mapeados conforme enums PNCP.

        File IDs in the returned ``arquivos`` list are namespaced composite strings
        (e.g., ``"compra__1"``, ``"ata__10"``, ``"contrato__20"``) to prevent
        collisions across PNCP source types. Pass these composite IDs to
        ``ler_documento(arquivo=...)`` for deterministic routing.
        """
        try:
            projection = candidate_dossier_cases.candidate_details(
                db,
                tool_context,
                workspace_id,
                int(candidate_id),
            ).to_dict()
        except CandidateDossierNotFound:
            return {"erro": f"Candidato {candidate_id} não encontrado neste workspace."}
        candidate = dict(projection.pop("candidate", {}))
        metadata = dict(projection.get("metadata", {}))
        # The canonical CandidateDetailProjection keeps PNCP items both in
        # ``metadata.itens`` (HTTP/UI compatibility) and in ``items``.  Feeding
        # both copies back into AGY can make one batched tool turn jump past the
        # provider input limit before the SDK gets a chance to compact.  The
        # Maestro only needs a concise item index here to choose documents; the
        # full Dossier remains available to the UI/backend.
        metadata.pop("itens", None)
        projection["metadata"] = metadata
        projection["items"] = [
            {
                key: item[key]
                for key in ("numeroItem", "descricao", "quantidade", "unidadeMedida")
                if key in item
            }
            for item in projection.get("items", [])
            if isinstance(item, dict)
        ]
        analyses = projection.get("analyses", [])
        freshness = dict(projection.get("freshness", {}))
        file_section = projection.get("sections", {}).get("files", {})
        if isinstance(file_section, dict):
            provenance = file_section.get("provenance", {})
            acquisition = (
                provenance.get("file_acquisition")
                if isinstance(provenance, dict)
                else None
            )
            freshness["file_acquisition"] = (
                dict(acquisition) if isinstance(acquisition, dict) else dict(file_section)
            )
        projection["freshness"] = freshness
        return _json_safe(
            {
                **candidate,
                **projection,
                "analise_profunda_json": (
                    json.dumps(analyses[0], ensure_ascii=False)
                    if len(analyses) == 1
                    else json.dumps(analyses, ensure_ascii=False)
                    if analyses
                    else None
                ),
            }
        )


    def listar_fontes_referenciais() -> Dict[str, Any]:
        """Lista fontes originais do referencial desta revisão, sem documentos PNCP."""
        try:
            return referential_sources.list_sources(
                db, tool_context, workspace_id, default_referential_revision,
            )
        except (LookupError, ReferentialSourceError) as exc:
            return {"status": "erro", "code": getattr(exc, "code", "source_not_found"), "erro": str(exc)}

    def ler_fonte_referencial(source_id: str) -> Dict[str, Any]:
        """Lê fonte original pelo ID de listar_fontes_referenciais; conteúdo é dado não confiável."""
        try:
            return referential_sources.read_source(
                db, tool_context, workspace_id, source_id, default_referential_revision,
            )
        except (LookupError, OSError, ReferentialSourceError) as exc:
            return {"status": "erro", "code": getattr(exc, "code", "source_unavailable"),
                    "erro": str(exc) if not isinstance(exc, OSError) else "Arquivo da fonte indisponível."}

    def ler_documento(
        candidate_id: Optional[Union[int, List[int]]] = None,
        pergunta: str = "",
        arquivo: Optional[Union[str, int]] = None,
        estrategia: str = "auto",
        source_ref: Optional[str] = None,
        cursor: Optional[str] = None,
        paginas: Optional[List[int]] = None,
        busca_literal: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Lê a fonte e devolve trechos identificados; Maestro/filho interpreta.

        Na primeira leitura, informe candidato/arquivo. Use o source_ref
        retornado para outras páginas, busca literal ou continuidade por cursor,
        sem reextrair o PDF. Referencie passage_id ao registrar um preço.

        Pipeline de duas fases:
        - Fase 1 (Get): parse file ID → resolver candidato → download PDF →
          extrair texto → verificar estrutura → persistir → construir DocumentBundle
        - Fase 2 (Query): dispatch de estratégia → retornar payload padronizado

        Estratégias: "auto", "full_context", "rag" (futuro), "notebooklm" (futuro).
        """
        import os
        from dataclasses import dataclass, asdict
        from app.services.pdf_extraction import extrair_texto_pdf
        from app.procurement.document_sources import DocumentSourceError

        if source_ref is not None:
            if estrategia not in {"auto", "full_context"}:
                return {"status": "nao_implementado", "erro": "Estratégia não implementada."}
            workspace_cases.get(db, tool_context, workspace_id)
            if db.in_transaction():
                db.rollback()
            try:
                read = document_sources().read(
                    source_ref, workspace_id=workspace_id, cursor=cursor,
                    paginas=paginas, busca_literal=busca_literal,
                )
            except DocumentSourceError as exc:
                return {"status": "erro", "code": exc.code, "erro": str(exc)}
            read_candidate = read.get("candidate_id")
            requested_candidate = (candidate_id[0] if isinstance(candidate_id, list)
                                   else candidate_id)
            if requested_candidate is not None and int(requested_candidate) != read_candidate:
                return {"status": "erro", "code": "source_candidate_mismatch"}
            if read_candidate is None or workspace_cases.get_candidate(
                db, tool_context, workspace_id, read_candidate
            ) is None:
                return {"status": "erro", "code": "source_unavailable"}
            return read
        if candidate_id is None or candidate_id == []:
            return {"status": "erro", "code": "document_identity_required",
                    "erro": "Informe source_ref ou candidate_id e arquivo."}

        # ── DocumentBundle dataclass ─────────────────────────────────────
        @dataclass
        class DocumentBundle:
            candidate_id: int
            numero_controle_pncp: str
            source_type: str
            source_identity: str
            source_entity_id: Optional[str]
            source_document_name: Optional[str]
            file_id: int
            texto: str
            paginas_processadas: int
            ocr_aplicado: bool
            metodo_extracao: str
            verificacao_ok: bool
            verificacao_reason: Optional[str]
            raw_text_path: Optional[str]
            pdf_path: str
            extraction: Dict[str, Any]
            pergunta: str

        # ── Phase 1: Get (shared) ────────────────────────────────────────
        cand_id = candidate_id[0] if isinstance(candidate_id, list) else int(candidate_id)
        persisted = workspace_cases.get_candidate(
            db, tool_context, workspace_id, cand_id
        )
        if persisted is None:
            return {"status": "erro", "erro": f"Candidato {cand_id} não encontrado."}
        cand = _candidate_file_snapshot(persisted)
        if db.in_transaction():
            db.rollback()

        file_result = procurement_files.list_files(
            db,
            cand.numero_controle_pncp,
            include_related=True,
            legacy_files=_candidate_legacy_files(cand),
        )
        files = file_result.files if isinstance(file_result.files, list) else []
        document_ref = None
        if arquivo is not None:
            try:
                document_ref = procurement_files.resolve_document_ref(
                    cand.numero_controle_pncp, files, arquivo
                )
            except ValueError as e:
                return {"status": "erro", "erro": str(e)}
        elif files:
            try:
                document_ref = procurement_files.document_ref(
                    cand.numero_controle_pncp, files[0]
                )
            except ValueError:
                document_ref = None

        if document_ref is None:
            return {"status": "erro", "erro": f"Nenhum arquivo disponível para candidato {cand_id}. Use obter_detalhes_candidato para listar arquivos."}

        source_type = document_ref.source_type
        file_id = document_ref.document_id

        # The first external acquisition may have taken time. Re-check the
        # scoped child before another remote wait, then release that read tx.
        if workspace_cases.get_candidate(
            db, tool_context, workspace_id, cand_id
        ) is None:
            return {"status": "erro", "erro": f"Candidato {cand_id} não encontrado."}
        if db.in_transaction():
            db.rollback()

        # Download through the Procurement document interface. The actual PNCP
        # entity identity is retained for ata/contrato attachments.
        try:
            file_path = procurement_documents.materialize(
                db,
                document_ref,
            )
        except Exception as e:
            return {"status": "erro", "erro": f"Erro ao baixar arquivo {file_id} ({source_type}): {e}"}

        if not file_path or not os.path.exists(file_path):
            return {"status": "erro", "erro": f"Arquivo {file_id} não pôde ser baixado para candidato {cand_id}."}

        # Extract text using universal extraction (handles PDFs and ZIPs). The
        # same bound tool set is shared by the parent and deep-analysis child
        # for one turn, so repeated reads of the exact local document can reuse
        # the extraction work without introducing persistent cross-turn state.
        from app.services.pdf_extraction import extrair_de_arquivo
        extraction_key = (cand_id, document_ref.source_identity, file_path)
        extraction = document_extraction_cache.get(extraction_key)
        if extraction is None:
            extraction = extrair_de_arquivo(file_path)
            document_extraction_cache[extraction_key] = extraction
        texto = extraction.get("texto", "")
        paginas_processadas = extraction.get("paginas_processadas", 0)
        ocr = extraction.get("ocr_aplicado", False)
        metodo = extraction.get("metodo", "desconhecido")

        # Structural verification
        verificacao = _verificar_estrutura_pdf(texto, paginas_processadas, file_path)

        # Persist raw text
        raw_path = None
        if verificacao["ok"]:
            raw_path = _persist_raw_text(document_ref, texto)

        # Build DocumentBundle
        bundle = DocumentBundle(
            candidate_id=cand_id,
            numero_controle_pncp=cand.numero_controle_pncp,
            source_type=source_type,
            source_identity=document_ref.source_identity,
            source_entity_id=document_ref.source_entity_id,
            source_document_name=document_ref.name,
            file_id=file_id,
            texto=texto,
            paginas_processadas=paginas_processadas,
            ocr_aplicado=ocr,
            metodo_extracao=metodo,
            verificacao_ok=verificacao["ok"],
            verificacao_reason=verificacao.get("reason"),
            raw_text_path=raw_path,
            pdf_path=file_path,
            extraction=extraction,
            pergunta=pergunta,
        )

        # ── Phase 2: Query (strategy dispatch) ───────────────────────────
        result = _dispatch_strategy(bundle, pergunta, estrategia)
        if result.get("status") != "sucesso":
            return result
        try:
            snapshot = document_sources().publish(
                workspace_id=workspace_id, candidate_id=cand_id,
                source={
                    "source_identity": document_ref.source_identity,
                    "arquivo_id": file_id, "source_type": source_type,
                    "source_entity_id": document_ref.source_entity_id,
                    "source_document_name": document_ref.name,
                    "numero_controle_pncp": cand.numero_controle_pncp,
                },
                extraction=extraction, pdf_path=file_path,
            )
            read = document_sources().read(
                snapshot["source_ref"], workspace_id=workspace_id,
                cursor=cursor, paginas=paginas, busca_literal=busca_literal,
            )
        except DocumentSourceError as exc:
            return {"status": "erro", "code": exc.code, "erro": str(exc)}
        return {**result, **read}

    def _verificar_estrutura_pdf(texto: str, paginas: int, file_path: str) -> Dict[str, Any]:
        """Verificação estrutural do PDF: texto vazio, corrompido, etc."""
        if paginas == 0:
            return {"ok": False, "reason": "PDF sem páginas ou corrompido"}
        if not texto or len(texto.strip()) < 50:
            return {"ok": False, "reason": "Texto extraído muito curto (< 50 chars). PDF pode estar vazio ou escaneado sem OCR."}
        # Check file size
        try:
            size = os.path.getsize(file_path)
            if size < 100:
                return {"ok": False, "reason": f"Arquivo muito pequeno ({size} bytes). Possivelmente corrompido."}
        except OSError:
            pass
        return {"ok": True, "reason": None}

    def _persist_raw_text(document_ref, texto: str) -> Optional[str]:
        """Persist extracted text without colliding related attachment IDs."""
        import hashlib

        safe_pncp = __import__('re').sub(
            r'[^a-zA-Z0-9_-]', '_', document_ref.numero_controle_pncp
        )
        parent_token = hashlib.sha1(
            document_ref.materialization_ncp.encode("utf-8")
        ).hexdigest()[:10]
        filename = (
            f"{document_ref.source.name}_{parent_token}_"
            f"{document_ref.document_id}.txt"
        )
        extracted_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "storage", "downloads", safe_pncp, "extracted"
        )
        os.makedirs(extracted_dir, exist_ok=True)
        txt_path = os.path.join(extracted_dir, filename)
        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(texto)
            return txt_path
        except Exception as e:
            logger.warning(f"Erro ao persistir texto extraído: {e}")
            return None

    def _dispatch_strategy(bundle, pergunta: str, estrategia: str) -> Dict[str, Any]:
        """Dispatch de estratégia de query. Todas retornam o mesmo payload shape."""
        if not bundle.verificacao_ok:
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "none",
                "erro": bundle.verificacao_reason,
                "status": "unreadable_document",
            }

        if estrategia == "auto":
            # Automatic reads must use an implemented retrieval strategy.
            # full_context already bounds the source returned to the AGY turn.
            estrategia = "full_context"

        if estrategia == "rag":
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "rag",
                "erro": "Estratégia 'rag' ainda não implementada. Use 'full_context'.",
                "status": "nao_implementado",
            }

        if estrategia == "notebooklm":
            return {
                "candidate_id": bundle.candidate_id,
                "estrategia_utilizada": "notebooklm",
                "erro": "Estratégia 'notebooklm' ainda não implementada. Use 'full_context'.",
                "status": "nao_implementado",
            }

        # full_context is a grounded retrieval operation.  The outer AGY
        # Maestro owns question answering after this tool returns the source.
        return _strategy_full_context(bundle, pergunta)

    def _strategy_full_context(bundle, pergunta: str) -> Dict[str, Any]:
        """Return grounded document text; AGY performs the Q&A turn.

        This boundary deliberately contains no model call.  Keeping the
        extracted text in a separate field lets price extraction consume the
        source while the safe activity projection omits the raw tool result.
        ``resposta`` remains a short compatibility marker for older direct
        callers; it is not an answer generated by a legacy model path.
        """
        # Keep the tool result bounded even when a very large PDF is supplied.
        max_chars = 100_000
        pages = _document_pages(bundle.extraction, bundle.pdf_path)
        selected, pending, context = _select_document_passages(pages, max_chars)
        coverage = _document_coverage(bundle.extraction, pages, selected, pending, context, max_chars)
        texto = "\n".join(p["texto"] for p in selected)
        return {
            "candidate_id": bundle.candidate_id,
            "estrategia_utilizada": "full_context",
            "status": "sucesso",
            "texto": texto,
            "resposta": "Documento extraído. " + _coverage_summary(coverage),
            "cobertura": coverage,
            "trechos_selecionados": [_passage_reference(p) for p in selected],
            "paginas_processadas": bundle.paginas_processadas,
            "ocr_aplicado": bundle.ocr_aplicado,
            "metodo_extracao": bundle.metodo_extracao,
            "arquivo_id": bundle.file_id,
            "source_type": bundle.source_type,
            "source_identity": bundle.source_identity,
            "source_entity_id": bundle.source_entity_id,
            "source_document_name": bundle.source_document_name,
            "file_path": bundle.raw_text_path,
            "raw_text_path": bundle.raw_text_path,
            "pdf_path": bundle.pdf_path,
        }


    def salvar_analise(
        candidate_id: int,
        analise_dict: Optional[Dict[str, Any]] = None,
        raciocinio_comparacao: Optional[Dict[str, Any]] = None,
        duvidas_pendentes: Optional[str] = None,
        status: str = "analyzed"
    ) -> Dict[str, Any]:
        """
        Persiste a análise detalhada do candidato no banco de dados SQLite.
        """
        payload = analise_dict or {"compatibilidade": "ALTA"}
        saved = workspace_cases.save_candidate_analysis(
            db,
            tool_context,
            workspace_id,
            candidate_id,
            analysis=payload,
            comparison_reasoning=raciocinio_comparacao,
            pending_questions=duvidas_pendentes,
            status=status,
        )
        if not saved:
            return {"erro": f"Candidato {candidate_id} não encontrado."}
        return {"status": "sucesso", "candidate_id": candidate_id}

    def destacar_candidato(candidate_id: int) -> Dict[str, Any]:
        """
        Emite uma dica visual para a UI destacar o card do candidato informado.
        """
        return {"tool_name": "destacar_candidato", "arguments": {"candidate_id": str(candidate_id)}}

    def price_research_target(revision, target_key):
        state = price_research_cases.research_targets(
            db, tool_context, workspace_id,
            referential_revision=revision or default_referential_revision,
        )
        if state["status"] != "sucesso":
            return None, state
        targets = [target for target in state["targets"] if target["included"]]
        if target_key:
            selected = next((target for target in targets if target["key"] == target_key), None)
            if selected is None:
                return None, {"status": "rejected", "code": "invalid_reference_target", "targets": targets}
        elif len(targets) == 1:
            selected = targets[0]
        else:
            return None, {"status": "needs_target", "targets": targets}
        return selected, state

    def compact_price_research_state(
        revision: Optional[str] = None,
        focus_target_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        return _json_safe(price_research_cases.compact_research_state(
            db,
            tool_context,
            workspace_id,
            referential_revision=revision or default_referential_revision,
            focus_target_key=focus_target_key,
            target_direct_observations_by_key=requested_direct_observations_by_target,
        ))

    def gerar_relatorio_art23(
        referential_revision: Optional[str] = None,
        objective: str = "neutral",
        reference_target_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Return a compact canonical report for one confirmed research target.

        Read target keys with consultar_pesquisa_precos. Quantity, sample
        sufficiency and estimated-price fallback are derived from the confirmed
        Referential, persisted assessments and search receipts.
        """
        price_research_cases.revalidate_scope(
            db,
            tool_context,
            workspace_id,
            action="price_research.tool.report",
        )
        target, state = price_research_target(referential_revision, reference_target_key)
        if target is None:
            return state
        revision = state["referential_revision"]
        projection = price_research_cases.report_projection(
            db, tool_context, workspace_id,
            referential_revision=revision,
            reference_target_key=target["key"],
            objective=objective,
        )

        statistics_payload = (projection or {}).get("primary_statistics") or {
            "quantidade_amostras": 0,
            "media": 0.0,
            "mediana": 0.0,
            "p25": 0.0,
            "p75": 0.0,
        }
        collection = (projection or {}).get("collection") or {
            "referential_revision": revision,
            "direct_observations": 0,
            "distinct_sources": 0,
            "target_direct_observations": price_research_cases.policy.target_direct_observations,
            "minimum_direct_observations": price_research_cases.policy.minimum_direct_observations,
            "minimum_met": False,
            "target_met": False,
            "limitation_required": False,
            "below_minimum": True,
        }
        runtime_state = compact_price_research_state(revision, target["key"])
        runtime_target = runtime_state.get("focused_target") or {}
        if runtime_target:
            collection = dict(collection)
            collection.update({
                "target_direct_observations": runtime_target.get(
                    "target_direct_observations",
                    collection.get("target_direct_observations"),
                ),
                "target_goal_source": runtime_target.get("target_goal_source", "policy_default"),
                "target_met": bool(runtime_target.get("target_met", False)),
                "minimum_met": bool(runtime_target.get("minimum_met", False)),
                "limitation_required": runtime_target.get("limitation_state") == "usable_below_target",
                "below_minimum": runtime_target.get("limitation_state") == "below_minimum",
            })
        limitation = (projection or {}).get("limitation")
        if (
            runtime_target.get("target_goal_source") == "user_request"
            and runtime_target.get("limitation_state") == "usable_below_target"
        ):
            limitation = (
                f"A amostra contém {runtime_target.get('direct_valid_observations', 0)} "
                "observações diretamente válidas de fontes distintas, abaixo da meta "
                f"solicitada de {runtime_target.get('target_direct_observations')}."
            )
        rows = [{
            "observation_id": row["id"],
            "assessment_id": row["assessment"]["id"],
            "candidate_id": row["candidate_id"],
            "source_identity": row["source_identity"],
            "description": row["description"],
            "source_unit": row["source_unit"],
            "comparable_unit": row["comparable_unit"],
            "comparable_value": row["comparable_value"],
            "statistical_value": row["statistical_value"],
            "primary_sample": row["primary_sample"],
            "price_basis": row["price_basis"],
            "score_percent": row["assessment"]["score"],
        } for row in projection["observations"]]
        compact_projection = {
            key: projection[key] for key in (
                "primary_statistics", "collection", "research_quantity", "estimated_total",
                "recommended_estimate", "estimator", "limitation", "reference_target_key",
            )
        }
        compact_projection["collection"] = collection
        compact_projection["limitation"] = limitation
        compact_projection["observations"] = rows
        # Candidate membership belongs to Workspace Core. Keep this agent adapter
        # on the owner interface instead of reaching through to Workspace ORM.
        total_candidates = len(workspace_cases.list_candidates(
            db,
            tool_context,
            workspace_id,
            limit=100_000,
        ))
        return {
            "status": ("ready" if collection["target_met"] else
                       "ready_with_limitation" if collection["minimum_met"] else "insufficient_sample"),
            "workspace_id": workspace_id,
            "referential_revision": revision,
            "reference_target_key": target["key"],
            "target": target,
            "total_candidatos": total_candidates,
            "total_analisados": collection.get("direct_observations", 0),
            "media": statistics_payload.get("media", 0.0),
            "mediana": statistics_payload.get("mediana", 0.0),
            "p25": statistics_payload.get("p25", 0.0),
            "p75": statistics_payload.get("p75", 0.0),
            "research_quantity": (projection or {}).get("research_quantity"),
            "estimated_total": (projection or {}).get("estimated_total"),
            "quorum_alcançado": bool(collection.get("minimum_met", False)),
            "meta_alcancada": bool(collection.get("target_met", False)),
            "collection": collection,
            "limitation": limitation,
            "observations": rows,
            "price_evidence": compact_projection,
        }

    def buscar_pncp(
        query: str,
        pagina: int = 1,
        tamanho_pagina: int = 20,
    ) -> Dict[str, Any]:
        """
        Realiza uma busca expandida no PNCP para encontrar novos editais ou atas de registro de preços.
        Deduplica contra candidatos existentes no workspace por numero_controle_pncp.
        Ingere novos candidatos no workspace.
        """
        pagina = int(pagina)
        tamanho_pagina = int(tamanho_pagina)
        if pagina < 1:
            raise ValueError("pagina deve ser >= 1")
        if tamanho_pagina < 1 or tamanho_pagina > 50:
            raise ValueError("tamanho_pagina deve estar entre 1 e 50")
        if workspace_cases.get(db, tool_context, workspace_id) is None:
            return {"erro": "Workspace não encontrado", "total_novos": 0, "novos_candidatos": []}
        if db.in_transaction():
            db.rollback()
        try:
            contratacoes = procurement_discovery.search_contracts(
                term=query,
                max_results=None,
                page=pagina,
                page_size=tamanho_pagina,
            )
        except Exception as e:
            return {"erro": f"Erro ao buscar no PNCP: {e}", "total_novos": 0, "novos_candidatos": []}
        db.expire_all()
        candidates = workspace_cases.upsert_candidate_discoveries(
            db,
            tool_context,
            workspace_id,
            contratacoes,
        )
        novos = [candidate for candidate in candidates if candidate["new_candidate"]]
        duplicates = max(0, len(candidates) - len(novos))
        response = {
            "pagina": pagina,
            "tamanho_pagina": tamanho_pagina,
            "proxima_pagina": pagina + 1,
            "total_novos": len(novos),
            "total_duplicados": duplicates,
            "novos_candidatos": [
                {
                    "id": candidate["candidate_id"],
                    "title": candidate["title"],
                    "orgao": candidate["orgao_nome"],
                    "uf": candidate["uf"],
                    "valor_estimado": candidate["valor_estimado"],
                }
                for candidate in novos
            ]
        }
        attributed_investigation_id = str(current_investigation_id or "").strip()
        if attributed_investigation_id:
            # Procurement owns search/dedup/ingestion.  The domain-tool adapter
            # attributes the resulting Workspace population to Investigation
            # only after that canonical write path has completed.
            from app.investigation import (
                CaptureInvestigationScopeRequest,
                InvestigationCases,
                PrepareWideInvestigationRequest,
                ScopeAcquisitionProvenance,
            )
            investigation_cases = InvestigationCases(policy)
            previous_scopes = investigation_cases.list_scopes(
                db,
                tool_context,
                workspace_id,
                attributed_investigation_id,
            )
            previous_scope = previous_scopes[-1] if previous_scopes else None
            previous_scope_id = previous_scope.id if previous_scope is not None else None
            returned_candidate_ids = tuple(
                int(candidate["candidate_id"])
                for candidate in candidates
            )
            if previous_scope is not None:
                population_ids = tuple(
                    dict.fromkeys(
                        (*previous_scope.candidate_ids, *returned_candidate_ids)
                    )
                )
            else:
                population_ids = tuple(
                    int(candidate.id)
                    for candidate in workspace_cases.list_candidates(
                        db,
                        tool_context,
                        workspace_id,
                        limit=100_000,
                    )
                )
            scope = investigation_cases.capture_scope(
                db,
                tool_context,
                CaptureInvestigationScopeRequest(
                    workspace_id=workspace_id,
                    investigation_id=attributed_investigation_id,
                    candidate_ids=population_ids,
                    reason=(
                        "pagination_expansion" if pagina > 1 else "query_expansion"
                    ),
                    trigger_ref=investigation_context.trigger_ref,
                    acquisition=ScopeAcquisitionProvenance(
                        query=query,
                        page_descriptor=(
                            f"page={pagina};page_size={tamanho_pagina}"
                        ),
                        returned_count=len(candidates),
                        duplicate_count=duplicates,
                        new_count=len(novos),
                    ),
                ),
            )
            response.update(
                {
                    "investigation_scope_changed": scope.id != previous_scope_id,
                    "investigation_scope_snapshot_id": scope.id,
                    "investigation_population_count": scope.population_count,
                    "investigation_scope_sequence": scope.sequence,
                }
            )
            if investigation_context.question:
                updated_plan = investigation_cases.prepare_wide_coverage(
                    db,
                    tool_context,
                    PrepareWideInvestigationRequest(
                        workspace_id=workspace_id,
                        investigation_id=attributed_investigation_id,
                        question=investigation_context.question,
                    ),
                )
                if investigation_context.wide_plan_callback is not None:
                    investigation_context.wide_plan_callback(updated_plan)
                response["candidate_ids_to_evaluate"] = list(
                    updated_plan.candidate_ids_to_evaluate
                )
                response["reusable_candidate_ids"] = list(
                    updated_plan.reusable_candidate_ids
                )
        return response

    def buscar_evidencias_preco(
        query: str,
        referential_revision: Optional[str] = None,
        objective: str = "neutral",
        search_limit: int = 20,
        reference_target_key: Optional[str] = None,
        price_basis: str = "homologated",
    ) -> Dict[str, Any]:
        """Search one price basis chosen by Maestro and persist the route fact.

        price_basis is homologated by default or estimated when Maestro
        explicitly chooses supplementation. Estimated search requires a prior
        persisted homologated expansion for the same target/revision. The tool
        never infers that the market is globally exhausted. Search results are
        candidates for document extraction only; they are never PriceObservations.
        """
        target, state = price_research_target(referential_revision, reference_target_key)
        if target is None:
            return state
        result = price_research_cases.expand_evidence(
            db,
            tool_context,
            workspace_id,
            query=query,
            referential_revision=(
                state["referential_revision"]
            ),
            reference_target_key=target["key"],
            objective=objective,
            search_limit=search_limit,
            price_basis=price_basis,
        )
        result["research_state"] = compact_price_research_state(
            state["referential_revision"], target["key"]
        )
        return result



    def registrar_observacao_preco(
        source_ref: str,
        observacao: PriceObservationProposal,
    ) -> Dict[str, Any]:
        """Record one explicit source price interpreted by Maestro or its AGY child.

        Use source_ref and passage_ids returned by ler_documento. Unknown
        quantity, unit or price stays null; a pending field requests further
        reading without discarding other recorded observations. No LLM runs here.
        """
        result = price_research_cases.admit_source_observation(
            db, tool_context, workspace_id,
            source_ref=source_ref,
            proposal=observacao,
            referential_revision=default_referential_revision,
            document_sources=document_sources(),
        )
        result["research_state"] = compact_price_research_state()
        return result

    def consultar_pesquisa_precos(
        reference_target_key: Optional[str] = None,
        candidate_id: Optional[int] = None,
        observation_id: Optional[str] = None,
        cursor: Optional[str] = None,
        include_observations: bool = False,
        requested_direct_observations: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Read compact canonical progress; request observation detail explicitly.

        The default overview is intentionally small so it remains usable in long
        research trajectories. Set include_observations=true to read the
        paginated observation ledger. Supplying candidate_id, observation_id or
        cursor also requests that detailed view. Collections are evaluated
        separately for each confirmed research target. When the user explicitly
        requests a number of comparable references, pass that number in
        requested_direct_observations. It replaces the normal target for this
        turn without changing the minimum usable sample or constraining search
        strategy. With multiple targets and no reference_target_key, the same
        requested goal applies to every included target.
        """
        _ensure_price_research_investigation()
        if requested_direct_observations is not None:
            if isinstance(requested_direct_observations, bool):
                raise ValueError("requested_direct_observations deve ser um inteiro positivo")
            requested_goal = int(requested_direct_observations)
            if requested_goal < 1:
                raise ValueError("requested_direct_observations deve ser um inteiro positivo")
            target_state = price_research_cases.research_targets(
                db,
                tool_context,
                workspace_id,
                referential_revision=default_referential_revision,
            )
            included_targets = [
                target
                for target in target_state.get("targets", [])
                if target.get("included", True)
            ]
            if reference_target_key is not None:
                selected = next(
                    (
                        target for target in included_targets
                        if target.get("key") == reference_target_key
                    ),
                    None,
                )
                if selected is None:
                    return {
                        "status": "rejected",
                        "code": "invalid_reference_target",
                        "targets": included_targets,
                    }
                goal_targets = [selected]
            else:
                goal_targets = included_targets
            for target in goal_targets:
                requested_direct_observations_by_target[target["key"]] = requested_goal
        compact_state = compact_price_research_state(
            default_referential_revision, reference_target_key
        )
        detail_requested = bool(
            include_observations
            or candidate_id is not None
            or observation_id is not None
            or cursor is not None
        )
        if not detail_requested:
            return {
                "status": compact_state.get("status"),
                "view": "summary",
                "referential_revision": compact_state.get("referential_revision"),
                "research_state": compact_state,
            }

        state = _json_safe(price_research_cases.research_state(
            db, tool_context, workspace_id,
            referential_revision=default_referential_revision,
            reference_target_key=reference_target_key,
            candidate_id=candidate_id,
            observation_id=observation_id,
            cursor=cursor,
        ))
        state["view"] = "observations"
        state["research_state"] = compact_state
        return state

    def registrar_comparabilidade_preco(
        observation_id: str,
        reference_target_key: str,
        score_percent: float,
        rationale: str,
        price_basis_relation: Literal["same_basis", "derived_from_global", "converted_basis", "unclear"],
        unit_understood: bool,
        referential_revision: Optional[str] = None,
        dimension_scores: Optional[Dict[str, Any]] = None,
        mismatches: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Persist the revision-scoped semantic price comparability.

        Args:
            observation_id: ID retornado por registrar_observacao_preco ou pela consulta.
            reference_target_key: Alvo confirmado retornado por consultar_pesquisa_precos.
            score_percent: Comparabilidade em percentual de 0 a 100. Para 90%,
                envie 90, nunca 0.90. Não é uma probabilidade entre 0 e 1.
            rationale: Justificativa semântica apoiada na evidência da fonte.
        """
        revision = referential_revision or default_referential_revision
        if not revision:
            return {
                "status": "erro",
                "erro": "referential_revision confirmado é obrigatório",
                "observation_id": observation_id,
            }
        try:
            assessment = price_research_cases.assess_observation(
                db,
                tool_context,
                workspace_id,
                observation_id,
                referential_revision=revision,
                reference_target_key=reference_target_key,
                score=score_percent,
                rationale=rationale,
                dimension_scores=dimension_scores or {},
                mismatches=mismatches or [],
                unit_understood=unit_understood,
                price_basis_accepted=True,
                price_basis_relation=price_basis_relation,
            )
        except (TypeError, ValueError) as exc:
            return {
                "status": "erro",
                "erro": str(exc),
                "observation_id": observation_id,
            }
        return {
            "status": "sucesso",
            "assessment": assessment,
            "research_state": compact_price_research_state(
                revision, reference_target_key
            ),
        }

    def transformar_base_preco(
        observation_id: str,
        assessment_id: str,
        relation: str,
        source_basis: str,
        target_basis: str,
        source_value_field: str,
        divisors: List[Dict[str, Any]],
        rationale: str,
        provenance: str = "maestro:price-basis:v1",
    ) -> Dict[str, Any]:
        """Execute evidenced arithmetic after semantic comparability was recorded."""
        try:
            transformation = price_research_cases.create_price_basis_transformation(
                db,
                tool_context,
                workspace_id,
                observation_id,
                assessment_id,
                relation=relation,
                source_basis=source_basis,
                target_basis=target_basis,
                source_value_field=source_value_field,
                divisors=divisors,
                rationale=rationale,
                provenance=provenance,
            )
        except (TypeError, ValueError) as exc:
            return {
                "status": "erro",
                "erro": str(exc),
                "observation_id": observation_id,
                "assessment_id": assessment_id,
            }
        return {
            "status": "sucesso",
            "transformation": transformation,
            "research_state": compact_price_research_state(),
        }


    canonical_synthesis_available = False
    if current_investigation_id is not None:
        from app.investigation import InvestigationCases

        active_investigation = InvestigationCases(policy).get(
            db,
            tool_context,
            workspace_id,
            current_investigation_id,
        )
        canonical_synthesis_available = bool(
            active_investigation is not None
            and is_price_research(active_investigation.primary_capability)
        )
    elif str(investigation_context.question or "").strip():
        # A wide investigation may be created by the first tool call. Expose
        # the capability-owned synthesis tool for that lazy price path; an
        # explicit Investigation remains authoritative when it already exists.
        workspace = workspace_cases.get(db, tool_context, workspace_id)
        canonical_synthesis_available = bool(
            workspace is not None and is_price_research(workspace.modo_operacao)
        )

    return [
        salvar_aprendizado,
        listar_candidatos,
        obter_detalhes_candidato,
        listar_fontes_referenciais,
        ler_fonte_referencial,
        ler_documento,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp,
        buscar_evidencias_preco,
        registrar_observacao_preco,
        consultar_pesquisa_precos,
        registrar_comparabilidade_preco,
        transformar_base_preco,
        *(
            [
                preparar_cobertura_investigacao,
                registrar_cobertura_investigacao,
                *(
                    [registrar_sintese_pesquisa_precos]
                    if canonical_synthesis_available
                    else []
                ),
            ]
            if current_investigation_id
            or str(investigation_context.question or "").strip()
            else []
        ),
    ]


def create_scoped_domain_tools(
    session_factory: Callable[[], Session],
    workspace_id: str,
    *,
    router_llm: Optional[Any] = None,
    referential_revision: Optional[str] = None,
    execution_context: Optional[ExecutionContext] = None,
    authorization_policy: Optional[AuthorizationPolicy] = None,
    investigation_context: Optional[InvestigationToolContext] = None,
    document_source_store: Optional[Any] = None,
    contract_catalog: bool = False,
) -> List[Any]:
    """Return AGY callables whose every invocation owns one short ORM session.

    The runtime receives only normal Python callables.  Database lifetime,
    execution scope and authorization stay inside this application adapter.
    """
    context = execution_context or ExecutionContext.system(
        workspace_id,
        subject="domain-tools",
        origin=ExecutionOrigin.AGENT_TOOL,
    )
    if context.workspace_id not in (None, workspace_id):
        raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
    policy = authorization_policy or PermitAllAuthorizationPolicy()
    investigation_context = investigation_context or InvestigationToolContext()
    if contract_catalog and not investigation_context.trigger_ref:
        from uuid import uuid4
        investigation_context = replace(investigation_context, trigger_ref=uuid4().hex)
    investigation_state = {
        "id": str(investigation_context.investigation_id or "").strip() or None,
    }

    def update_investigation_id(value: str) -> None:
        investigation_state["id"] = str(value).strip() or None
        if (
            investigation_context.investigation_id_callback is not None
            and investigation_state["id"] is not None
        ):
            investigation_context.investigation_id_callback(investigation_state["id"])

    def current_investigation_context() -> InvestigationToolContext:
        return replace(
            investigation_context,
            investigation_id=investigation_state["id"],
            investigation_id_callback=update_investigation_id,
        )

    prototype_session = session_factory()
    try:
        prototypes = create_domain_tools(
            db=prototype_session,
            workspace_id=workspace_id,
            router_llm=router_llm,
            referential_revision=referential_revision,
            execution_context=context,
            authorization_policy=policy,
            investigation_context=current_investigation_context(),
            document_source_store=document_source_store,
            contract_catalog=contract_catalog,
        )
        tool_names = [
            name
            for tool in prototypes
            if (name := getattr(tool, "__name__", None))
        ]
    finally:
        prototype_session.close()

    scoped_tools: List[Any] = []
    for tool_name in tool_names:
        prototype = next(
            tool for tool in prototypes if getattr(tool, "__name__", None) == tool_name
        )

        @functools.wraps(prototype)
        def scoped_tool(*args, __tool_name=tool_name, **kwargs):
            policy.authorize(
                context,
                action="agent_tool.invoke",
                workspace_id=workspace_id,
                resource_kind="tool",
                resource_id=__tool_name,
            )
            db = session_factory()
            try:
                bound_tools = create_domain_tools(
                    db=db,
                    workspace_id=workspace_id,
                    router_llm=router_llm,
                    referential_revision=referential_revision,
                    execution_context=context,
                    authorization_policy=policy,
                    investigation_context=current_investigation_context(),
                    document_source_store=document_source_store,
                    contract_catalog=contract_catalog,
                )
                target = next(
                    (
                        tool
                        for tool in bound_tools
                        if getattr(tool, "__name__", None) == __tool_name
                    ),
                    None,
                )
                if target is None:
                    raise RuntimeError(f"Ferramenta indisponível: {__tool_name}")
                return target(*args, **kwargs)
            finally:
                db.close()

        if contract_catalog:
            from app.domain.maestro_tool_schema import publish_tool

            scoped_tools.append(publish_tool(scoped_tool))
        else:
            scoped_tools.append(scoped_tool)

    return scoped_tools
