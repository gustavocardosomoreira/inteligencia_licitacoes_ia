from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from google.antigravity import types as agy_types

from app.db.models import Base
from app.db.workspace_models import (
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversation,
)
from app.investigation import (
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCases,
    InvestigationOrigin,
    InvestigationProjectionService,
    InvestigationReassessmentReason,
    InvestigationStartRequest,
    InvestigationSynthesisClaim,
    RecordWideCoverageRequest,
    PrepareWideInvestigationRequest,
    ScopeAcquisitionProvenance,
    WideCoverageDisposition,
    WideCoverageUnitResult,
)
from app.investigation.persistence import WorkspaceInvestigation
from app.domain.tools import InvestigationToolContext, create_domain_tools
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import (
    MaestroAgentService,
    WorkspaceAgentRuntime,
)
from app.services.turn_control import turn_execution_registry
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy
from tests.maestro_hook_support import dispatch_native_tool_completion


def test_domain_tools_cold_import_is_order_independent():
    backend_dir = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", "from app.domain.tools import create_domain_tools"],
        cwd=backend_dir,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'investigation-153.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


def _seed(db, *, count: int = 5) -> None:
    db.add(
        Workspace(
            id="ws-153",
            descricao_necessidade="Contratação de serviço técnico",
            criterios_json='{"objeto":"serviço técnico"}',
            active_referential_revision="rev-153",
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(WorkspaceConversation(id="conversation-153", workspace_id="ws-153"))
    db.add(
        ResearchReferentialRevision(
            workspace_id="ws-153",
            revision_id="rev-153",
            sequence=1,
            descricao_necessidade="Contratação de serviço técnico",
            criterios_json='{"objeto":"serviço técnico"}',
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.add_all(
        [
            WorkspaceCandidate(
                id=1530 + index,
                workspace_id="ws-153",
                numero_controle_pncp=f"pncp-153-{index}",
            )
            for index in range(1, count + 1)
        ]
    )
    db.commit()


def _open_with_two_scopes(db):
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Classificar o enquadramento do serviço na população",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Enquadramento do serviço",
        ),
    )
    first = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531, 1532, 1533),
            reason="initial_scope",
        ),
    )
    second = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531, 1532, 1533, 1534, 1535),
            reason="query_expansion",
            trigger_ref="turn-153-growth",
            acquisition=ScopeAcquisitionProvenance(
                query="serviço técnico engenharia",
                returned_count=3,
                duplicate_count=1,
                new_count=2,
            ),
        ),
    )
    return cases, context, investigation, first, second


def test_wide_plan_assesses_new_candidates_first_and_reuses_old_scope(database):
    db = database()
    _seed(db)
    cases, context, investigation, first, second = _open_with_two_scopes(db)

    plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Como estes serviços foram enquadrados?",
        ),
    )

    assert plan.scope_snapshot.id == second.id
    assert plan.previous_scope_snapshot_id == first.id
    assert plan.new_candidate_ids == (1534, 1535)
    assert plan.candidate_ids_to_evaluate == (1534, 1535)
    assert plan.reusable_candidate_ids == (1531, 1532, 1533)
    assert plan.revisit_reasons == {}
    assert plan.coverage_states == (
        "resolved",
        "unresolved",
        "excluded",
        "contradictory",
    )
    assert plan.referential_revision == "rev-153"


def test_wide_plan_does_not_reassess_same_scope_delta_after_coverage(database):
    db = database()
    _seed(db)
    cases, context, investigation, _first, second = _open_with_two_scopes(db)

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=second.id,
            results=(
                WideCoverageUnitResult(1534, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1535, WideCoverageDisposition.UNRESOLVED),
            ),
            deepening_reasons={},
        ),
    )

    plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Como estes serviços foram enquadrados?",
        ),
    )

    assert plan.new_candidate_ids == (1534, 1535)
    assert plan.candidate_ids_to_evaluate == ()
    assert plan.reusable_candidate_ids == (1531, 1532, 1533, 1534, 1535)

    revisit = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Como estes serviços foram enquadrados?",
            revisit_reasons={1535: InvestigationReassessmentReason.FRESHNESS},
        ),
    )
    assert revisit.candidate_ids_to_evaluate == (1535,)
    assert revisit.reusable_candidate_ids == (1531, 1532, 1533, 1534)


def test_wide_plan_initial_scope_captures_complete_workspace_population(database):
    db = database()
    _seed(db, count=205)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Classificar o enquadramento em toda a população",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Enquadramento amplo",
        ),
    )
    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(
            db=db,
            workspace_id="ws-153",
            investigation_context=InvestigationToolContext(
                investigation_id=investigation.id,
            ),
        )
    }

    result = tools["preparar_cobertura_investigacao"](
        "Como estes serviços foram enquadrados?"
    )

    assert result["population_count"] == 205
    assert len(result["candidate_ids_to_evaluate"]) == 205
    assert "batch_before_selective_deepening" not in result
    tool_contract = tools["preparar_cobertura_investigacao"].__doc__.lower()
    assert "before broad analysis" not in tool_contract
    assert "always evaluated before" not in tool_contract
    assert "does not prescribe research order" in tool_contract


def test_wide_plan_revisits_old_candidate_only_for_explicit_allowed_reason(database):
    db = database()
    _seed(db)
    cases, context, investigation, _first, _second = _open_with_two_scopes(db)

    plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Como estes serviços foram enquadrados?",
            revisit_reasons={
                1532: InvestigationReassessmentReason.FRESHNESS,
            },
        ),
    )

    assert plan.candidate_ids_to_evaluate == (1534, 1535, 1532)
    assert plan.reusable_candidate_ids == (1531, 1533)
    assert plan.revisit_reasons == {
        1532: InvestigationReassessmentReason.FRESHNESS,
    }


def test_wide_plan_can_reproduce_historical_snapshot_after_workspace_growth(database):
    db = database()
    _seed(db)
    cases, context, investigation, first, _second = _open_with_two_scopes(db)

    historical = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Reproduza a síntese histórica.",
            scope_snapshot_id=first.id,
        ),
    )

    assert historical.scope_snapshot.id == first.id
    assert historical.scope_snapshot.candidate_ids == (1531, 1532, 1533)
    assert historical.new_candidate_ids == (1531, 1532, 1533)
    assert historical.candidate_ids_to_evaluate == (1531, 1532, 1533)
    assert 1534 not in historical.scope_snapshot.candidate_ids
    assert 1535 not in historical.scope_snapshot.candidate_ids


def _pncp_result(identity: str, title: str = "Serviço técnico") -> SimpleNamespace:
    return SimpleNamespace(
        numero_controle_pncp=identity,
        orgao_nome="Órgão de teste",
        uf="RJ",
        title=title,
        description=title,
        valorTotalHomologado=None,
        valorTotalEstimado=None,
        sigiloso=False,
        data_publicacao_pncp="2026-09-14",
        tipo_documento="edital",
    )


def test_attributed_buscar_pncp_grows_only_the_target_investigation_scope(database):
    db = database()
    _seed(db, count=1)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    target = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Investigar a população",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="População alvo",
        ),
    )
    unrelated = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Outra investigação histórica",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Histórica",
        ),
    )
    initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=target.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )
    unrelated_initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=unrelated.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )

    with patch("app.domain.tools.IngestionService") as mock_ingestion:
        mock_ingestion.return_value.buscar_lista_contratacoes.return_value = [
            _pncp_result("pncp-153-new")
        ]
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id="ws-153",
                investigation_context=InvestigationToolContext(
                    investigation_id=target.id,
                    trigger_ref="turn-153-growth",
                ),
            )
        }
        response = tools["buscar_pncp"]("serviço técnico engenharia")

    assert response["total_novos"] == 1
    assert response["total_duplicados"] == 0
    assert response["investigation_scope_changed"] is True
    assert response["investigation_scope_snapshot_id"] != initial.id
    assert response["investigation_population_count"] == 2
    assert db.query(Workspace).filter_by(id="ws-153").one().active_referential_revision == "rev-153"
    target_scopes = cases.list_scopes(db, context, "ws-153", target.id)
    unrelated_scopes = cases.list_scopes(db, context, "ws-153", unrelated.id)
    assert len(target_scopes) == 2
    assert target_scopes[-1].previous_snapshot_id == initial.id
    assert len(unrelated_scopes) == 1
    assert unrelated_scopes[0].id == unrelated_initial.id


def test_attributed_buscar_pncp_does_not_absorb_unrelated_workspace_growth(database):
    db = database()
    _seed(db, count=1)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Investigar a população atribuída",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="População atribuída",
        ),
    )
    initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )
    db.add(
        WorkspaceCandidate(
            id=1999,
            workspace_id="ws-153",
            numero_controle_pncp="pncp-unrelated-growth",
        )
    )
    db.commit()

    with patch("app.domain.tools.IngestionService") as mock_ingestion:
        mock_ingestion.return_value.buscar_lista_contratacoes.return_value = [
            _pncp_result("pncp-attributed-new")
        ]
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id="ws-153",
                investigation_context=InvestigationToolContext(
                    investigation_id=investigation.id,
                    trigger_ref="turn-153-attributed-growth",
                ),
            )
        }
        response = tools["buscar_pncp"]("sinônimo atribuído")

    new_candidate_id = response["novos_candidatos"][0]["id"]
    scopes = cases.list_scopes(db, context, "ws-153", investigation.id)

    assert len(scopes) == 2
    assert scopes[-1].previous_snapshot_id == initial.id
    assert scopes[-1].candidate_ids == (1531, new_candidate_id)
    assert 1999 not in scopes[-1].candidate_ids


def test_attributed_buscar_pncp_adds_returned_workspace_duplicate_outside_scope(database):
    db = database()
    _seed(db, count=2)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Investigar a população atribuída",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="População atribuída",
        ),
    )
    initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )

    with patch("app.domain.tools.IngestionService") as mock_ingestion:
        mock_ingestion.return_value.buscar_lista_contratacoes.return_value = [
            _pncp_result("pncp-153-2")
        ]
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id="ws-153",
                investigation_context=InvestigationToolContext(
                    investigation_id=investigation.id,
                    trigger_ref="turn-153-existing-attributed",
                    question="Como estes serviços foram enquadrados?",
                ),
            )
        }
        response = tools["buscar_pncp"]("sinônimo atribuído")

    assert response["total_novos"] == 0
    assert response["total_duplicados"] == 1
    assert response["investigation_scope_changed"] is True
    assert response["investigation_population_count"] == 2
    assert response["candidate_ids_to_evaluate"] == [1532]
    scopes = cases.list_scopes(db, context, "ws-153", investigation.id)
    assert len(scopes) == 2
    assert scopes[-1].previous_snapshot_id == initial.id
    assert scopes[-1].candidate_ids == (1531, 1532)


def test_duplicate_only_buscar_pncp_does_not_create_false_population_version(database):
    db = database()
    _seed(db, count=1)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Investigar a população",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="População alvo",
        ),
    )
    initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )

    with patch("app.domain.tools.IngestionService") as mock_ingestion:
        mock_ingestion.return_value.buscar_lista_contratacoes.return_value = [
            _pncp_result("pncp-153-1")
        ]
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id="ws-153",
                investigation_context=InvestigationToolContext(
                    investigation_id=investigation.id,
                    trigger_ref="turn-153-duplicate",
                ),
            )
        }
        response = tools["buscar_pncp"]("serviço técnico")

    assert response["total_novos"] == 0
    assert response["total_duplicados"] == 1
    assert response["investigation_scope_changed"] is False
    assert response["investigation_scope_snapshot_id"] == initial.id
    assert len(cases.list_scopes(db, context, "ws-153", investigation.id)) == 1


def test_buscar_pncp_pages_same_need_through_deduplicated_scope_growth(database):
    db = database()
    _seed(db, count=1)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Investigar a população paginada",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="População paginada",
        ),
    )
    initial = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531,),
            reason="initial_scope",
        ),
    )

    with patch("app.domain.tools.IngestionService") as mock_ingestion:
        mock_ingestion.return_value.buscar_lista_contratacoes.side_effect = [
            [_pncp_result("pncp-page-1-new")],
            [
                _pncp_result("pncp-page-1-new"),
                _pncp_result("pncp-page-2-new"),
            ],
        ]
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id="ws-153",
                investigation_context=InvestigationToolContext(
                    investigation_id=investigation.id,
                    trigger_ref="turn-153-pagination",
                ),
            )
        }

        first_page = tools["buscar_pncp"](
            "serviço técnico engenharia", pagina=1, tamanho_pagina=2
        )
        second_page = tools["buscar_pncp"](
            "serviço técnico engenharia", pagina=2, tamanho_pagina=2
        )

    assert first_page["pagina"] == 1
    assert first_page["proxima_pagina"] == 2
    assert first_page["total_novos"] == 1
    assert second_page["pagina"] == 2
    assert second_page["proxima_pagina"] == 3
    assert second_page["total_novos"] == 1
    assert second_page["total_duplicados"] == 1
    assert mock_ingestion.return_value.buscar_lista_contratacoes.call_args_list == [
        call(
            termo_busca="serviço técnico engenharia",
            max_resultados=None,
            pagina=1,
            tamanho_pagina=2,
        ),
        call(
            termo_busca="serviço técnico engenharia",
            max_resultados=None,
            pagina=2,
            tamanho_pagina=2,
        ),
    ]
    scopes = cases.list_scopes(db, context, "ws-153", investigation.id)
    assert len(scopes) == 3
    assert scopes[0].id == initial.id
    assert scopes[1].acquisition.page_descriptor == "page=1;page_size=2"
    assert scopes[2].acquisition.page_descriptor == "page=2;page_size=2"
    assert scopes[2].population_count == 3
    assert db.query(Workspace).filter_by(id="ws-153").one().active_referential_revision == "rev-153"


@pytest.mark.asyncio
async def test_maestro_can_activate_wide_plan_through_investigation_tool(database):
    db = database()
    _seed(db, count=5)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    execution_context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        execution_context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Verificar enquadramento na população",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Enquadramento amplo",
        ),
    )
    db.close()

    class _WideRuntime:
        def __init__(self):
            self.tool_result = None
            self.coverage_result = None
            self.live_plan = None
            self.live_coverage_record = None
            self.coverage_record_after_reprepare = None

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return False

        async def stream_run(self, context, persistence=None):
            tools = {tool.__name__: tool for tool in context.tools}
            self.tool_result = tools["preparar_cobertura_investigacao"](
                "Como estes serviços foram enquadrados?"
            )
            self.live_plan = context.metadata.get("investigation_wide_coverage_plan")
            self.coverage_result = tools["registrar_cobertura_investigacao"](
                self.tool_result["scope_snapshot_id"],
                [
                    {"candidate_id": candidate_id, "disposition": "resolved"}
                    for candidate_id in self.tool_result["candidate_ids_to_evaluate"]
                ],
                {"candidate:1532": "ambiguity found in batch coverage"},
            )
            self.live_coverage_record = context.metadata.get(
                "investigation_wide_coverage_record"
            )
            tools["preparar_cobertura_investigacao"](
                "Quais candidatos têm uma classificação contraditória?"
            )
            self.coverage_record_after_reprepare = context.metadata.get(
                "investigation_wide_coverage_record"
            )
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "síntese ampla"})

    runtime = _WideRuntime()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Como estes serviços foram enquadrados entre os candidatos?",
        metadata={"investigation_id": investigation.id, "conversation_id": "conversation-153"},
    )

    events = [event async for event in service.stream_run(context)]

    assert any(event.payload.get("text") == "síntese ampla" for event in events)
    assert runtime.tool_result["population_count"] == 5
    assert runtime.tool_result["candidate_ids_to_evaluate"] == [1531, 1532, 1533, 1534, 1535]
    assert runtime.live_plan is not None
    assert runtime.live_plan.scope_snapshot.population_count == 5
    assert runtime.live_coverage_record["scope_snapshot_id"] == runtime.tool_result[
        "scope_snapshot_id"
    ]
    assert runtime.live_coverage_record["deepening_reasons"] == {
        "candidate:1532": "ambiguity found in batch coverage"
    }
    assert runtime.live_coverage_record["evaluated_candidate_ids"] == [
        1531,
        1532,
        1533,
        1534,
        1535,
    ]
    assert runtime.coverage_record_after_reprepare is None
    assert runtime.coverage_result["incomplete"] is False
    assert runtime.coverage_result["scope_snapshot_id"] == runtime.tool_result["scope_snapshot_id"]
    persisted = database()
    try:
        scopes = cases.list_scopes(
            persisted,
            execution_context,
            "ws-153",
            investigation.id,
        )
        assert len(scopes) == 1
        assert scopes[0].reason == "initial_wide_scope"
    finally:
        persisted.close()


@pytest.mark.asyncio
async def test_new_wide_chat_can_open_investigation_lazily_before_any_child(database):
    db = database()
    _seed(db, count=5)
    db.close()

    class _WideRuntimeWithoutExistingInvestigation:
        def __init__(self):
            self.prepared = None
            self.recorded = None
            self.investigation_id = None

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return False

        async def stream_run(self, context, persistence=None):
            tools = {tool.__name__: tool for tool in context.tools}
            self.prepared = tools["preparar_cobertura_investigacao"](
                "Como estes serviços foram enquadrados?"
            )
            self.investigation_id = context.metadata.get("investigation_id")
            self.recorded = tools["registrar_cobertura_investigacao"](
                self.prepared["scope_snapshot_id"],
                [
                    {"candidate_id": candidate_id, "disposition": "resolved"}
                    for candidate_id in self.prepared["candidate_ids_to_evaluate"]
                ],
            )
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "síntese ampla"})

    runtime = _WideRuntimeWithoutExistingInvestigation()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Como estes serviços foram enquadrados entre os candidatos?",
        metadata={"turn_id": "turn-153-new-wide", "conversation_id": "conversation-153"},
    )

    events = [event async for event in service.stream_run(context)]

    assert any(event.payload.get("text") == "síntese ampla" for event in events)
    assert runtime.investigation_id == runtime.prepared["investigation_id"]
    assert runtime.recorded["investigation_id"] == runtime.investigation_id
    persisted = database()
    try:
        investigations = persisted.query(WorkspaceInvestigation).all()
        assert len(investigations) == 1
        assert investigations[0].id == runtime.investigation_id
        assert investigations[0].origin == InvestigationOrigin.USER_CHAT.value
        assert investigations[0].mission == "Como estes serviços foram enquadrados?"
    finally:
        persisted.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["control", "admitted", "omitted", "undispatched"])
async def test_lazy_price_research_investigation_requires_terminal_synthesis(database, outcome):
    from google.antigravity.hooks.hooks import StopHook

    db = database()
    _seed(db, count=2)
    db.close()

    prompts = []
    receivers = []
    decisions = []
    hook_configs = []
    admitted = []

    class _Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class _Response:
        async def cancel(self):
            return None

    class _Conversation:
        def __init__(self, owner):
            self.owner = owner

        async def receive_steps(self):
            receivers.append(self)
            tools = {tool.__name__: tool for tool in self.owner.config.tools}
            stop_hook = next(
                (hook for hook in self.owner.config.hooks if isinstance(hook, StopHook)),
                None,
            )
            hook_configs.append(stop_hook is not None)

            async def invoke(name, index, *args):
                result = tools[name](*args)
                await dispatch_native_tool_completion(
                    self.owner.config, name, f"{name}-{index}", "completed",
                )
                return result

            for index in range(7):
                tool_name = None
                if index == 0 and outcome != "control":
                    tool_name = "preparar_cobertura_investigacao"
                    self.owner.prepared = await invoke(
                        tool_name, index, "Pesquisar preços homologados comparáveis",
                    )
                    assert context.metadata["investigation_id"] == self.owner.prepared["investigation_id"]
                    assert context.metadata["investigation_primary_capability"] == "pesquisa_precos"
                    assert not context.metadata.get("investigation_synthesis_record")
                elif index == 1 and outcome == "admitted":
                    tool_name = "registrar_sintese_pesquisa_precos"
                    # A rejected call must not satisfy the obligation.
                    with pytest.raises(ValueError, match="Scope snapshot"):
                        tools[tool_name]([], "not-an-admitted-scope")
                    await dispatch_native_tool_completion(
                        self.owner.config, tool_name, f"{tool_name}-{index}", "error",
                    )
                    assert not context.metadata.get("investigation_synthesis_record")
                elif index == 2 and outcome == "admitted":
                    tool_name = "registrar_sintese_pesquisa_precos"
                    admitted.append(await invoke(
                        tool_name, index, [], self.owner.prepared["scope_snapshot_id"],
                    ))

                if tool_name is not None:
                    yield SimpleNamespace(
                        trajectory_id="sdk-main",
                        step_index=2 * index,
                        tool_calls=[agy_types.ToolCall(
                            name=tool_name, id=f"{tool_name}-{index}", args={},
                        )],
                        type=agy_types.StepType.TOOL_CALL,
                        status=agy_types.StepStatus.DONE,
                    )
                yield SimpleNamespace(
                    trajectory_id="sdk-main",
                    step_index=2 * index + 1,
                    tool_calls=[],
                    type=agy_types.StepType.FINISH,
                    status=agy_types.StepStatus.DONE,
                )
                # Model the SDK's public stop dispatch in this receiver. Missing
                # hooks allow the original premature stop; the undispatched case
                # independently exercises the runtime terminal postcondition.
                if stop_hook is None or outcome == "undispatched":
                    break
                result = await stop_hook.run(
                    context=None,
                    data=agy_types.StopArgs(
                        trajectory_id="sdk-main", continuation_count=index,
                    ),
                )
                decisions.append(result.decision)
                if result.decision != agy_types.StopDecision.CONTINUE:
                    break

    class _Agent:
        conversation_id = "l" * 32

        def __init__(self, config):
            self.config = config
            self.prepared = None
            self.conversation = _Conversation(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            prompts.append(prompt)
            assert not context.metadata.get("investigation_id")
            return _Response()

    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    service._prepare_investigation_plan = lambda *_args, **_kwargs: None
    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Execute a pesquisa de preços e conclua.",
        metadata={"turn_id": "turn-153-lazy-terminal", "conversation_id": "conversation-153"},
    )

    turn_execution_registry.register(context.workspace_id, context.metadata["turn_id"])
    try:
        events = [event async for event in service.stream_run(context)]
    finally:
        turn_execution_registry.unregister(context.metadata["turn_id"])

    completed = [
        event for event in events
        if event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
    ]
    errors = [event for event in events if event.event_type is AgentEventType.ERROR]
    if outcome in {"omitted", "undispatched"}:
        assert not completed
        assert len(errors) == 1
        assert "registro da síntese de preços" in errors[0].payload["mensagem"]
    else:
        assert len(completed) == 1
        assert not errors

    assert len(prompts) == len(receivers) == 1
    assert hook_configs == [True]
    allow = agy_types.StopDecision.ALLOW_STOP
    continuation = agy_types.StopDecision.CONTINUE
    if outcome == "control":
        assert not context.metadata.get("investigation_id")
        assert decisions == [allow]
    elif outcome == "admitted":
        assert context.metadata["investigation_primary_capability"] == "pesquisa_precos"
        assert decisions == [continuation, continuation, allow]
        assert len(admitted) == 1
        assert admitted[0]["checkpoint_id"]
        assert context.metadata["investigation_synthesis_record"]["checkpoint_id"] == admitted[0]["checkpoint_id"]
    else:
        assert decisions == ([continuation] * 6 + [allow] if outcome == "omitted" else [])
    if outcome != "admitted":
        assert not context.metadata.get("investigation_synthesis_record")


def test_maestro_prompt_exposes_wide_coverage_without_ordering_the_research_strategy():
    service = MaestroAgentService(
        llm=object(),
        authorization_policy=PermitAllAuthorizationPolicy(),
    )
    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Compare aproximadamente 200 candidatos.",
        metadata={"investigation_id": "investigation-153"},
    )

    prompt = service.build_system_prompt(context)

    assert "preparar_cobertura_investigacao" in prompt
    assert "registrar_cobertura_investigacao" in prompt
    assert "não são pré-condição" in prompt.lower()
    assert "o maestro escolhe" in prompt.lower()
    assert "não resolvidos" in prompt.lower()
    assert "excluídos" in prompt.lower()
    assert "contraditórios" in prompt.lower()
    assert "uma única síntese" in prompt.lower()
    assert "snapshot" in prompt.lower()
    assert "comece pela cobertura em batch" not in prompt.lower()
    assert "antes de iniciar qualquer filho" not in prompt.lower()
    assert "depois dos filhos" not in prompt.lower()


def test_wide_coverage_request_requires_explicit_deepening_reason_declaration():
    with pytest.raises(TypeError, match="deepening_reasons"):
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id="investigation-153",
            scope_snapshot_id="scope-153",
            results=(),
        )


@pytest.mark.asyncio
async def test_wide_prepare_alone_does_not_block_model_chosen_child_deepening():
    decisions = []

    class _Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class _Response:
        async def cancel(self):
            return None

    class _Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=1,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class _Agent:
        conversation_id = "c" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = _Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            decisions.append(
                await self.config.hooks[0](
                    agy_types.ToolCall(
                        name=agy_types.BuiltinTools.START_SUBAGENT.value,
                        id="wide-child-before-batch",
                        args={"TypeName": "deep-document-analysis"},
                    )
                )
            )
            return _Response()

    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Compare a população.",
        metadata={"investigation_wide_coverage_plan": object()},
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert decisions[0].allow is True


@pytest.mark.asyncio
async def test_partial_wide_coverage_does_not_block_model_chosen_child_deepening():
    decisions = []

    class _Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class _Response:
        async def cancel(self):
            return None

    class _Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=1,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class _Agent:
        conversation_id = "e" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = _Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            decisions.append(
                await self.config.hooks[0](
                    agy_types.ToolCall(
                        name=agy_types.BuiltinTools.START_SUBAGENT.value,
                        id="wide-child-after-partial-batch",
                        args={
                            "TypeName": "deep-document-analysis",
                            "Prompt": "Aprofunde candidate:1532",
                        },
                    )
                )
            )
            return _Response()

    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Compare toda a população antes de aprofundar.",
        metadata={
            "investigation_wide_coverage_plan": SimpleNamespace(
                scope_snapshot=SimpleNamespace(id="scope-153"),
                candidate_ids_to_evaluate=(1531, 1532),
            ),
            "investigation_wide_coverage_record": {
                "scope_snapshot_id": "scope-153",
                "checkpoint_id": "checkpoint-partial-153",
                "evaluated_candidate_ids": [1532],
                "deepening_reasons": {
                    "candidate:1532": "contradiction after partial coverage"
                },
            },
        },
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert decisions[0].allow is True


@pytest.mark.asyncio
async def test_selective_child_launch_does_not_require_predeclared_deepening_unit():
    decisions = []

    class _Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class _Response:
        async def cancel(self):
            return None

    class _Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=1,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class _Agent:
        conversation_id = "d" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = _Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            for call_id, child_prompt in (
                ("wide-child-mismatch", "Aprofunde candidate:1533"),
                ("wide-child-1", "Aprofunde candidate 1532"),
                ("wide-child-2", "Aprofunde candidate:1532 novamente"),
            ):
                decisions.append(
                    await self.config.hooks[0](
                        agy_types.ToolCall(
                                name=agy_types.BuiltinTools.START_SUBAGENT.value,
                                id=call_id,
                                args={
                                    "TypeName": "deep-document-analysis",
                                    "Prompt": child_prompt,
                                    **(
                                        {"candidate_id": 1532}
                                        if call_id == "wide-child-1"
                                        else {}
                                    ),
                                },
                        )
                    )
                )
            return _Response()

    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Aprofunde apenas a contradição encontrada.",
        metadata={
            "investigation_wide_coverage_plan": SimpleNamespace(
                scope_snapshot=SimpleNamespace(id="scope-153"),
                candidate_ids_to_evaluate=(1532,),
            ),
            "investigation_wide_coverage_record": {
                "scope_snapshot_id": "scope-153",
                "checkpoint_id": "checkpoint-153",
                "evaluated_candidate_ids": [1532],
                "deepening_reasons": {
                    "candidate:1532": "contradiction after batch coverage"
                },
            },
        },
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert [decision.allow for decision in decisions] == [True, True, True]
    assert "investigation_wide_accepted_deepening" not in context.metadata


@pytest.mark.asyncio
async def test_runtime_does_not_apply_a_fixed_child_trajectory_budget():
    decisions = []

    class _Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class _Response:
        async def cancel(self):
            return None

    class _Conversation:
        async def receive_steps(self):
            yield SimpleNamespace(
                trajectory_id="sdk-main",
                step_index=1,
                tool_calls=[],
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
            )

    class _Agent:
        conversation_id = "b" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = _Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            for call_id, candidate_id in (
                ("wide-budget-child-1", 1531),
                ("wide-budget-child-2", 1532),
            ):
                decisions.append(
                    await self.config.hooks[0](
                        agy_types.ToolCall(
                            name=agy_types.BuiltinTools.START_SUBAGENT.value,
                            id=call_id,
                            args={
                                "TypeName": "deep-document-analysis",
                                "Prompt": f"Aprofunde candidate:{candidate_id}",
                            },
                        )
                    )
                )
            return _Response()

    context = AgentInputContext(
        workspace_id="ws-153",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Contratação de serviço técnico",
        criterios={},
        maestro_instructions="",
        user_message="Aprofunde somente os casos justificados.",
        metadata={
            "investigation_wide_coverage_plan": SimpleNamespace(
                scope_snapshot=SimpleNamespace(id="scope-153"),
                candidate_ids_to_evaluate=(1531, 1532),
            ),
            "investigation_wide_coverage_record": {
                "scope_snapshot_id": "scope-153",
                "checkpoint_id": "checkpoint-153",
                "evaluated_candidate_ids": [1531, 1532],
                "deepening_reasons": {
                    "candidate:1531": "contradição A",
                    "candidate:1532": "contradição B",
                },
            },
        },
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert [decision.allow for decision in decisions] == [True, True]


def test_wide_reconciliation_preserves_incomplete_excluded_and_contradictory_units(database):
    db = database()
    _seed(db, count=5)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Comparar enquadramento",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Comparação ampla",
        ),
    )
    scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531, 1532, 1533, 1534, 1535),
            reason="initial_wide_scope",
        ),
    )

    summary = cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(
                    1532,
                    WideCoverageDisposition.CONTRADICTORY,
                    "edital e termo de referência divergem",
                ),
                WideCoverageUnitResult(
                    1533,
                    WideCoverageDisposition.EXCLUDED,
                    "documentação ilegível",
                ),
            ),
            deepening_reasons={
                "candidate:1532": "contradiction after batch coverage",
            },
        ),
    )

    assert summary.scope_snapshot_id == scope.id
    assert summary.population_count == 5
    assert summary.resolved_candidate_ids == (1531,)
    assert summary.contradictory_candidate_ids == (1532,)
    assert summary.excluded_candidate_ids == (1533,)
    assert summary.unresolved_candidate_ids == (1534, 1535)
    assert summary.incomplete is True
    assert summary.has_contradictions is True
    checkpoint = cases.list_checkpoints(db, context, "ws-153", investigation.id)[-1]
    assert checkpoint.state.current_scope_snapshot_id == scope.id
    assert any("candidate:1532" in item for item in checkpoint.state.decisions)
    assert any("Cobertura incompleta" in item for item in checkpoint.state.limitations)
    assert any("Contradições" in item for item in checkpoint.state.limitations)


def test_wide_reconciliation_keeps_prior_evidence_findings_and_synthesis_for_same_scope(database):
    db = database()
    _seed(db, count=3)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Comparar preços com síntese já admitida",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Síntese antes da reconciliação wide",
        ),
    )
    scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531, 1532, 1533),
            reason="initial_wide_scope",
        ),
    )
    claim = InvestigationSynthesisClaim(
        text="O candidato 1531 possui preço homologado verificável.",
        evidence_refs=("obs-1531",),
        candidate_id=1531,
        finding_ref="finding-1531",
    )
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            reason="maestro_terminal_synthesis",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1531, 1532, 1533),
                important_source_refs=("pncp:1531",),
                admitted_evidence_refs=("obs-1531",),
                admitted_finding_refs=("finding-1531",),
                synthesis_claims=(claim,),
                open_hypotheses=("candidate:1532 ainda requer aprofundamento",),
                open_questions=("Qual documento confirma o prazo contratual?",),
            ),
        ),
    )

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1532, WideCoverageDisposition.UNRESOLVED),
                WideCoverageUnitResult(1533, WideCoverageDisposition.RESOLVED),
            ),
            deepening_reasons={
                "candidate:1532": "falta documento conclusivo depois da cobertura em lote"
            },
        ),
    )

    latest = cases.list_checkpoints(db, context, "ws-153", investigation.id)[-1]
    assert latest.reason == "wide_coverage_reconciliation"
    assert latest.state.admitted_evidence_refs == ("obs-1531",)
    assert latest.state.admitted_finding_refs == ("finding-1531",)
    assert latest.state.synthesis_claims == (claim,)
    assert latest.state.important_source_refs == ("pncp:1531",)
    assert latest.state.open_hypotheses == (
        "candidate:1532 ainda requer aprofundamento",
    )
    assert latest.state.open_questions == (
        "Qual documento confirma o prazo contratual?",
        "candidate:1532:unresolved",
    )

    db.add(
        WorkspaceCandidate(
            id=1534,
            workspace_id="ws-153",
            numero_controle_pncp="pncp-153-4",
            title="Candidato 1534",
        )
    )
    db.commit()
    expanded_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531, 1532, 1533, 1534),
            reason="explicit_population_expansion",
        ),
    )
    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=expanded_scope.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1532, WideCoverageDisposition.UNRESOLVED),
                WideCoverageUnitResult(1533, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1534, WideCoverageDisposition.RESOLVED),
            ),
            deepening_reasons={},
        ),
    )
    expanded_latest = cases.list_checkpoints(db, context, "ws-153", investigation.id)[-1]
    assert expanded_latest.state.current_scope_snapshot_id == expanded_scope.id
    assert expanded_latest.state.admitted_evidence_refs == ("obs-1531",)
    assert expanded_latest.state.admitted_finding_refs == ("finding-1531",)
    assert expanded_latest.state.synthesis_claims == (claim,)
    assert expanded_latest.state.open_questions == (
        "Qual documento confirma o prazo contratual?",
        "candidate:1532:unresolved",
    )


def test_wide_reconciliation_recomputes_derived_coverage_state_after_resolution(database):
    db = database()
    _seed(db, count=1)
    policy = PermitAllAuthorizationPolicy()
    cases = InvestigationCases(policy)
    context = ExecutionContext.system("ws-153", subject="test-153")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-153",
            mission="Resolver cobertura sem apagar pendências semânticas",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Cobertura atualizada",
        ),
    )
    scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            candidate_ids=(1531,),
            reason="initial_wide_scope",
        ),
    )
    semantic_question = "Qual documento confirma o prazo contratual?"
    semantic_limitation = "A fonte normativa complementar ainda precisa ser confirmada."
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            reason="maestro_terminal_synthesis",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1531,),
                open_questions=(semantic_question,),
                limitations=(semantic_limitation,),
            ),
        ),
    )

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.UNRESOLVED),
            ),
            deepening_reasons={},
        ),
    )
    unresolved_checkpoint = cases.list_checkpoints(
        db, context, "ws-153", investigation.id
    )[-1]
    assert unresolved_checkpoint.state.open_questions == (
        semantic_question,
        "candidate:1531:unresolved",
    )
    assert semantic_limitation in unresolved_checkpoint.state.limitations
    assert any(
        "Cobertura incompleta: 1 de 1" in item
        for item in unresolved_checkpoint.state.limitations
    )

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
            ),
            deepening_reasons={},
        ),
    )

    resolved_checkpoint = cases.list_checkpoints(
        db, context, "ws-153", investigation.id
    )[-1]
    assert resolved_checkpoint.state.open_questions == (semantic_question,)
    assert resolved_checkpoint.state.limitations == (semantic_limitation,)

    artifact = InvestigationProjectionService(policy).research_artifact(
        db,
        context,
        workspace_id="ws-153",
        investigation_id=investigation.id,
    )
    assert artifact["open_questions"] == [semantic_question]
    assert artifact["limitations"] == [semantic_limitation]
    assert artifact["syntheses"][-1]["coverage"]["unresolved"] == []


def test_incremental_wide_reconciliation_preserves_prior_scope_states(database):
    db = database()
    _seed(db)
    cases, context, investigation, first, second = _open_with_two_scopes(db)

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=first.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1532, WideCoverageDisposition.EXCLUDED),
                WideCoverageUnitResult(1533, WideCoverageDisposition.CONTRADICTORY),
            ),
            deepening_reasons={},
        ),
    )

    summary = cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            scope_snapshot_id=second.id,
            results=(
                WideCoverageUnitResult(
                    1531, WideCoverageDisposition.CONTRADICTORY
                ),
                WideCoverageUnitResult(1534, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1535, WideCoverageDisposition.UNRESOLVED),
            ),
            deepening_reasons={
                "candidate:1531": "new contradiction found during explicit revisit"
            },
        ),
    )

    assert summary.resolved_candidate_ids == (1534,)
    assert summary.excluded_candidate_ids == (1532,)
    assert summary.contradictory_candidate_ids == (1531, 1533)
    assert summary.unresolved_candidate_ids == (1535,)
