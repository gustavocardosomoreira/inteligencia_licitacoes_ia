from __future__ import annotations

import subprocess
import sys
import threading
import time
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
)
from app.investigation import (
    CaptureInvestigationScopeRequest,
    InvestigationCases,
    InvestigationOrigin,
    InvestigationReassessmentReason,
    InvestigationStartRequest,
    RecordWideCoverageRequest,
    PrepareWideInvestigationRequest,
    ScopeAcquisitionProvenance,
    WideCoverageDisposition,
    WideCoverageUnitResult,
)
from app.investigation.persistence import (
    InvestigationCheckpointRow,
    InvestigationScopeSnapshotRow,
    WorkspaceInvestigation,
)
from app.domain.tools import create_domain_tools
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import (
    InvestigationExecutionPolicy,
    MaestroAgentService,
    WorkspaceAgentRuntime,
)
from app.workspace_core import (
    AuthorizationDenied,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
)


class _DenyPolicy:
    def __init__(self) -> None:
        self.actions: list[str] = []

    def authorize(self, _context, **kwargs) -> None:
        self.actions.append(str(kwargs.get("action") or ""))
        raise AuthorizationDenied(f"denied {kwargs.get('action')}")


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


@pytest.mark.parametrize(
    "statement",
    (
        (
            "from app.price_research import PriceResearchAdmittedStateAdapter, PriceResearchCases; "
            "from app.investigation import InvestigationConversationRetention"
        ),
        (
            "from app.investigation import InvestigationConversationRetention; "
            "from app.price_research import PriceResearchAdmittedStateAdapter, PriceResearchCases"
        ),
    ),
)
def test_price_research_public_exports_are_cold_import_order_independent(statement):
    backend_dir = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", statement],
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
    assert plan.batch_before_selective_deepening is True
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

    initial_plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Como estes serviços foram enquadrados?",
        ),
    )

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=initial_plan.plan_token,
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
            investigation_id=investigation.id,
        )
    }

    result = tools["preparar_cobertura_investigacao"](
        "Como estes serviços foram enquadrados?"
    )

    assert result["population_count"] == 205
    assert len(result["candidate_ids_to_evaluate"]) == 205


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
                investigation_id=target.id,
                investigation_trigger_ref="turn-153-growth",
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
                investigation_id=investigation.id,
                investigation_trigger_ref="turn-153-attributed-growth",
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
                investigation_id=investigation.id,
                investigation_trigger_ref="turn-153-existing-attributed",
                investigation_question="Como estes serviços foram enquadrados?",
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
                investigation_id=investigation.id,
                investigation_trigger_ref="turn-153-duplicate",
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
                investigation_id=investigation.id,
                investigation_trigger_ref="turn-153-pagination",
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
                self.tool_result["plan_token"],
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
        metadata={"investigation_id": investigation.id},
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
                self.prepared["plan_token"],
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
        metadata={"turn_id": "turn-153-new-wide"},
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


def test_maestro_prompt_requires_batch_before_selective_deepening_and_one_synthesis():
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
    assert "batch" in prompt.lower()
    assert "um filho por candidato" in prompt.lower()
    assert "motivo" in prompt.lower()
    assert "não resolvidos" in prompt.lower()
    assert "excluídos" in prompt.lower()
    assert "contraditórios" in prompt.lower()
    assert "uma única síntese" in prompt.lower()
    assert "snapshot" in prompt.lower()
    assert "antes de iniciar qualquer filho" in prompt.lower()
    assert "depois dos filhos" in prompt.lower()


def test_selective_fanout_budget_expands_only_after_wide_coverage_is_active():
    policy = InvestigationExecutionPolicy(
        max_child_trajectories_per_turn=1,
        max_selective_child_trajectories_per_wide_turn=4,
    )

    assert policy.child_trajectory_limit(wide_coverage_active=False) == 1
    assert policy.child_trajectory_limit(wide_coverage_active=True) == 4


def test_wide_coverage_request_requires_explicit_deepening_reason_declaration():
    with pytest.raises(TypeError, match="deepening_reasons"):
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id="investigation-153",
            plan_token="plan-153",
            scope_snapshot_id="scope-153",
            results=(),
        )


@pytest.mark.asyncio
async def test_wide_prepare_alone_does_not_unlock_selective_child_fanout():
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
                        args={
                            "TypeName": "deep-document-analysis",
                            "Role": "candidate:1532",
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
        user_message="Compare a população.",
        metadata={"investigation_wide_coverage_plan": object()},
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert decisions[0].allow is False
    assert "batch" in decisions[0].message.lower()


@pytest.mark.asyncio
async def test_selective_child_binds_requested_unit_reason_and_reconciled_state():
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
            calls = (
                ("wide-child-mismatched", "candidate:1533"),
                ("wide-child-resolved", "candidate:1531"),
                ("wide-child-match", "candidate:1532"),
                ("wide-child-reused", "candidate:1532"),
            )
            for call_id, unit in calls:
                decisions.append(
                    await self.config.hooks[0](
                        agy_types.ToolCall(
                            name=agy_types.BuiltinTools.START_SUBAGENT.value,
                            id=call_id,
                            args={
                                "TypeName": "deep-document-analysis",
                                "Role": unit,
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
                scope_snapshot=SimpleNamespace(
                    id="scope-153",
                    candidate_ids=(1531, 1532, 1533),
                )
            ),
            "investigation_wide_coverage_record": {
                "scope_snapshot_id": "scope-153",
                "checkpoint_id": "checkpoint-153",
                "evaluated_candidate_ids": [1531, 1532, 1533],
                "dispositions": {
                    "1531": "resolved",
                    "1532": "contradictory",
                    "1533": "unresolved",
                },
                "deepening_reasons": {
                    "candidate:1531": "stale reason that must not deepen a resolved unit",
                    "candidate:1532": "contradiction after batch coverage"
                },
            },
        },
    )
    runtime = WorkspaceAgentRuntime(
        object(),
        bridge_factory=lambda **_: _Bridge(),
        agent_factory=_Agent,
        investigation_execution_policy=InvestigationExecutionPolicy(
            max_child_trajectories_per_turn=1,
            max_selective_child_trajectories_per_wide_turn=4,
        ),
    )

    _events = [event async for event in runtime.stream_run(context)]

    assert [decision.allow for decision in decisions] == [False, False, True, False]
    assert "reason" in decisions[0].message.lower()
    assert "unresolved" in decisions[1].message.lower() or "contradictory" in decisions[1].message.lower()
    assert "reason" in decisions[3].message.lower()
    assert context.metadata["investigation_wide_accepted_deepening"] == [
        {
            "tool_call_id": "wide-child-match",
            "unit": "candidate:1532",
            "reason": "contradiction after batch coverage",
        }
    ]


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
    plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=scope.id,
        ),
    )

    summary = cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=plan.plan_token,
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


def test_incremental_wide_reconciliation_preserves_prior_scope_states(database):
    db = database()
    _seed(db)
    cases, context, investigation, first, second = _open_with_two_scopes(db)

    first_plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=first.id,
        ),
    )

    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=first_plan.plan_token,
            scope_snapshot_id=first.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1532, WideCoverageDisposition.EXCLUDED),
                WideCoverageUnitResult(1533, WideCoverageDisposition.CONTRADICTORY),
            ),
            deepening_reasons={},
        ),
    )

    second_plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=second.id,
            revisit_reasons={
                1531: InvestigationReassessmentReason.EVIDENCE_CHANGED,
            },
        ),
    )

    summary = cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=second_plan.plan_token,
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


def test_incremental_wide_reconciliation_rejects_historical_overwrite_without_revisit_reason(
    database,
):
    db = database()
    _seed(db)
    cases, context, investigation, first, second = _open_with_two_scopes(db)

    first_plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=first.id,
        ),
    )
    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=first_plan.plan_token,
            scope_snapshot_id=first.id,
            results=(
                WideCoverageUnitResult(1531, WideCoverageDisposition.RESOLVED),
                WideCoverageUnitResult(1532, WideCoverageDisposition.EXCLUDED),
                WideCoverageUnitResult(1533, WideCoverageDisposition.CONTRADICTORY),
            ),
            deepening_reasons={},
        ),
    )

    incremental_plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=second.id,
        ),
    )
    checkpoint_count = db.query(InvestigationCheckpointRow).count()

    with pytest.raises(ValueError, match="autorizado pelo plano"):
        cases.record_wide_coverage(
            db,
            context,
            RecordWideCoverageRequest(
                workspace_id="ws-153",
                investigation_id=investigation.id,
                plan_token=incremental_plan.plan_token,
                scope_snapshot_id=second.id,
                results=(
                    WideCoverageUnitResult(
                        1531, WideCoverageDisposition.CONTRADICTORY
                    ),
                ),
                deepening_reasons={"candidate:1531": "unsupported historical overwrite"},
            ),
        )

    assert db.query(InvestigationCheckpointRow).count() == checkpoint_count
    valid_summary = cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=incremental_plan.plan_token,
            scope_snapshot_id=second.id,
            results=(WideCoverageUnitResult(1534, WideCoverageDisposition.RESOLVED),),
            deepening_reasons={},
        ),
    )
    assert 1531 in valid_summary.resolved_candidate_ids
    assert 1531 not in valid_summary.contradictory_candidate_ids


def test_wide_plan_token_cannot_be_replayed_to_overwrite_newly_historical_result(database):
    db = database()
    _seed(db)
    cases, context, investigation, _first, second = _open_with_two_scopes(db)
    plan = cases.prepare_wide_coverage(
        db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar enquadramento",
            scope_snapshot_id=second.id,
        ),
    )
    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            plan_token=plan.plan_token,
            scope_snapshot_id=second.id,
            results=(WideCoverageUnitResult(1534, WideCoverageDisposition.RESOLVED),),
            deepening_reasons={},
        ),
    )
    checkpoint_count = db.query(InvestigationCheckpointRow).count()

    with pytest.raises(ValueError, match="histórico exige motivo explícito"):
        cases.record_wide_coverage(
            db,
            context,
            RecordWideCoverageRequest(
                workspace_id="ws-153",
                investigation_id=investigation.id,
                plan_token=plan.plan_token,
                scope_snapshot_id=second.id,
                results=(
                    WideCoverageUnitResult(
                        1534, WideCoverageDisposition.CONTRADICTORY
                    ),
                ),
                deepening_reasons={"candidate:1534": "replayed stale plan"},
            ),
        )

    assert db.query(InvestigationCheckpointRow).count() == checkpoint_count


def test_wide_authorization_denials_leave_scope_checkpoint_and_ingestion_untouched(database):
    db = database()
    _seed(db)
    _cases, context, investigation, _first, second = _open_with_two_scopes(db)
    deny = _DenyPolicy()
    denied_cases = InvestigationCases(deny)
    initial_scope_count = db.query(InvestigationScopeSnapshotRow).count()
    initial_checkpoint_count = db.query(InvestigationCheckpointRow).count()
    initial_candidate_count = db.query(WorkspaceCandidate).count()

    with pytest.raises(AuthorizationDenied):
        denied_cases.prepare_wide_coverage(
            db,
            context,
            PrepareWideInvestigationRequest(
                workspace_id="ws-153",
                investigation_id=investigation.id,
                question="Negada antes de ler estado",
            ),
        )
    assert deny.actions[-1] == "investigation.wide_coverage.prepare"
    assert db.query(InvestigationScopeSnapshotRow).count() == initial_scope_count
    assert db.query(InvestigationCheckpointRow).count() == initial_checkpoint_count

    with pytest.raises(AuthorizationDenied):
        denied_cases.record_wide_coverage(
            db,
            context,
            RecordWideCoverageRequest(
                workspace_id="ws-153",
                investigation_id=investigation.id,
                plan_token="denied-plan",
                scope_snapshot_id=second.id,
                results=(),
                deepening_reasons={},
            ),
        )
    assert deny.actions[-1] == "investigation.wide_coverage.record"
    assert db.query(InvestigationScopeSnapshotRow).count() == initial_scope_count
    assert db.query(InvestigationCheckpointRow).count() == initial_checkpoint_count

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(
            db=db,
            workspace_id="ws-153",
            authorization_policy=deny,
            investigation_id=investigation.id,
            investigation_question="Expandir população",
        )
    }
    with patch(
        "app.domain.tools.ProcurementDiscovery.search_contracts",
        side_effect=AssertionError("network acquisition must not run after denial"),
    ) as search:
        with pytest.raises(AuthorizationDenied):
            tools["buscar_pncp"]("serviço técnico")
    search.assert_not_called()
    assert db.query(WorkspaceCandidate).count() == initial_candidate_count
    assert db.query(InvestigationScopeSnapshotRow).count() == initial_scope_count
    assert db.query(InvestigationCheckpointRow).count() == initial_checkpoint_count


def test_concurrent_wide_reconciliations_serialize_before_read_merge_checkpoint(database):
    seed_db = database()
    _seed(seed_db)
    cases, context, investigation, _first, second = _open_with_two_scopes(seed_db)
    first_plan = cases.prepare_wide_coverage(
        seed_db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar concorrência",
            scope_snapshot_id=second.id,
        ),
    )
    second_plan = cases.prepare_wide_coverage(
        seed_db,
        context,
        PrepareWideInvestigationRequest(
            workspace_id="ws-153",
            investigation_id=investigation.id,
            question="Comparar concorrência",
            scope_snapshot_id=second.id,
        ),
    )
    seed_db.close()

    original_checkpoint = cases.checkpoint
    first_at_checkpoint = threading.Event()
    release_first = threading.Event()
    checkpoint_threads: list[str] = []
    checkpoint_threads_lock = threading.Lock()

    def delayed_checkpoint(db, call_context, request):
        if request.reason == "wide_coverage_reconciliation":
            thread_name = threading.current_thread().name
            with checkpoint_threads_lock:
                checkpoint_threads.append(thread_name)
            if thread_name == "wide-first":
                first_at_checkpoint.set()
                assert release_first.wait(5)
        return original_checkpoint(db, call_context, request)

    cases.checkpoint = delayed_checkpoint
    errors: dict[str, BaseException] = {}

    def reconcile(name: str, plan_token: str, disposition: WideCoverageDisposition):
        db = database()
        try:
            cases.record_wide_coverage(
                db,
                context,
                RecordWideCoverageRequest(
                    workspace_id="ws-153",
                    investigation_id=investigation.id,
                    plan_token=plan_token,
                    scope_snapshot_id=second.id,
                    results=(WideCoverageUnitResult(1534, disposition),),
                    deepening_reasons={},
                ),
            )
        except BaseException as exc:  # captured for assertion in the parent thread
            errors[name] = exc
        finally:
            db.close()

    first_thread = threading.Thread(
        target=reconcile,
        args=("first", first_plan.plan_token, WideCoverageDisposition.RESOLVED),
        name="wide-first",
    )
    second_thread = threading.Thread(
        target=reconcile,
        args=("second", second_plan.plan_token, WideCoverageDisposition.CONTRADICTORY),
        name="wide-second",
    )
    first_thread.start()
    assert first_at_checkpoint.wait(5)
    second_thread.start()
    time.sleep(0.2)
    assert checkpoint_threads == ["wide-first"]
    release_first.set()
    first_thread.join(5)
    second_thread.join(5)

    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    assert "first" not in errors
    assert isinstance(errors.get("second"), ValueError)
    assert "histórico exige motivo explícito" in str(errors["second"])
