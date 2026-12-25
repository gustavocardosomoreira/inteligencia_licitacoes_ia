import functools
from dataclasses import dataclass, replace
from typing import Any, Callable, List, Optional

from sqlalchemy.orm import Session

from app.candidate_dossier import CandidateDossierCases
from app.price_research import PriceResearchCases
from app.procurement import (
    ProcurementDiscovery,
    ProcurementDocumentService,
    ProcurementFileService,
)
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core import (
    AuthorizationPolicy,
    CandidateDecisionCases,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)
from app.workspace_core.referential_sources import ReferentialSourceCases


@dataclass(frozen=True)
class InvestigationToolContext:
    trigger_ref: Optional[str] = None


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
    price_collection_goals: Optional[dict[str, int]] = None,
    turn_criteria: Optional[dict[int, str]] = None,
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
    from app.domain.maestro_acervo import create_acervo_tools
    from app.domain.maestro_analysis_criteria import create_analysis_criteria_tools
    from app.domain.maestro_prices import create_price_contract_tools
    from app.domain.maestro_expansion import create_expansion_tool
    from app.domain.maestro_progress import create_progress_tools
    from app.procurement.acquisition import get_procurement_acquisition
    from app.workspace_core import WorkspaceBrowserCases

    from app.domain.maestro_documents import create_document_index_tools
    from app.procurement.document_sources import DocumentSourceStore
    from app.workspace_core.analysis_criteria import AnalysisCriteriaCases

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
        price_collection_goals=price_collection_goals,
        turn_criteria=turn_criteria,
    ) + create_analysis_criteria_tools(
        db, workspace_id, tool_context, AnalysisCriteriaCases(policy, referentials), referential_revision,
        turn_criteria=turn_criteria,
    )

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
    price_collection_goals: Optional[dict[str, int]] = None,
    turn_criteria: Optional[dict[int, str]] = None,
) -> List[Any]:
    """Return domain callables whose every invocation owns one short ORM session.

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
    if not investigation_context.trigger_ref:
        from uuid import uuid4
        investigation_context = replace(investigation_context, trigger_ref=uuid4().hex)
    from app.domain.maestro_tool_schema import prepare_tool

    # Each short-lived tool session sees the same versions admitted to this AGY turn.
    criteria_options = {"turn_criteria": turn_criteria} if turn_criteria is not None else {}

    prototype_session = session_factory()
    try:
        prototypes = create_domain_tools(
            db=prototype_session,
            workspace_id=workspace_id,
            router_llm=router_llm,
            referential_revision=referential_revision,
            execution_context=context,
            authorization_policy=policy,
            investigation_context=investigation_context,
            document_source_store=document_source_store,
            price_collection_goals=price_collection_goals,
            **criteria_options,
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
                    investigation_context=investigation_context,
                    document_source_store=document_source_store,
                    price_collection_goals=price_collection_goals,
                    **criteria_options,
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

        scoped_tools.append(prepare_tool(scoped_tool))

    return scoped_tools
