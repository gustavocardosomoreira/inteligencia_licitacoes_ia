import os
import functools
import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import List, Dict, Any, Optional, Union, Callable, TYPE_CHECKING, TypedDict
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


def _normalize_brazilian_number(value: Any) -> Any:
    """Convert Brazilian decimal strings emitted by LLM JSON to numbers."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})*,\d+", text) or re.fullmatch(
        r"[+-]?\d+,\d+", text
    ):
        return float(text.replace(".", "").replace(",", "."))
    return value


def _document_pages(extraction: Dict[str, Any], pdf_path: str) -> List[Dict[str, Any]]:
    # Legacy/OCR/archive extractors may have text without a page map. Keep it;
    # an unknown page is a provenance limitation, not a reason to omit a source.
    pages = extraction.get("paginas") or [{"texto": extraction.get("texto", "")}]
    return [
        {**page, "pagina": page.get("pagina"), "pdf_path": pdf_path}
        for page in pages
    ]


def _select_document_passages(
    pages: List[Dict[str, Any]], max_chars: int, *, prefer_prices: bool = False,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Bound source plus citation labels; never split lines or infer absence.

    Normal pages stay intact. Oversized pages/legacy flat text are split on
    line boundaries with their opening header repeated as separate context.
    Currency signals only prioritize inclusion; all other passages remain
    eligible and any unselected passage is returned as pending work.
    """
    passages = []
    for page in pages:
        lines = page["texto"].splitlines(keepends=True)
        start = offset = 0
        while start < len(lines):
            end, length = start, 0
            while end < len(lines):
                if end > start and length + len(lines[end]) > 6_000:
                    break
                length += len(lines[end])
                end += 1
            text = "".join(lines[start:end])
            passages.append({
                **page, "texto": text, "char_offset": offset,
                "char_end": offset + length, "linha_inicio": start + 1, "linha_fim": end,
                "cabecalho": "".join(lines[:min(start, 8)]) if start else "",
            })
            start, offset = end, offset + length

    order = list(range(len(passages)))
    if prefer_prices:
        order.sort(key=lambda i: not bool(re.search(r"R\$|\d[\d.]*,\d{2}\b", passages[i]["texto"])))
    selected, remaining = {}, max_chars
    for i in order:
        passage = passages[i]
        header = passage["cabecalho"]
        rendered = (
            f"Arquivo: {passage['pdf_path']} | Página: {passage['pagina'] or 'desconhecida'} "
            f"| Linhas: {passage['linha_inicio']}-{passage['linha_fim']}\n"
            + (f"Cabeçalho da fonte:\n{header}\nTrecho:\n" if header else "")
            + passage["texto"]
        )
        cost = len(rendered) + (2 if selected else 0)
        if cost <= remaining:
            selected[i] = rendered
            remaining -= cost
    indices = sorted(selected)
    return (
        [passages[i] for i in indices],
        [passage for i, passage in enumerate(passages) if i not in selected],
        "\n\n".join(selected[i] for i in indices),
    )


def _passage_reference(passage: Dict[str, Any]) -> Dict[str, Any]:
    return {key: passage[key] for key in (
        "pdf_path", "pagina", "char_offset", "char_end", "linha_inicio", "linha_fim",
    )}


def _document_coverage(extraction, pages, selected, pending, context, budget):
    total = extraction.get("paginas_total")
    processed = extraction.get("paginas_processadas", 0)
    page_metadata = bool(pages) and all(page["pagina"] is not None for page in pages)
    empty_pages = [page["pagina"] for page in pages if not page["texto"].strip()]
    unextracted = ([processed + 1, total] if processed < total else []) if total is not None else None
    return {
        "paginas_total": total,
        "paginas_processadas": processed,
        "limite_paginas": extraction.get("limite_paginas"),
        "paginas_incluidas": sorted({p["pagina"] for p in selected if p["pagina"] is not None}),
        "paginas_nao_extraidas": unextracted,
        "paginas_sem_texto": empty_pages,
        "metadados_pagina_completos": page_metadata,
        "limite_caracteres": budget,
        "caracteres_contexto": len(context),  # Includes citation labels and repeated headers.
        "caracteres_disponiveis": sum(len(page["texto"]) for page in pages),
        "corte_contexto": bool(pending),
        "trechos_pendentes": [_passage_reference(p) for p in pending],
        "completa": bool(
            total is not None and processed == total and page_metadata
            and not pending and not empty_pages
            and extraction.get("metodo") != "pdfplumber_parcial"
        ),
    }


def _coverage_summary(coverage: Dict[str, Any]) -> str:
    if coverage["completa"]:
        return "Cobertura textual completa da fonte extraída; conclusões limitadas a essa fonte."
    return (
        "Cobertura parcial: "
        f"{coverage['paginas_processadas']}/{coverage['paginas_total'] or 'total desconhecido'} páginas extraídas; "
        f"{len(coverage['trechos_pendentes'])} trechos pendentes por orçamento de contexto. "
        "Consultar cobertura para páginas não extraídas, sem texto ou sem metadados. "
        "O resultado não permite concluir ausência documental ou de preços."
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
from app.services.price_evidence_service import PriceEvidenceService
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
) -> List[Any]:
    """
    Factory that returns domain tools bound to a specific database session and workspace_id.
    Fulfills the canonical D2 specification.
    """
    # The model is owned by the AGY turn runtime and injected here.  Domain
    # tools must never construct a provider router (which would create a
    # second, non-durable orchestration path).  Direct callers that need
    # model-backed extraction/comparison receive a clear result when no model
    # is provided.
    llm = router_llm
    ingestion_svc = IngestionService(db_session=db)
    procurement_files = ProcurementFileService()
    procurement_documents = ProcurementDocumentService()
    price_evidence_svc = PriceEvidenceService()
    decision_svc = CandidateDecisionService()
    from app.services.scheduler import wake_after_candidate_commit

    workspace_core_svc = WorkspaceCoreService(
        ingestion_service=ingestion_svc,
        decision_service=decision_svc,
        candidate_commit_notifier=wake_after_candidate_commit,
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
    document_extraction_cache: Dict[tuple[int, str, str], Dict[str, Any]] = {}
    investigation_context = investigation_context or InvestigationToolContext()
    current_investigation_id = str(investigation_context.investigation_id or "").strip() or None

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
        """Bind cross-candidate work to one immutable scope before broad analysis.

        ``reavaliacoes`` maps an already-covered candidate id to one explicit
        reason: ``different_question``, ``evidence_changed``, ``freshness`` or
        ``referential_revision``. New candidates need no revisit reason and are
        always evaluated before justified old-candidate revisits.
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
            "batch_before_selective_deepening": plan.batch_before_selective_deepening,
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
        achados: List[Dict[str, Any]],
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
        for item in achados:
            if not isinstance(item, dict):
                raise ValueError("Cada achado deve ser um objeto")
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
        exclude_descartados: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Lista candidatos com as cinco dimensões de decisão independentes.

        If callers explicitly request an exclusion, only the reversible
        canonical user disposition is filtered.
        """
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
        return result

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


    def ler_documento(
        candidate_id: Union[int, List[int]],
        pergunta: str,
        arquivo: Optional[Union[str, int]] = None,
        estrategia: str = "auto"
    ) -> Dict[str, Any]:
        """
        Realiza Q&A qualitativa sobre os documentos do candidato.

        Pipeline de duas fases:
        - Fase 1 (Get): parse file ID → resolver candidato → download PDF →
          extrair texto → verificar estrutura → persistir → construir DocumentBundle
        - Fase 2 (Query): dispatch de estratégia → retornar payload padronizado

        Estratégias: "auto", "full_context", "rag" (futuro), "notebooklm" (futuro).
        """
        import os
        from dataclasses import dataclass, asdict
        from app.services.pdf_extraction import extrair_texto_pdf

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
            include_related=bool(cand.tem_resultado),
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
        paginas = extraction.get("paginas_processadas", 0)
        ocr = extraction.get("ocr_aplicado", False)
        metodo = extraction.get("metodo", "desconhecido")

        # Structural verification
        verificacao = _verificar_estrutura_pdf(texto, paginas, file_path)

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
            paginas_processadas=paginas,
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
        return _dispatch_strategy(bundle, pergunta, estrategia)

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

    def gerar_relatorio_art23(
        referential_revision: Optional[str] = None,
        homologated_search_exhausted: bool = False,
        objective: str = "neutral",
        research_quantity: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Project the Art. 23 report from revisioned PriceObservations only.

        This compatibility wrapper is retained for callers that still import
        the historical tool name, but it no longer treats candidate cards or
        legacy estimated fields as report evidence.  The canonical HTTP
        report endpoints use the same Price Research projection.
        """
        price_research_cases.revalidate_scope(
            db,
            tool_context,
            workspace_id,
            action="price_research.tool.report",
        )
        candidates = workspace_cases.list_candidates(
            db,
            tool_context,
            workspace_id,
            limit=100_000,
            offset=0,
        )
        revision = referential_revision or price_research_cases.latest_referential_revision(
            db, tool_context, workspace_id
        )
        projection = None
        if revision:
            projection = price_research_cases.report_projection(
                db,
                tool_context,
                workspace_id,
                referential_revision=revision,
                homologated_search_exhausted=homologated_search_exhausted,
                objective=objective,
                research_quantity=research_quantity,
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
        return {
            "workspace_id": workspace_id,
            "referential_revision": revision,
            "total_candidatos": len(candidates),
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
            "price_evidence": projection,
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
    ) -> Dict[str, Any]:
        """Expand price research in an auditable homologated-first order.

        The tool computes fallback eligibility from the bounded homologated
        search itself.  Callers cannot skip that phase by passing an
        ``homologated_search_exhausted`` flag.  Search results are candidates
        for document extraction only; they are never PriceObservations.
        """
        return price_research_cases.expand_evidence(
            db,
            tool_context,
            workspace_id,
            query=query,
            referential_revision=(
                referential_revision or default_referential_revision
            ),
            objective=objective,
            search_limit=search_limit,
        )

    def _extract_price_table_deep(
        candidate_id: int,
        arquivo: Optional[Union[str, int]] = None,
        criterios_atuais: Optional[Dict[str, Any]] = None,
        contexto_maestro: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Extrai itens e preços de um documento de licitação usando estruturação avançada
        e verificação rigorosa contra alucinação.
        """
        from app.domain.verification import _verificar_evidencia, ItemExtraido

        # 1. Obter texto via ler_documento
        resultado_leitura = ler_documento(
            candidate_id=candidate_id,
            pergunta="Ler documento para extração de preços",
            arquivo=arquivo,
            estrategia="full_context"
        )
        
        if resultado_leitura.get("status") != "sucesso":
            return resultado_leitura
            
        extraction_key = (
            candidate_id,
            resultado_leitura.get("source_identity"),
            resultado_leitura.get("pdf_path"),
        )
        extraction = document_extraction_cache.get(extraction_key, resultado_leitura)
        texto_pdf = extraction.get("texto", "")
        if not texto_pdf:
            return {"status": "erro", "erro": "Documento não possui texto extraível."}
        if llm is None:
            return {
                "status": "erro",
                "erro": "A extração estruturada deve ser executada dentro do runtime AGY.",
            }

        # The document snapshot is now in memory. Do not retain an ORM
        # transaction while waiting for model inference.
        if db.in_transaction():
            db.rollback()
            
        pages = _document_pages(extraction, resultado_leitura.get("pdf_path", ""))
        selected, pending, source_context = _select_document_passages(pages, 15_000, prefer_prices=True)
        coverage = _document_coverage(extraction, pages, selected, pending, source_context, 15_000)
        coverage_summary = _coverage_summary(coverage)

        # 2. Extração via LLM com schema enforcing
        prompt = (
            "Extraia a tabela de preços do documento abaixo. Para cada item, forneça a descrição exata, "
            "quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao (Por Item ou Por Lote) e "
            "uma evidence_quote com a citação exata do documento que comprova os valores.\n"
            "evidence_quote deve conter somente texto literal da fonte, sem Markdown, rótulos de página ou caminho. "
            "A página e o arquivo serão associados programaticamente à citação.\n"
            "Se não encontrar preços nos trechos fornecidos, retorne itens: []; não conclua ausência no documento.\n"
            "ATENÇÃO: If a price is ambiguous or partially stated, mark as 'uncertain' and cite exact text.\n\n"
            + coverage_summary + "\nOrçamento de fonte: 15000 caracteres, incluindo rótulos.\n\n"
            + "Documento:\n" + source_context
        )
        
        from pydantic import BaseModel
        class ItensList(BaseModel):
            resumo_contextual: str
            itens: List[ItemExtraido]
            
        max_attempts = 2
        itens_finais = []
        todos_falharam = True
        
        for attempt in range(max_attempts):
            itens_extraidos = []
            try:
                # Enforce schema using with_structured_output
                llm_with_tools = llm.with_structured_output(ItensList)
                resultado = llm_with_tools.invoke([
                    {"role": "system", "content": "Você é um assistente especializado em extração de preços de editais. Siga estritamente o schema solicitado."},
                    {"role": "user", "content": prompt}
                ])
                itens_extraidos = [i.model_dump() for i in resultado.itens]
            except Exception as e:
                logger.warning(f"Falha no with_structured_output: {e}. Fazendo fallback para raw JSON.")
                # Tentativa via LLM com parse fallback
                resposta = llm.invoke([
                    {"role": "system", "content": "Você é um assistente especializado em extração de preços de editais. Retorne um JSON estrito com uma lista 'itens' contendo: descricao, quantidade, unidade, valor_unitario, valor_total, modo_adjudicacao, e evidence_quote."},
                    {"role": "user", "content": prompt}
                ])
                
                texto_resp = resposta.content
                
                try:
                    if "```json" in texto_resp:
                        texto_resp = texto_resp.split("```json")[1].split("```")[0].strip()
                    elif "```" in texto_resp:
                        texto_resp = texto_resp.split("```")[1].split("```")[0].strip()
                    
                    parsed_json = json.loads(texto_resp)
                    itens_extraidos = parsed_json.get("itens", [])

                    for item in itens_extraidos:
                        if not isinstance(item, dict):
                            continue
                        for field in ("quantidade", "valor_unitario", "valor_total"):
                            item[field] = _normalize_brazilian_number(item.get(field))
                    
                    # Enforce schema on fallback
                    itens_validados = ItensList(
                        resumo_contextual=parsed_json.get("resumo_contextual", ""),
                        itens=itens_extraidos,
                    )
                    itens_extraidos = [i.model_dump() for i in itens_validados.itens]
                except Exception as ex:
                    logger.warning(f"Falha ao parsear JSON fallback da extração: {ex}")
                    if attempt == max_attempts - 1:
                        return {"status": "erro", "erro": "Falha na extração estruturada pelo LLM"}
                    continue
                
            # 3. Verificação de Evidências
            quotes = [i.get("evidence_quote", "") for i in itens_extraidos]
            page_text = {
                page["pagina"]: page["texto"]
                for page in pages
                if page.get("pagina") is not None
            }
            verificacoes = _verificar_evidencia(quotes, page_text or texto_pdf)
            
            itens_finais = []
            algum_passou = False
            
            for i, item_raw in enumerate(itens_extraidos):
                verificacao = verificacoes[i] if i < len(verificacoes) else None
                is_verified = bool(verificacao and verificacao.verified)
                pagina = verificacao.pagina if is_verified else None
                source_page = next(
                    (page for page in pages if page.get("pagina") == pagina),
                    None,
                )
                
                if is_verified:
                    algum_passou = True
                    
                item_obj = ItemExtraido(
                    descricao=item_raw.get("descricao", ""),
                    quantidade=float(item_raw.get("quantidade", 1.0) or 1.0),
                    unidade=item_raw.get("unidade", "UN"),
                    valor_unitario=float(item_raw.get("valor_unitario", 0.0) or 0.0),
                    valor_total=float(item_raw.get("valor_total", 0.0) or 0.0),
                    modo_adjudicacao=item_raw.get("modo_adjudicacao", "Por Item"),
                    item_key=item_raw.get("item_key"),
                    evidence_quote=item_raw.get("evidence_quote", ""),
                    verificado=is_verified,
                    pagina=pagina,
                    pdf_path=resultado_leitura.get("file_path")
                )
                itens_finais.append({
                    **item_obj.model_dump(),
                    "pdf_path": (
                        source_page["pdf_path"]
                        if is_verified and source_page is not None
                        else resultado_leitura.get("pdf_path") if is_verified else None
                    ),
                })
            
            # Se a verificação falhar, tenta novamente com prompt mais estrito
            if not algum_passou and itens_finais and attempt < max_attempts - 1:
                logger.info("Evidências falharam. Tentando extração com prompt estrito.")
                prompt += "\n\nATENÇÃO: A extração anterior falhou pois as evidence_quotes inventaram texto. Copie as aspas exatas (ipsis litteris) do documento."
                continue
            else:
                todos_falharam = not algum_passou
                break
            
        summary = f"Encontrados {len(itens_finais)} itens nos trechos fornecidos. {coverage_summary}"
        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "itens": itens_finais,
            "resumo_contextual": summary,
            "cobertura": coverage,
            "trechos_selecionados": [_passage_reference(p) for p in selected],
            "todos_verificados": not todos_falharam,
            "_source": resultado_leitura,
        }

    def extrair_tabela_de_precos(
        candidate_id: int,
        arquivo: Optional[Union[str, int]] = None,
        criterios_atuais: Optional[Dict[str, Any]] = None,
        contexto_maestro: Optional[str] = None,
        price_basis: Optional[str] = None,
        referential_revision: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run the existing deep extractor behind the scoped Price Research case."""
        return price_research_cases.extract_price_table(
            db,
            tool_context,
            workspace_id,
            candidate_id,
            extractor=lambda: _extract_price_table_deep(
                candidate_id,
                arquivo=arquivo,
                criterios_atuais=criterios_atuais,
                contexto_maestro=contexto_maestro,
            ),
            arquivo=arquivo,
            price_basis=price_basis,
            referential_revision=(
                referential_revision or default_referential_revision
            ),
        )

    def registrar_comparabilidade_preco(
        observation_id: str,
        score: float,
        rationale: str,
        price_basis_relation: str = "same_basis",
        referential_revision: Optional[str] = None,
        dimension_scores: Optional[Dict[str, Any]] = None,
        mismatches: Optional[List[str]] = None,
        evidence_satisfied: Optional[bool] = None,
        unit_understood: bool = True,
        price_basis_accepted: bool = True,
    ) -> Dict[str, Any]:
        """Persist the LLM's revision-scoped semantic price comparability."""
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
                score=score,
                rationale=rationale,
                dimension_scores=dimension_scores or {},
                mismatches=mismatches or [],
                evidence_satisfied=evidence_satisfied,
                unit_understood=unit_understood,
                price_basis_accepted=price_basis_accepted,
                price_basis_relation=price_basis_relation,
            )
        except (TypeError, ValueError) as exc:
            return {
                "status": "erro",
                "erro": str(exc),
                "observation_id": observation_id,
            }
        return {"status": "sucesso", "assessment": assessment}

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
        return {"status": "sucesso", "transformation": transformation}

    def comparar_candidato(
        candidate_id: int,
        criterios_atuais: Optional[Union[Dict[str, Any], List[Dict[str, Any]], str]] = None,
        contexto_maestro: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Compara os dados extraídos de um candidato com os requisitos do usuário.
        Retorna um score de compatibilidade e a lista usable_item_filter.
        """
        import json
        
        # 1. Snapshot local comparison inputs through the scoped Workspace case.
        snapshot = workspace_cases.candidate_comparison_snapshot(
            db, tool_context, workspace_id, candidate_id
        )
        if snapshot is None:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        dados_extraidos = ""
        raw_extractions = snapshot.get("extractions_json")
        if raw_extractions:
            try:
                extracoes = json.loads(raw_extractions) if isinstance(raw_extractions, str) else raw_extractions
                if isinstance(extracoes, list):
                    dados_extraidos = "\n".join(str(item) for item in extracoes)
                elif isinstance(extracoes, dict):
                    dados_extraidos = json.dumps(extracoes, ensure_ascii=False, indent=2)
                else:
                    dados_extraidos = str(extracoes)
            except (json.JSONDecodeError, TypeError):
                dados_extraidos = ""

        # 2. Strict cache check
        if not dados_extraidos or len(dados_extraidos.strip()) < 10:
            return {
                "status": "erro",
                "erro": "Nenhuma extração encontrada. O orquestrador deve chamar extrair_tabela_de_precos primeiro."
            }

        # 3. Get workspace criteria if not provided
        criterios = criterios_atuais
        if not criterios:
            raw_criteria = snapshot.get("criteria_json")
            if raw_criteria:
                try:
                    criterios = json.loads(raw_criteria) if isinstance(raw_criteria, str) else raw_criteria
                except (json.JSONDecodeError, TypeError):
                    criterios = {}
            else:
                criterios = {}

        # 4. Build comparison prompt
        is_transient = criterios_atuais is not None
        dirigido_flag = criterios.get("dirigido", False) if isinstance(criterios, dict) else False
        
        tipo_objeto = criterios.get("tipo_objeto", "Bem") if isinstance(criterios, dict) else "Bem"
        
        prompt_parts = [
            "Você é um avaliador de licitações avaliando a similaridade de um candidato com a especificação original.",
        ]
        if tipo_objeto == "Serviço":
            prompt_parts.append("AVALIE ITEM A ITEM rigorosamente (Chain of Thought) focando em escopo e SLAs.")
        elif tipo_objeto == "Contratação Integrada":
            prompt_parts.append("AVALIE O CONJUNTO COMO UM TODO (Chain of Thought) para Contratação Integrada, focando no resultado global.")
        else:
            prompt_parts.append("AVALIE ITEM A ITEM (Chain of Thought) antes de dar o score final.")

        prompt_parts.append("ATENÇÃO: NÃO homogeneize estruturas de preço automaticamente. Se as unidades ou embalagens diferirem (Ex: Locação Mensal vs Aquisição Definitiva), atribua um score de similaridade menor e documente a discrepância.")
        
        
        if dirigido_flag:
            prompt_parts.append("AVISO: Esta é uma licitação 'dirigida'. Não penalize o candidato por baixa disponibilidade ou exclusividade de fornecimento.")
            
        if contexto_maestro:
            prompt_parts.append(f"Contexto do Maestro: {contexto_maestro}\n")
            
        prompt_parts.append("## EXTRAÇÕES DO CANDIDATO")
        prompt_parts.append(dados_extraidos[:15000])  # Truncate for LLM context
        
        prompt_parts.append("\n## ESPECIFICAÇÃO / CRITÉRIOS ALVO")
        if isinstance(criterios, dict):
            prompt_parts.append(json.dumps(criterios, indent=2, ensure_ascii=False))
        else:
            prompt_parts.append(str(criterios))
            
        prompt_parts.append("\nRetorne um JSON OBRIGATÓRIO com o seguinte formato:")
        prompt_parts.append('{"analise_item_a_item": "...", "score": 0 a 100, "usable_item_filter": ["Item 1 -> VALID", "Item 2 -> INVALID"], "justificativa": "..."}')

        prompt = "\n".join(prompt_parts)

        if llm is None:
            return {
                "status": "erro",
                "erro": "A comparação deve ser executada dentro do runtime AGY.",
                "candidate_id": candidate_id,
            }

        # The local snapshot is complete. Do not retain a transaction while
        # waiting for model inference; writes revalidate the scoped child below.
        if db.in_transaction():
            db.rollback()

        parsed = None
        for attempt in range(2):
            try:
                resposta = llm.invoke([{"role": "user", "content": prompt}])
                texto = resposta.content
                
                if "```json" in texto:
                    texto = texto.split("```json")[1].split("```")[0].strip()
                elif "```" in texto:
                    texto = texto.split("```")[1].split("```")[0].strip()

                parsed = json.loads(texto)
                break
            except Exception as e:
                logger.warning(f"Erro ao parsear resposta de comparar_candidato (tentativa {attempt+1}): {e}")
                if attempt == 1:
                    return {
                        "status": "erro",
                        "erro": "Erro no parser do LLM.",
                        "candidate_id": candidate_id
                    }

        score = min(100, max(0, parsed.get("score", 50)))
        
        # 5. Save to analisar_profunda_json (ONLY if not a transient cross-examination)
        if not is_transient:
            try:
                workspace_cases.save_candidate_comparison(
                    db,
                    tool_context,
                    workspace_id,
                    candidate_id,
                    parsed,
                )
            except Exception:
                pass

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "candidate_title": snapshot.get("candidate_title"),
            "score": score,
            "auto_approval_candidate": score >= 80,
            "usable_item_filter": parsed.get("usable_item_filter", []),
            "justificativa": parsed.get("justificativa", ""),
            "analise_cot": parsed.get("analise_item_a_item", "")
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
        ler_documento,
        salvar_analise,
        destacar_candidato,
        gerar_relatorio_art23,
        buscar_pncp,
        buscar_evidencias_preco,
        extrair_tabela_de_precos,
        registrar_comparabilidade_preco,
        transformar_base_preco,
        comparar_candidato,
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

        scoped_tools.append(scoped_tool)

    return scoped_tools
