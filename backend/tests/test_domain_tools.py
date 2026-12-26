import json
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.workspace_context_service import WorkspaceContextService
from app.workspace_core import ReferentialRevisionService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_legacy_stateless_decision_tool_is_not_exposed(db_session):
    ws = Workspace(
        id="ws-test-123",
        descricao_necessidade="Teste HITL Tool",
        criterios_json='{"objeto": "test"}'
    )
    db_session.add(ws)
    db_session.commit()

    tools_dict = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-test-123")}
    assert "solicitar_decisao_usuario" not in tools_dict


def test_only_current_contracts_reach_parent_and_child_runtime(db_session):
    from unittest.mock import MagicMock
    from google.antigravity.tools.tool_runner import ToolWithSchema
    from app.domain.agent_contract import AgentInputContext
    from app.domain.maestro_tool_schema import tool_schema
    from app.services.maestro_agent import MaestroAgentService, WorkspaceAgentRuntime
    from app.workspace_core import ExecutionContext

    ws = Workspace(id="ws-current-catalog", descricao_necessidade="Elevadores", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos",
        descricao_necessidade="Elevadores", criterios={}, maestro_instructions="",
        user_message="Pesquise preços", metadata={"turn_id": "turn-catalog"},
    )
    service = MaestroAgentService(MagicMock())
    tools = service._create_isolated_domain_tools(
        sessionmaker(bind=db_session.get_bind()), context, ExecutionContext.http(ws.id),
    )
    expected_child = {
        "contratacoes_listar", "contratacao_detalhes", "itens_referencia_listar",
        "documentos_listar", "documento_ler", "pncp_expandir", "precos_consultar",
        "precos_salvar", "precos_observacao_excluir_registro_indevido",
    }
    expected_parent = expected_child | {
        "pergunta_iniciar", "progresso_consultar", "progresso_registrar", "pergunta_concluir",
        "criterios_analise_consultar", "criterios_analise_salvar",
    }
    assert {tool.__name__ for tool in tools} == expected_parent
    assert len(tools) == len(expected_parent)
    assert all(isinstance(tool, ToolWithSchema) for tool in tools)
    for tool in tools:
        assert tool.fn.input_schema["properties"].keys() == tool_schema(tool.__name__)["properties"].keys()

    parent_prompt = service.build_system_prompt(context).sections[1].content
    for capability in ("pesquisa_precos", "benchmarking"):
        child = WorkspaceAgentRuntime._deep_analysis_subagent(tools, capability=capability)
        assert {tool.__name__ for tool in child.tools} == expected_child
        assert all(any(tool is parent for parent in tools) for tool in child.tools)
        assert "registro.avaliacoes[].conversao" in child.system_instructions.sections[0].content
        assert "precos_base_transformar" not in child.system_instructions.sections[0].content
    assert "registro.avaliacoes[].conversao" in parent_prompt
    assert "precos_base_transformar" not in parent_prompt


def test_price_contract_catalog_is_qualitative_without_percentage_or_freeze(db_session):
    from google.antigravity.connections.local.interactions_config_converter import (
        callable_to_function_tool_dict,
    )
    from app.domain.maestro_tool_schema import tool_schema

    ws = Workspace(id="ws-percent-contract", descricao_necessidade="Elevadores", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    tools = {
        t.__name__: t
        for t in create_domain_tools(db_session, ws.id)
    }
    assert {
        "precos_salvar",
        "precos_observacao_excluir_registro_indevido",
    } <= set(tools)
    assert {
        "precos_base_transformar",
        "precos_observacao_registrar",
        "registrar_observacao_preco",
        "registrar_comparabilidade_preco",
        "transformar_base_preco",
        "consultar_pesquisa_precos",
        "buscar_evidencias_preco",
        "gerar_relatorio_art23",
    }.isdisjoint(tools)
    assert not any("freeze" in name or "congel" in name for name in tools)

    declaration = callable_to_function_tool_dict(tools["precos_salvar"])
    serialized = json.dumps(declaration, ensure_ascii=False)
    assert "score_percent" not in serialized
    assert '"score"' not in serialized
    assert "0 a 100" not in serialized
    canonical_schema = json.dumps(
        tool_schema("precos_salvar", "input"),
        ensure_ascii=False,
    )
    assert '"grau"' in canonical_schema
    assert '"conversao"' in canonical_schema
    assert "score_percent" not in canonical_schema


def test_price_public_http_surface_has_no_freeze_or_conversion_acceptance_routes():
    from app.api.price_evidence_endpoints import router as price_router
    from app.api.workspace_endpoints import router as workspace_router

    routes = {
        route.path
        for router in (price_router, workspace_router)
        for route in router.routes
    }
    assert not any("price-evidence/freeze" in path for path in routes)
    assert not any("frozen-reports" in path for path in routes)
    assert not any(
        "price-basis-transformations" in path and path.endswith("/accept")
        for path in routes
    )

def test_contratacoes_listar_scopes_by_workspace(db_session):
    ws1 = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    ws2 = Workspace(id="ws-2", descricao_necessidade="WS 2", criterios_json="{}")
    db_session.add_all([ws1, ws2])
    db_session.commit()

    cand1 = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    cand2 = WorkspaceCandidate(workspace_id="ws-2", numero_controle_pncp="222", orgao_nome="Org 2")
    db_session.add_all([cand1, cand2])
    db_session.commit()

    tools1 = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    cands_ws1 = tools1["contratacoes_listar"]("contratacoes", None, None, {"limite": 50, "continuacao": None})["dados"]["itens"]

    assert len(cands_ws1) == 1
    assert cands_ws1[0]["numero_pncp"] == "111"


def test_contratacoes_listar_has_bounded_pages(db_session):
    ws = Workspace(id="ws-large", descricao_necessidade="WS grande", criterios_json="{}")
    db_session.add(ws)
    db_session.add_all(
        [
            WorkspaceCandidate(
                workspace_id=ws.id,
                numero_controle_pncp=f"pncp-{index:03d}",
                orgao_nome=f"Órgão {index:03d}",
            )
            for index in range(75)
        ]
    )
    db_session.commit()

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    first = tools["contratacoes_listar"]("contratacoes", None, None, {"limite": 50, "continuacao": None})["dados"]
    second = tools["contratacoes_listar"](
        "contratacoes", None, None, {"limite": 50, "continuacao": first["colecao"]["continuacao"]},
    )["dados"]
    first_page, second_page = first["itens"], second["itens"]

    assert len(first_page) == 50
    assert len(second_page) == 25
    assert {row["referencia"] for row in first_page}.isdisjoint(
        {row["referencia"] for row in second_page}
    )


def test_canonical_user_exclusion_survives_quick_viability_state_in_tool_and_directory(db_session):
    ws = Workspace(id="ws-mixed-decisions", descricao_necessidade="WS", criterios_json="{}")
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=ws.id,
        numero_controle_pncp="mixed-decisions",
    )
    db_session.add_all([ws, candidate])
    db_session.commit()

    decisions = CandidateDecisionService()
    decisions.record_quick_viability(
        db_session, ws.id, candidate.id, "discarded", "Situação terminal"
    )
    decisions.set_user_disposition(
        db_session,
        ws.id,
        candidate.id,
        "excluded",
        "Fora do escopo confirmado",
        "user-1",
        "rev-1",
    )

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    listed = tools["contratacoes_listar"]("contratacoes", None, None, {"limite": 50, "continuacao": None})["dados"]["itens"]
    assert listed[0]["referencia"] == f"@candidate-{candidate.id}"

    context = WorkspaceContextService().build_workspace_turn_context(db_session, ws.id)
    projection = context.directory.candidates[0].to_dict()
    assert projection["user_disposition"] == "excluded"
    assert projection["quick_viability"] == "discarded"


def test_price_contract_report_statistics_use_qualitative_primary_sample(
    db_session, qualitative_assessment,
):
    ws = Workspace(
        id="ws-1",
        descricao_necessidade="WS 1",
        criterios_json=json.dumps({
            "entry_reference": {"unidade": "UN", "quantidade": 1},
        }),
    )
    cands = [
        WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp=f"pncp_{i}",
            analise_profunda_status="analyzed",
            valor_estimado=999999.0,
        )
        for i in range(5)
    ]
    db_session.add(ws)
    db_session.add_all(cands)
    db_session.commit()

    from app.workspace_core.referential import ReferentialRevisionService

    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db_session, ws.id, "rev-1", actor="test",
    )
    evidence_service = PriceEvidenceService()
    for i, (candidate, value) in enumerate(
        zip(cands, [1000.0, 1200.0, 1500.0, 1800.0, 2000.0])
    ):
        observation = evidence_service.create_observation(
            db_session,
            ws.id,
            candidate.id,
            source_identity=f"source-{i}",
            source_reference=f"source-{i}/record",
            item_key="item-1",
            description="Item de teste",
            quantity=1,
            unit="UN",
            unit_price=value,
            total_price=value,
            evidence_quote=f"Item de teste — R$ {value}",
            evidence_page=1,
            verification_state="verified",
        )
        qualitative_assessment(
            evidence_service, db_session, ws.id, observation.id,
            "rev-1", "rev-1:scope",
        )

    tools = {
        t.__name__: t
        for t in create_domain_tools(
            db=db_session,
            workspace_id=ws.id,
            referential_revision="rev-1",
        )
    }
    result = tools["precos_consultar"](
        visao="relatorio",
        alvos=None,
        contratacao=None,
        observacao=None,
        pagina={"limite": 50, "continuacao": None},
        transformacao=None,
        incluir_historico=False,
    )
    report = result["dados"]["relatorios"][0]
    stats = report["estatisticas"]

    assert stats["quantidade"] == 5
    assert stats["media"] == 1500.0
    assert stats["mediana"] == 1500.0
    assert stats["p25"] == 1100.0
    assert stats["p75"] == 1900.0


def test_price_contract_report_ignores_candidate_estimates_without_price_evidence(db_session):
    ws = Workspace(id="ws-legacy-report", descricao_necessidade="WS 1", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="legacy-1",
        analise_profunda_status="analyzed",
        valor_estimado=12345.0,
        analise_profunda_json=json.dumps({
            "valores_encontrados": True,
            "valor_global_estimado": 12345.0,
        }),
    )
    db_session.add_all([ws, candidate])
    db_session.commit()

    from app.workspace_core.referential import ReferentialRevisionService

    referentials = ReferentialRevisionService(CandidateDecisionService())
    referentials.confirm_revision(db_session, ws.id, "rev-1", actor="test")

    tools = {
        t.__name__: t
        for t in create_domain_tools(
            db=db_session,
            workspace_id=ws.id,
            referential_revision="rev-1",
        )
    }
    result = tools["precos_consultar"](
        visao="relatorio",
        alvos=None,
        contratacao=None,
        observacao=None,
        pagina={"limite": 50, "continuacao": None},
        transformacao=None,
        incluir_historico=False,
    )
    report = result["dados"]["relatorios"][0]

    assert report["estatisticas"]["quantidade"] == 0
    assert report["estatisticas"]["media"] is None
    assert report["observacoes_incluidas"] == []
