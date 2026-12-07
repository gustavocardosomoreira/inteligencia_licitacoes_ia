"""Price research through the public, scoped agent-tool interface."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.tools import InvestigationToolContext, create_scoped_domain_tools


@pytest.fixture
def source_workspace(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'source-tools.db').as_posix()}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add(Workspace(
            id="source-tools",
            descricao_necessidade="Manutenção mensal de elevadores",
            criterios_json=json.dumps({
                "objeto": "Manutenção mensal de elevadores",
                "entry_reference": {"unidade": "conjunto/mês", "quantidade": 30},
            }),
        ))
        db.commit()
        from app.services.candidate_decision_service import CandidateDecisionService
        from app.workspace_core import ReferentialRevisionService

        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, "source-tools", "rev-source", actor="test",
        )
    yield sessions
    engine.dispose()


def test_price_research_catalog_admits_agent_interpretation_without_nested_inference(source_workspace):
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        source_workspace, "source-tools",
    )}

    assert "registrar_observacao_preco" in tools
    assert "consultar_pesquisa_precos" in tools
    assert "extrair_tabela_de_precos" not in tools
    assert "comparar_candidato" not in tools


def test_price_state_read_bootstraps_investigation_for_terminal_synthesis(source_workspace):
    published = {}
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        source_workspace,
        "source-tools",
        referential_revision="rev-source",
        investigation_context=InvestigationToolContext(
            trigger_ref="turn-new-price-research",
            question="Continue a pesquisa de preços deste Workspace.",
            investigation_id_callback=lambda value: published.__setitem__("id", value),
            investigation_capability_callback=lambda value: published.__setitem__(
                "capability", value
            ),
        ),
    )}

    overview = tools["consultar_pesquisa_precos"]()

    assert overview["view"] == "summary"
    assert published["id"]
    assert published["capability"] == "pesquisa_precos"
    synthesis = tools["registrar_sintese_pesquisa_precos"]([])
    assert synthesis["investigation_id"] == published["id"]
    assert synthesis["canonical_finding_ids"] == []


def test_native_child_receives_the_same_source_admission_and_resume_operations(source_workspace):
    from app.services.maestro_agent import WorkspaceAgentRuntime

    parent_tools = create_scoped_domain_tools(source_workspace, "source-tools")
    child = WorkspaceAgentRuntime._deep_analysis_subagent(
        parent_tools, capability="pesquisa_precos",
    )
    names = {tool.__name__ for tool in child.tools}

    assert {"ler_documento", "registrar_observacao_preco", "consultar_pesquisa_precos",
            "registrar_comparabilidade_preco", "transformar_base_preco"} <= names


@pytest.fixture
def admitted_document(source_workspace, tmp_path):
    from reportlab.pdfgen import canvas
    from app.db.workspace_models import WorkspaceCandidate
    from app.procurement.document_sources import DocumentSourceStore
    from app.services.pdf_extraction import extrair_de_arquivo

    path = tmp_path / "elevators.pdf"
    pdf = canvas.Canvas(str(path))
    for index, line in enumerate([
        "Proposta de precos. Manutencao mensal do conjunto de 2 elevadores.",
        "Valor mensal R$ 3.200,00. Valor anual R$ 38.400,00.",
        "Valor para 30 meses R$ 96.000,00. Escopo: manutencao preventiva e corretiva.",
    ]):
        pdf.drawString(40, 760 - index * 20, line)
    pdf.save()
    with source_workspace() as db:
        candidate = WorkspaceCandidate(
            workspace_id="source-tools", numero_controle_pncp="source-contract",
            title="Manutenção dos dois elevadores",
        )
        db.add(candidate)
        db.commit()
        candidate_id = candidate.id
    sources = DocumentSourceStore(tmp_path)
    snapshot = sources.publish(
        workspace_id="source-tools", candidate_id=candidate_id,
        source={"source_identity": "pncp:source-contract:contrato:contract:4",
                "arquivo_id": 4, "source_type": "contrato",
                "source_entity_id": "contract", "source_document_name": "Proposta de preços",
                "numero_controle_pncp": "source-contract"},
        extraction=extrair_de_arquivo(str(path)), pdf_path=str(path),
    )

    class InferenceMustNotRun:
        def invoke(self, *args, **kwargs):
            raise AssertionError("Source admission must not call another LLM")

        with_structured_output = invoke

    def tools_for(store=sources, workspace="source-tools"):
        return {tool.__name__: tool for tool in create_scoped_domain_tools(
            source_workspace, workspace, referential_revision="rev-source",
            router_llm=InferenceMustNotRun(), document_source_store=store,
        )}

    read = tools_for()["ler_documento"](source_ref=snapshot["source_ref"])
    proposal = {
        "item_key": "monthly-maintenance", "observation_level": "lot",
        "description": "Serviço mensal para conjunto de dois elevadores",
        "price_basis": "homologated", "unit": "conjunto/mês",
        "quantity": None, "unit_price": None, "total_price": 3200,
        "passage_ids": [part["passage_id"] for part in read["trechos_selecionados"]],
    }
    return sources, snapshot["source_ref"], proposal, tools_for, tmp_path


def test_read_source_and_register_price_without_another_model_call(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()

    recorded = tools["registrar_observacao_preco"](source_ref, proposal)

    assert recorded["status"] == "recorded"
    observation = recorded["observation"]
    assert observation["total_price"] == 3200
    assert observation["unit_price"] is None
    assert observation["quantity"] is None
    assert observation["source_document_id"] == "4"
    assert "3.200,00" in observation["evidence_quote"]
    progress = recorded["research_state"]
    assert progress["targets"][0]["direct_valid_observations"] == 0
    assert progress["targets"][0]["terminal_state"] == "open"
    state = tools["consultar_pesquisa_precos"](include_observations=True)
    assert [item["id"] for item in state["observations"]] == [recorded["observation_id"]]
    assert state["targets"][0]["description"] == "Manutenção mensal de elevadores"
    assert state["research_state"]["targets"][0]["terminal_state"] == "open"


def test_price_research_overview_is_compact_until_observation_detail_is_requested(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    recorded = tools["registrar_observacao_preco"](source_ref, proposal)

    overview = tools["consultar_pesquisa_precos"]()

    assert overview["view"] == "summary"
    assert "observations" not in overview
    assert "targets" not in overview
    assert overview["research_state"]["targets"][0]["direct_valid_observations"] == 0

    detail = tools["consultar_pesquisa_precos"](include_observations=True)

    assert detail["view"] == "observations"
    assert [item["id"] for item in detail["observations"]] == [recorded["observation_id"]]


def test_unknown_unit_requests_more_reading_without_losing_complete_prices(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()

    pending = tools["registrar_observacao_preco"](source_ref, {**proposal, "unit": None})
    assert pending["status"] == "needs_more_evidence"
    assert pending["pending_fields"] == ["unit"]
    assert pending["observation_id"] is None
    assert tools["consultar_pesquisa_precos"](include_observations=True)["observations"] == []

    complete = tools["registrar_observacao_preco"](source_ref, proposal)
    assert complete["status"] == "recorded"
    still_pending = tools["registrar_observacao_preco"](source_ref, {**proposal, "unit": None})
    assert still_pending["status"] == "needs_more_evidence"
    assert [item["id"] for item in tools["consultar_pesquisa_precos"](include_observations=True)["observations"]] == [
        complete["observation_id"],
    ]


def test_new_conversation_reuses_a_durable_source_and_the_same_observation_id(admitted_document):
    from app.procurement.document_sources import DocumentSourceStore

    _, source_ref, proposal, tools_for, tmp_path = admitted_document
    first = tools_for()["registrar_observacao_preco"](source_ref, proposal)
    resumed_tools = tools_for(DocumentSourceStore(tmp_path))

    resumed = resumed_tools["registrar_observacao_preco"](source_ref, proposal)

    assert resumed["status"] == "already_recorded"
    assert resumed["observation_id"] == first["observation_id"]
    assert len(resumed_tools["consultar_pesquisa_precos"](include_observations=True)["observations"]) == 1


def test_fabricated_passage_is_rejected_without_creating_a_price(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()

    rejected = tools["registrar_observacao_preco"](
        source_ref, {**proposal, "passage_ids": ["invented-or-another-document"]},
    )

    assert rejected["status"] == "rejected"
    assert tools["consultar_pesquisa_precos"](include_observations=True)["observations"] == []


def test_assessed_source_price_reaches_the_report_with_the_confirmed_quantity(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    target = tools["consultar_pesquisa_precos"](include_observations=True)["targets"][0]
    # The source explicitly quotes a monthly price for the entire set. This
    # does not infer a price per elevator or manufacture a quantity of one.
    recorded = tools["registrar_observacao_preco"](
        source_ref, {**proposal, "unit_price": 3200, "total_price": None},
    )
    assessed = tools["registrar_comparabilidade_preco"](
        recorded["observation_id"], target["key"], 95,
        "Mesma manutenção mensal de um conjunto de dois elevadores.",
        "same_basis", True,
    )
    assert assessed["status"] == "sucesso"
    progress = assessed["research_state"]["focused_target"]
    assert progress["reference_target_key"] == target["key"]
    assert progress["direct_valid_observations"] == 1
    assert progress["distinct_valid_sources"] == 1
    assert progress["terminal_state"] == "open"

    report = tools["gerar_relatorio_art23"](reference_target_key=target["key"])

    assert report["status"] == "insufficient_sample"
    assert report["reference_target_key"] == target["key"]
    assert report["mediana"] == 3200
    assert report["research_quantity"] == 30
    assert report["estimated_total"] == 96000
    assert report["total_analisados"] == 1
    assert report["limitation"]
    assert [row["observation_id"] for row in report["observations"]] == [recorded["observation_id"]]
    assert "evidence_quote" not in json.dumps(report)


def test_report_does_not_mix_different_confirmed_targets(source_workspace):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core import ReferentialRevisionService

    with source_workspace() as db:
        workspace = db.get(Workspace, "source-tools")
        workspace.criterios_json = json.dumps({"entry_reference": {"itens": [
            {"descricao": "Manutenção de elevador", "unidade": "mês", "quantidade": 12},
            {"descricao": "Peça sobressalente", "unidade": "unidade", "quantidade": 3},
        ]}})
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, "source-tools", "rev-2", actor="test",
        )
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        source_workspace, "source-tools", referential_revision="rev-2",
    )}
    result = tools["gerar_relatorio_art23"]()
    assert result["status"] == "needs_target"
    assert len(result["targets"]) == 2


@pytest.mark.asyncio
async def test_real_agy_schema_and_dispatch_accept_null_source_facts(admitted_document):
    from google.antigravity.connections.local.local_connection import callable_to_tool_proto
    from google.antigravity.tools.tool_runner import ToolRunner

    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    runner = ToolRunner(tools=list(tools.values()))
    proto = callable_to_tool_proto(tools["registrar_observacao_preco"], tool_runner=runner)
    schema = json.loads(proto.parameters_json_schema)
    assert set(schema["required"]) == {"source_ref", "observacao"}
    assert "passage_ids" in schema["properties"]["observacao"]["properties"]

    recorded = await runner.execute(
        "registrar_observacao_preco", source_ref=source_ref, observacao=proposal,
    )
    assert recorded["status"] == "recorded"
    assert recorded["observation"]["quantity"] is None
    resumed = await runner.execute("consultar_pesquisa_precos", include_observations=True)
    assert resumed["observations"][0]["id"] == recorded["observation_id"]



def test_price_basis_transformation_returns_refreshed_canonical_research_state(admitted_document):
    _, source_ref, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    target = tools["consultar_pesquisa_precos"](include_observations=True)["targets"][0]
    recorded = tools["registrar_observacao_preco"](
        source_ref,
        {
            **proposal,
            "unit": "GLOBAL",
            "unit_price": None,
            "total_price": 96000,
        },
    )
    assessed = tools["registrar_comparabilidade_preco"](
        recorded["observation_id"],
        target["key"],
        95,
        "O documento comprova o valor global e o período de 30 meses.",
        "derived_from_global",
        True,
    )
    transformed = tools["transformar_base_preco"](
        recorded["observation_id"],
        assessed["assessment"]["id"],
        "derived_from_global",
        "valor global",
        "conjunto/mês",
        "total_price",
        [
            {
                "name": "período",
                "value": 30,
                "unit": "meses",
                "evidence": {"quote": recorded["observation"]["evidence_quote"]},
            }
        ],
        "Divide o valor global comprovado pelo período comprovado de 30 meses.",
    )

    assert transformed["status"] == "sucesso"
    progress = transformed["research_state"]["targets"][0]
    assert progress["reference_target_key"] == target["key"]
    assert progress["direct_valid_observations"] == 1
    assert progress["distinct_valid_sources"] == 1
