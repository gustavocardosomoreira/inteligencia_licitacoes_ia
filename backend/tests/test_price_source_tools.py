"""Price research through the public, scoped agent-tool interface."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.tools import InvestigationToolContext, create_scoped_domain_tools
from app.investigation.persistence import WorkspaceInvestigation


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

    assert {
        "precos_consultar",
        "precos_salvar",
        "precos_observacao_excluir_registro_indevido",
    } <= set(tools)
    assert {
        "precos_observacao_salvar",
        "precos_comparabilidade_registrar",
        "registrar_observacao_preco",
        "consultar_pesquisa_precos",
        "registrar_comparabilidade_preco",
        "transformar_base_preco",
        "precos_base_transformar",
        "gerar_relatorio_art23",
        "extrair_tabela_de_precos",
        "comparar_candidato",
    }.isdisjoint(tools)


def test_native_child_receives_the_same_source_admission_and_resume_operations(source_workspace):
    from app.services.maestro_agent import WorkspaceAgentRuntime

    parent_tools = create_scoped_domain_tools(
        source_workspace, "source-tools",
    )
    child = WorkspaceAgentRuntime._deep_analysis_subagent(
        parent_tools, capability="pesquisa_precos",
    )
    names = {tool.__name__ for tool in child.tools}

    assert {
        "documento_ler",
        "precos_salvar",
        "precos_consultar",
    } <= names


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

    read = tools_for()["documento_ler"](documento=snapshot["source_ref"], selecao={"tipo": "inicio"})["dados"]
    proposal = {
        "item_key": "monthly-maintenance", "observation_level": "lot",
        "description": "Serviço mensal para conjunto de dois elevadores",
        "price_basis": "homologated", "unit": "conjunto/mês",
        "quantity": None, "unit_price": None, "total_price": 3200,
        "passage_ids": [part["referencia"] for part in read["trechos"]],
    }
    return sources, snapshot["source_ref"], proposal, tools_for, tmp_path


def test_qualitative_price_contract_preserves_explicit_selection(admitted_document, source_workspace):
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema

    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()

    def call(name, **arguments):
        result = tools[name](**arguments)
        Draft202012Validator(tool_schema(name, "output")).validate(result)
        return result

    def consult():
        return call("precos_consultar", visao="relatorio", alvos=None, contratacao=None,
                    observacao=None, pagina={"limite": 50, "continuacao": None},
                    transformacao=None, incluir_historico=False)["dados"]

    initial = consult()
    target = initial["alvos"][0]["alvo"]
    summary = call("precos_consultar", visao="resumo", alvos=None, contratacao=None,
                   observacao=None, pagina={"limite": 5.0, "continuacao": None},
                   transformacao=None, incluir_historico=False)
    assert summary["dados"]["escala_ativa"] == initial["escala_ativa"]
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="conjunto/mês", quantidade=None, preco_unitario=3200,
                preco_total=None, data_preco=None)
    rejected = call("precos_salvar", registro=dict(operacao="registrar", observacao={**fact, "trechos": ["inventado"]}))
    assert rejected["estado"] == "rejeitado"
    rejected_target = call("precos_salvar", registro=dict(operacao="registrar", observacao={**fact, "item_fonte": target}))
    assert rejected_target["impedimentos"][0]["codigo"] == "item_fonte_invalido"
    admitted = call("precos_salvar", registro=dict(operacao="registrar", observacao=fact))
    assert admitted["estado"] == "parcial"
    observation = admitted["dados"]["observacao"]["referencia"]
    unassessed = call("precos_consultar", visao="observacoes", alvos=[target], contratacao=None,
                      observacao=None, pagina={"limite": 5, "continuacao": None},
                      transformacao=None, incluir_historico=False)["dados"]
    assert unassessed["observacoes"][0]["referencia"] == observation
    assert unassessed["avaliacoes"] == []
    assert call("precos_salvar", registro=dict(operacao="registrar", observacao=fact))["dados"]["observacao"]["referencia"] == observation
    evaluation = dict(alvo=target, grau="Alta", justificativa="Mesma manutenção mensal do conjunto; conferir a fonte.",
                      uso="complementar",
                      unidade_compreendida=True, relacao_base="mesma_base", escala=initial["escala_ativa"]["referencia"])
    wrong_scale = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "escala": "inventada"}, "substitui": None}]))
    error = wrong_scale["impedimentos"][0]
    assert error["codigo"] == "escala_invalida"
    assert initial["escala_ativa"]["referencia"] in error["mensagem"]
    assert "Alta" in error["mensagem"]
    assert "precos_consultar" in error["recuperacao"]
    assessed = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**evaluation, "substitui": None}]))
    assert assessed["dados"]["avaliacoes"][0]["uso_solicitado"] == "complementar"
    assert consult()["relatorios"][0]["estatisticas"]["quantidade"] == 0
    revised = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "uso": "principal", "justificativa": "Mesma manutenção mensal do conjunto. Preço mensal comprovado."}, "substitui": assessed["dados"]["avaliacoes"][0]["avaliacao"]}]))
    assert revised["dados"]["avaliacoes"][0]["apta_ao_calculo"]
    report = consult()["relatorios"][0]
    assert report["observacoes_incluidas"] == [observation]
    assert report["estatisticas"]["mediana"] == 3200
    history = call("precos_consultar", visao="observacoes", alvos=[target], contratacao=None,
                   observacao=observation, pagina={"limite": 5, "continuacao": None},
                   transformacao=None, incluir_historico=True)["dados"]
    assert {row["referencia"] for row in history["avaliacoes"]} == {
        assessed["dados"]["avaliacoes"][0]["avaliacao"], revised["dados"]["avaliacoes"][0]["avaliacao"],
    }
    with source_workspace() as db:
        from app.services.report_service import ReportService

        report_service = ReportService()
        projection = report_service.compilar_dados_candidatos(
            db, "source-tools", reference_target_key="rev-source:scope",
        )["price_evidence"]
        assert projection["primary_statistics"]["median"] == 3200
        assert db.query(WorkspaceInvestigation).count() == 0


def test_price_evaluation_accepts_semantic_fields_without_legacy_fields(admitted_document):
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema

    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    query = dict(visao="resumo", alvos=None, contratacao=None, observacao=None,
                 pagina={"limite": 5, "continuacao": None}, transformacao=None,
                 incluir_historico=False)
    summary = tools["precos_consultar"](**query)["dados"]
    target = summary["alvos"][0]["alvo"]
    evaluation = dict(alvo=target, escala=summary["escala_ativa"]["referencia"], grau="Alta",
                      uso="principal", justificativa="Mesmo serviço mensal e mesma unidade.",
                      unidade_compreendida=True, relacao_base="mesma_base")
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="conjunto/mês", quantidade=None, preco_unitario=3200,
                preco_total=None, data_preco=None)
    validator = Draft202012Validator(tool_schema("precos_salvar", "input"))
    removed_fields = (("justificativa_uso", "Seleção principal."), ("dimensoes", []), ("diferencas", []))
    register = dict(registro=dict(operacao="registrar", observacao=fact, avaliacoes=[evaluation]))
    validator.validate(register)
    for field, value in removed_fields:
        legacy = {**evaluation, field: value}
        assert not validator.is_valid(dict(registro={**register["registro"], "avaliacoes": [legacy]}))

    saved = tools["precos_salvar"](**register)
    output_validator = Draft202012Validator(tool_schema("precos_salvar", "output"))
    output_validator.validate(saved)
    observation = saved["dados"]["observacao"]["referencia"]
    assessment = saved["dados"]["avaliacoes"][0]["avaliacao"]
    details = saved["dados"]["avaliacoes"][0]["detalhes"]["avaliacao"]
    assert {key: details[key] for key in evaluation} == evaluation
    assert {"justificativa_uso", "dimensoes", "diferencas"}.isdisjoint(details)
    saved_evaluation = saved["dados"]["avaliacoes"][0]
    for field, value in removed_fields:
        invalid_details = {**saved_evaluation["detalhes"], "avaliacao": {**details, field: value}}
        invalid_evaluation = {**saved_evaluation, "detalhes": invalid_details}
        assert not output_validator.is_valid({
            **saved, "dados": {**saved["dados"], "avaliacoes": [invalid_evaluation]},
        })
    reevaluate = dict(registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{
        **evaluation, "justificativa": "Mesmo serviço e unidade, conferidos novamente.", "substitui": assessment,
    }]))
    validator.validate(reevaluate)
    for field, value in removed_fields:
        legacy = {**reevaluate["registro"]["avaliacoes"][0], field: value}
        assert not validator.is_valid(dict(registro={**reevaluate["registro"], "avaliacoes": [legacy]}))
    revised = tools["precos_salvar"](**reevaluate)
    Draft202012Validator(tool_schema("precos_salvar", "output")).validate(revised)
    assert revised["dados"]["avaliacoes"][0]["avaliacao"] == assessment
    assert revised["dados"]["avaliacoes"][0]["apta_ao_calculo"]


def test_legacy_price_evaluation_remains_readable_without_exposing_removed_fields(
    admitted_document, source_workspace,
):
    from jsonschema import Draft202012Validator
    from app.db.price_evidence_models import PriceComparabilityAssessment
    from app.domain.maestro_tool_schema import tool_schema

    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    query = dict(visao="relatorio", alvos=None, contratacao=None, observacao=None,
                 pagina={"limite": 5, "continuacao": None}, transformacao=None,
                 incluir_historico=True)
    initial = tools["precos_consultar"](**query)["dados"]
    evaluation = dict(alvo=initial["alvos"][0]["alvo"], escala=initial["escala_ativa"]["referencia"],
                      grau="Baixa", uso="fora", justificativa="Objeto distinto do alvo.",
                      unidade_compreendida=True, relacao_base="mesma_base")
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="conjunto/mês", quantidade=None, preco_unitario=3200,
                preco_total=None, data_preco=None)
    saved = tools["precos_salvar"](registro=dict(operacao="registrar", observacao=fact, avaliacoes=[evaluation]))
    assessment_id = saved["dados"]["avaliacoes"][0]["avaliacao"]
    with source_workspace() as db:
        row = db.get(PriceComparabilityAssessment, assessment_id)
        payload = json.loads(row.qualitative_json)
        row.qualitative_json = json.dumps({
            **payload, "justificativa_uso": "Objeto distinto.",
            "dimensoes": [{"aspecto": "objeto", "avaliacao": "distinto", "justificativa": "Outro serviço."}],
            "diferencas": ["Outro serviço."],
        })
        db.commit()

    result = tools["precos_consultar"](**query)
    Draft202012Validator(tool_schema("precos_consultar", "output")).validate(result)
    details = result["dados"]["avaliacoes"][0]
    assert details["referencia"] == assessment_id
    assert details["avaliacao"]["grau"] == "Baixa"
    assert details["avaliacao"]["uso"] == "fora"
    assert details["avaliacao"]["justificativa"] == "Objeto distinto do alvo.\nOutro serviço."
    assert {"justificativa_uso", "dimensoes", "diferencas"}.isdisjoint(details["avaliacao"])
    assert result["dados"]["relatorios"][0]["estatisticas"]["quantidade"] == 0
    assert result["dados"]["relatorios"][0]["exclusoes"][0]["motivo"] == "Objeto distinto."
    with source_workspace() as db:
        stored = json.loads(db.get(PriceComparabilityAssessment, assessment_id).qualitative_json)
        assert stored["justificativa_uso"] == "Objeto distinto."
        assert stored["diferencas"] == ["Outro serviço."]


def test_qualitative_contract_uses_confirmed_custom_scale_and_independent_targets(
    admitted_document, source_workspace,
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core import ReferentialRevisionService

    store, document, proposal, _, _ = admitted_document
    with source_workspace() as db:
        workspace = db.get(Workspace, "source-tools")
        workspace.criterios_json = json.dumps({
            "entry_reference": {"itens": [
                {"descricao": "Manutenção de dois elevadores", "unidade": "conjunto/mês", "quantidade": 30},
                {"descricao": "Fornecimento de motor", "unidade": "unidade", "quantidade": 1},
            ]},
            "escala_comparabilidade": {
                "nome": "Aderência ao escopo",
                "justificativa": "Distinguir serviço de fornecimento.",
                "categorias": [
                    {"rotulo": "Correspondente", "significado": "Mesmo serviço e base."},
                    {"rotulo": "Outro escopo", "significado": "Objeto diferente."},
                ],
            },
        })
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, "source-tools", "rev-custom", actor="test",
        )
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        source_workspace, "source-tools", referential_revision="rev-custom",
        document_source_store=store,
    )}

    def consult():
        return tools["precos_consultar"](
            visao="relatorio", alvos=None, contratacao=None, observacao=None,
            pagina={"limite": 10, "continuacao": None}, transformacao=None,
            incluir_historico=False,
        )["dados"]

    initial = consult()
    scale = initial["escala_ativa"]
    assert scale["nome"] == "Aderência ao escopo"
    fact = dict(
        documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
        nivel="lote", descricao=proposal["description"], base_preco="homologado",
        unidade="conjunto/mês", quantidade=None, preco_unitario=3200,
        preco_total=None, data_preco=None,
    )
    observation = tools["precos_salvar"](registro=dict(operacao="registrar", observacao=fact))["dados"]["observacao"]["referencia"]
    first, second = [row["alvo"] for row in initial["alvos"]]
    evaluation = dict(
        alvo=first, grau="Correspondente",
        justificativa="Mesmo serviço mensal para dois elevadores.",
        uso="principal", unidade_compreendida=True,
        relacao_base="mesma_base", escala=scale["referencia"],
    )
    record = tools["precos_salvar"]
    assert record(registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "grau": "Alta"}, "substitui": None}]))["estado"] == "rejeitado"
    assert record(registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**evaluation, "substitui": None}]))["dados"]["avaliacoes"][0]["apta_ao_calculo"]
    other = {**evaluation, "alvo": second, "grau": "Outro escopo", "uso": "fora",
             "justificativa": "Objeto distinto. Manutenção não é fornecimento de motor."}
    assert record(registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**other, "substitui": None}]))["dados"]["avaliacoes"][0]["uso_solicitado"] == "fora"
    result = consult()
    assert result["escala_ativa"] == scale
    reports = {row["alvo"]: row for row in result["relatorios"]}
    assert reports[first]["observacoes_incluidas"] == [observation]
    assert reports[second]["estatisticas"]["quantidade"] == 0
    assert reports[second]["estatisticas"]["media"] is None
    assert reports[second]["exclusoes"] == [{"observacao": observation, "motivo": other["justificativa"]}]

    missing_reassessment = tools["precos_salvar"](registro=dict(operacao="corrigir", observacao={**fact, "quantidade": 1, "preco_unitario": 3300, "data_preco": "2026-11-02"}, referencia=observation, avaliacoes=[]))
    assert missing_reassessment["estado"] == "rejeitado"
    assert "todos os alvos" in missing_reassessment["impedimentos"][0]["mensagem"]

    original_assessment_ids = {row["referencia"] for row in result["avaliacoes"]}
    invalid_correction = tools["precos_salvar"](registro=dict(operacao="corrigir", observacao={**fact, "preco_unitario": 9999}, referencia=observation, avaliacoes=[evaluation, {**other, "escala": "inventada"}]))
    assert invalid_correction["estado"] == "rejeitado"
    unchanged = consult()
    assert {row["referencia"] for row in unchanged["avaliacoes"]} == original_assessment_ids
    assert {row["alvo"]: row for row in unchanged["relatorios"]}[first]["estatisticas"]["mediana"] == 3200

    corrected = tools["precos_salvar"](registro=dict(operacao="corrigir", observacao={**fact, "quantidade": 1, "preco_unitario": 3300, "data_preco": "2026-11-02"}, referencia=observation, avaliacoes=[
            {**evaluation, "justificativa": "Fato corrigido, mesma aderência ao primeiro alvo."},
            {**other, "justificativa": "Fato corrigido continua fora do segundo alvo."},
        ]))
    assert corrected["estado"] == "sucesso", corrected
    assert corrected["dados"]["observacao"]["referencia"] == observation
    assert set(corrected["recibo"]["atualizados"]) == {observation, *original_assessment_ids}
    corrected_state = consult()
    corrected_reports = {row["alvo"]: row for row in corrected_state["relatorios"]}
    assert corrected_reports[first]["estatisticas"]["mediana"] == 3300
    assert corrected_reports[second]["estatisticas"]["quantidade"] == 0
    assert {row["referencia"] for row in corrected_state["avaliacoes"]} == original_assessment_ids

    invalid_delete = tools["precos_observacao_excluir_registro_indevido"](
        observacao=observation, justificativa="",
    )
    assert invalid_delete["estado"] == "rejeitado"
    deleted = tools["precos_observacao_excluir_registro_indevido"](
        observacao=observation, justificativa="Registro duplicado identificado na conferência.",
    )
    assert deleted["estado"] == "sucesso"
    after_delete = consult()
    assert after_delete["observacoes"] == []
    assert after_delete["avaliacoes"] == []
    assert all(report["estatisticas"]["quantidade"] == 0 for report in after_delete["relatorios"])


@pytest.mark.parametrize("relation", ["derivada_global", "convertida"])
def test_qualitative_price_contract_transformations(admitted_document, source_workspace, relation):
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema

    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()

    def call(name, **arguments):
        result = tools[name](**arguments)
        Draft202012Validator(tool_schema(name, "output")).validate(result)
        return result

    def consult(transformation=None):
        return call("precos_consultar", visao="relatorio", alvos=None, contratacao=None,
                    observacao=None, pagina={"limite": 50, "continuacao": None},
                    transformacao=transformation, incluir_historico=False)

    initial = consult()["dados"]
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="GLOBAL", quantidade=None, preco_unitario=None, preco_total=96000, data_preco=None)
    observation = call("precos_salvar", registro=dict(operacao="registrar", observacao=fact))["dados"]["observacao"]["referencia"]
    evaluation = dict(
        alvo=initial["alvos"][0]["alvo"], grau="Alta",
        justificativa="Mesmo conjunto com base global. Período comprovado.", uso="principal",
        unidade_compreendida=True, relacao_base=relation,
        escala=initial["escala_ativa"]["referencia"])
    support = [{"documento": document, "trechos": proposal["passage_ids"]}]
    conversion = dict(base_origem="valor global", base_destino="conjunto/mês", campo_valor="total",
                      divisores=[{"nome": "período", "valor": 30, "suporte": support}],
                      justificativa="O valor global refere-se a 30 meses.")
    invalid = {**conversion, "divisores": [{"nome": "período", "valor": 31, "suporte": support}]}
    rejected = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "conversao": invalid}, "substitui": None}]))
    assert rejected["estado"] == "rejeitado"
    assert consult()["dados"]["avaliacoes"] == []
    pending = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**evaluation, "substitui": None}]))
    assert pending["estado"] == "parcial"
    assessment = pending["dados"]["avaliacoes"][0]["avaliacao"]
    assert consult()["dados"]["relatorios"][0]["estatisticas"]["media"] is None
    result = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "conversao": conversion}, "substitui": assessment}]))
    assert result["dados"]["avaliacoes"][0]["transformacao"]["valor_resultante"] == 3200
    assert result["dados"]["avaliacoes"][0]["transformacao"]["valor_original"] == 96000
    assert result["dados"]["avaliacoes"][0]["apta_ao_calculo"] is True
    ref = result["dados"]["avaliacoes"][0]["transformacao"]["referencia"]
    assert call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "conversao": conversion}, "substitui": None}]))["dados"]["avaliacoes"][0]["transformacao"]["referencia"] == ref
    rejected = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "conversao": invalid}, "substitui": assessment}]))
    assert rejected["estado"] == "rejeitado"
    assert consult(ref)["dados"]["relatorios"][0]["estatisticas"]["media"] == 3200
    rejected = call("precos_salvar", registro=dict(operacao="corrigir", observacao={**fact, "preco_total": 99000}, referencia=observation, avaliacoes=[{**evaluation, "conversao": invalid}]))
    assert rejected["estado"] == "rejeitado"
    assert consult(ref)["dados"]["observacoes"][0]["preco_total"] == 96000
    assert consult(ref)["dados"]["relatorios"][0]["estatisticas"]["media"] == 3200
    details = consult(ref)["dados"]
    assert details["transformacoes"][0]["divisores"][0]["suporte"] == support
    assert details["transformacoes"][0]["valor_original"] == 96000
    assert consult(ref)["dados"]["relatorios"][0]["estatisticas"]["media"] == 3200
    corrected = call("precos_salvar", registro=dict(operacao="corrigir", observacao={**fact, "preco_total": 99000}, referencia=observation, avaliacoes=[{**evaluation, "conversao": conversion}]))
    assert corrected["dados"]["observacao"]["referencia"] == observation
    assert consult()["dados"]["relatorios"][0]["estatisticas"]["media"] == 3300
    revised = call("precos_salvar", registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{**{**evaluation, "conversao": None}, "substitui": assessment}]))
    assert revised["estado"] == "parcial"
    assert consult()["dados"]["transformacoes"] == []
    assert consult()["dados"]["relatorios"][0]["estatisticas"]["media"] is None


def test_incomplete_contract_observation_is_preserved_and_excluded_from_statistics(
    admitted_document,
):
    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    fact = {
        "documento": document,
        "trechos": proposal["passage_ids"],
        "item_fonte": proposal["item_key"],
        "nivel": "lote",
        "descricao": proposal["description"],
        "base_preco": "homologado",
        "unidade": None,
        "quantidade": None,
        "preco_unitario": 3200,
        "preco_total": None,
        "data_preco": None,
    }

    saved = tools["precos_salvar"](registro=dict(operacao="registrar", observacao=fact))

    assert saved["estado"] == "parcial"
    observation = saved["dados"]["observacao"]
    assert observation["unidade"] is None
    assert "unidade" in saved["dados"]["campos_pendentes"]
    state = tools["precos_consultar"](
        visao="relatorio",
        alvos=None,
        contratacao=None,
        observacao=observation["referencia"],
        pagina={"limite": 10, "continuacao": None},
        transformacao=None,
        incluir_historico=False,
    )["dados"]
    assert state["observacoes"][0]["referencia"] == observation["referencia"]
    assert state["relatorios"][0]["estatisticas"]["quantidade"] == 0


@pytest.mark.asyncio
async def test_real_agy_schema_and_dispatch_accept_null_source_facts(admitted_document):
    from google.antigravity.connections.local.local_connection import callable_to_tool_proto
    from google.antigravity.tools.tool_runner import ToolRunner, ToolWithSchema

    _, document, proposal, tools_for, _ = admitted_document
    tools = {name: ToolWithSchema(tool, tool.input_schema) for name, tool in tools_for().items()}
    runner = ToolRunner(tools=list(tools.values()))
    proto = callable_to_tool_proto(tools["precos_salvar"], tool_runner=runner)
    schema = json.loads(proto.parameters_json_schema)
    assert set(schema["required"]) == {"registro"}
    assert {branch["properties"]["operacao"]["const"] for branch in schema["properties"]["registro"]["oneOf"]} == {"registrar", "avaliar", "corrigir"}
    fact = {
        "documento": document,
        "trechos": proposal["passage_ids"],
        "item_fonte": proposal["item_key"],
        "nivel": "lote",
        "descricao": proposal["description"],
        "base_preco": "homologado",
        "unidade": "conjunto/mês",
        "quantidade": None,
        "preco_unitario": 3200,
        "preco_total": None,
        "data_preco": None,
    }

    recorded = await runner.execute("precos_salvar", registro=dict(operacao="registrar", observacao=fact))
    assert recorded["estado"] == "parcial"
    observation = recorded["dados"]["observacao"]
    assert observation["quantidade"] is None
    resumed = await runner.execute(
        "precos_consultar",
        visao="observacoes",
        alvos=None,
        contratacao=None,
        observacao=observation["referencia"],
        pagina={"limite": 10, "continuacao": None},
        transformacao=None,
        incluir_historico=False,
    )
    assert resumed["dados"]["observacoes"][0]["referencia"] == observation["referencia"]


@pytest.mark.asyncio
async def test_unified_price_save_registers_fact_and_assessment_atomically(admitted_document):
    from google.antigravity.tools.tool_runner import ToolRunner
    from app.domain.maestro_tool_schema import tool_schema
    from jsonschema import Draft202012Validator

    _, document, proposal, tools_for, _ = admitted_document
    tools = tools_for()
    runner = ToolRunner(tools=list(tools.values()))
    filters = dict(visao="relatorio", alvos=None, contratacao=None, observacao=None,
                   pagina={"limite": 50, "continuacao": None}, transformacao=None,
                   incluir_historico=True)
    initial = (await runner.execute("precos_consultar", **filters))["dados"]
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="GLOBAL", quantidade=30, preco_unitario=None, preco_total=96000,
                data_preco="2026-11-02")
    evaluation = dict(
        alvo=initial["alvos"][0]["alvo"], grau="Alta", justificativa="Mesmo serviço. Período comprovado.",
        uso="principal",
        unidade_compreendida=True, relacao_base="derivada_global",
        escala=initial["escala_ativa"]["referencia"],
        conversao=dict(base_origem="global", base_destino="conjunto/mês", campo_valor="total",
                       divisores=[dict(nome="período", valor=30,
                                       suporte=[dict(documento=document, trechos=proposal["passage_ids"])])],
                       justificativa="O documento informa 30 meses."),
    )
    invalid = {**evaluation, "conversao": {**evaluation["conversao"], "divisores": [
        {**evaluation["conversao"]["divisores"][0], "valor": 31}
    ]}}
    rejected = await runner.execute("precos_salvar", registro=dict(
        operacao="registrar", observacao=fact, avaliacoes=[invalid],
    ))
    assert rejected["estado"] == "rejeitado"
    assert (await runner.execute("precos_consultar", **filters))["dados"]["observacoes"] == []
    registered = await runner.execute("precos_salvar", registro=dict(
        operacao="registrar", observacao=fact, avaliacoes=[evaluation],
    ))
    Draft202012Validator(tool_schema("precos_salvar", "output")).validate(registered)
    assert registered["estado"] == "sucesso", registered
    assert registered["dados"]["avaliacoes"][0]["transformacao"]["valor_resultante"] == 3200
    state = (await runner.execute("precos_consultar", **filters))["dados"]
    assert state["relatorios"][0]["estatisticas"]["mediana"] == 3200
    assert len(state["observacoes"]) == len(state["avaliacoes"]) == 1


@pytest.mark.asyncio
async def test_unified_price_save_multiple_targets_and_correction(
    admitted_document, source_workspace, monkeypatch,
):
    from google.antigravity.tools.tool_runner import ToolRunner
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core import ReferentialRevisionService

    store, document, proposal, _, _ = admitted_document
    with source_workspace() as db:
        workspace = db.get(Workspace, "source-tools")
        workspace.criterios_json = json.dumps({
            "entry_reference": {"itens": [
                {"descricao": "Manutenção mensal do conjunto", "unidade": "conjunto/mês", "quantidade": 30},
                {"descricao": "Manutenção mensal por elevador", "unidade": "elevador/mês", "quantidade": 60},
            ]},
        })
        ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
            db, "source-tools", "rev-two", actor="test",
        )
    runner = ToolRunner(tools=create_scoped_domain_tools(
        source_workspace, "source-tools", referential_revision="rev-two",
        document_source_store=store,
    ))
    async def consult():
        return (await runner.execute(
            "precos_consultar", visao="relatorio", alvos=None, contratacao=None,
            observacao=None, pagina={"limite": 50, "continuacao": None},
            transformacao=None, incluir_historico=True,
        ))["dados"]

    initial = await consult()
    first, second = [row["alvo"] for row in initial["alvos"]]
    fact = dict(
        documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
        nivel="lote", descricao=proposal["description"], base_preco="homologado",
        unidade="GLOBAL", quantidade=30, preco_unitario=None, preco_total=96000,
        data_preco="2026-11-02",
    )
    support = [dict(documento=document, trechos=proposal["passage_ids"])]
    period = dict(nome="período", valor=30, suporte=support)
    elevators = dict(nome="elevadores", valor=2, suporte=support)
    evaluation = dict(
        alvo=first, grau="Alta", justificativa="Mesmo serviço. Período comprovado.",
        uso="principal", unidade_compreendida=True,
        relacao_base="derivada_global", escala=initial["escala_ativa"]["referencia"],
        conversao=dict(
            base_origem="global", base_destino="conjunto/mês", campo_valor="total",
            divisores=[period], justificativa="O documento informa 30 meses.",
        ),
    )
    other = {**evaluation, "alvo": second, "conversao": {
        **evaluation["conversao"], "base_destino": "elevador/mês",
        "divisores": [period, elevators],
        "justificativa": "O documento informa 30 meses e dois elevadores.",
    }}
    invalid = {**other, "conversao": {
        **other["conversao"], "divisores": [period, {**elevators, "valor": 31}],
    }}

    async def save(**record):
        return await runner.execute("precos_salvar", registro=record)

    for record in [
        dict(operacao="registrar", referencia="wrong", observacao=fact),
        dict(operacao="registrar", observacao=fact, avaliacoes=[{**evaluation, "observacao": "wrong"}]),
        dict(operacao="registrar", observacao=fact, avaliacoes=[evaluation, invalid]),
    ]:
        assert (await save(**record))["estado"] == "rejeitado"
        assert (await consult())["observacoes"] == []

    registered = await save(operacao="registrar", observacao=fact, avaliacoes=[evaluation, other])
    assert registered["estado"] == "sucesso", registered
    original = await consult()
    reference = original["observacoes"][0]["referencia"]
    ids = {row["avaliacao"]["alvo"]: row["referencia"] for row in original["avaliacoes"]}
    assert {row["alvo"]: row["estatisticas"]["mediana"] for row in original["relatorios"]} == {
        first: 3200, second: 1600,
    }
    assert len(original["transformacoes"]) == 2
    assert (await save(
        operacao="avaliar", referencia=reference, observacao=fact,
        avaliacoes=[{**evaluation, "substitui": ids[first]}],
    ))["estado"] == "rejeitado"

    def unexpected_read(*args, **kwargs):
        raise AssertionError("Reavaliação de julgamento não deve reler a fonte")

    with monkeypatch.context() as patch:
        patch.setattr(store, "describe", unexpected_read)
        patch.setattr(store, "resolve", unexpected_read)
        revised = await save(
            operacao="avaliar", referencia=reference,
            avaliacoes=[{**evaluation, "grau": "Média", "justificativa": "Fundamentação revisada.", "substitui": ids[first]}],
        )
    assert revised["estado"] == "sucesso", revised
    reassessed = await consult()
    assert next(row["avaliacao"]["grau"] for row in reassessed["avaliacoes"] if row["referencia"] == ids[first]) == "Média"
    assert reassessed["observacoes"] == original["observacoes"]
    assert reassessed["transformacoes"] == original["transformacoes"]
    assert next(row for row in reassessed["avaliacoes"] if row["referencia"] == ids[second]) == next(
        row for row in original["avaliacoes"] if row["referencia"] == ids[second]
    )
    assert reassessed["relatorios"] == original["relatorios"]

    corrected_fact = {**fact, "unidade": "lote", "preco_total": 99000}
    for assessments in ([evaluation], [evaluation, invalid]):
        rejected = await save(
            operacao="corrigir", referencia=reference,
            observacao=corrected_fact, avaliacoes=assessments,
        )
        assert rejected["estado"] == "rejeitado", rejected
        assert await consult() == reassessed
    corrected = await save(
        operacao="corrigir", referencia=reference,
        observacao=corrected_fact, avaliacoes=[evaluation, other],
    )
    assert corrected["estado"] == "sucesso", corrected
    final = await consult()
    assert final["observacoes"][0]["referencia"] == reference
    assert final["observacoes"][0]["documento"] == document
    assert final["observacoes"][0]["preco_total"] == 99000
    assert {row["referencia"] for row in final["avaliacoes"]} == set(ids.values())
    assert {row["alvo"]: row["estatisticas"]["mediana"] for row in final["relatorios"]} == {
        first: 3300, second: 1650,
    }


def test_historical_price_target_can_be_read_and_fact_reused_without_copying_judgment(admitted_document, source_workspace):
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService
    from app.workspace_core.referential_confirmation import ReferentialConfirmationService

    store, document, proposal, tools_for, _ = admitted_document
    old = tools_for()
    query = dict(visao="relatorio", alvos=None, contratacao=None, observacao=None,
                 pagina={"limite": 50, "continuacao": None}, transformacao=None, incluir_historico=True)
    previous_target = old["precos_consultar"](**query)["dados"]["alvos"][0]["alvo"]
    fact = dict(documento=document, trechos=proposal["passage_ids"], item_fonte=proposal["item_key"],
                nivel="lote", descricao=proposal["description"], base_preco="homologado",
                unidade="conjunto/mês", quantidade=None, preco_unitario=3200, preco_total=None, data_preco=None)
    recorded = old["precos_salvar"](registro=dict(operacao="registrar", observacao=fact))
    observation = recorded["dados"]["observacao"]["referencia"]
    evaluation = dict(alvo=previous_target, grau="Alta", justificativa="Mesma manutenção mensal comprovada.",
                      uso="principal", unidade_compreendida=True, relacao_base="mesma_base",
                      escala="qualitativa-v1", substitui=None)
    saved = old["precos_salvar"](registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[evaluation]))
    assert saved["estado"] == "parcial", saved  # Source quantity and date remain unknown.
    assert saved["dados"]["avaliacoes"][0]["apta_ao_calculo"] is True
    previous = old["precos_consultar"](**{**query, "alvos": [previous_target]})["dados"]
    assert previous["relatorios"][0]["estatisticas"]["mediana"] == 3200
    service = ReferentialConfirmationService(ReferentialRevisionService(CandidateDecisionService()))
    with source_workspace() as db:
        base = service.edit_context(db, "source-tools")
        description = "Manutenção mensal de elevadores com atendimento emergencial"
        receipt = service.confirm(db, "source-tools", command_id="history-price-confirm", expected_base_revision="rev-source",
            descricao_necessidade=description, criterios={**base["criterios"], "objeto": description}, actor="fixture")
    assert receipt["changed"] is True
    revision = receipt["revision_id"]
    current = {tool.__name__: tool for tool in create_scoped_domain_tools(
        source_workspace, "source-tools", referential_revision=revision, document_source_store=store)}
    fresh = current["precos_consultar"](**{**query, "incluir_historico": False})["dados"]
    target = fresh["alvos"][0]["alvo"]
    assert target != previous_target
    assert fresh["observacoes"] == previous["observacoes"] and fresh["avaliacoes"] == []
    assert fresh["relatorios"][0]["estatisticas"]["mediana"] is None
    historical = current["precos_consultar"](**{**query, "alvos": [previous_target], "revisao": "rev-source"})
    Draft202012Validator(tool_schema("precos_consultar", "output")).validate(historical)
    assert historical["estado"] == "sucesso", historical
    assert historical["dados"]["avaliacoes"] == previous["avaliacoes"]
    assert historical["dados"]["revisao"] == "rev-source"
    assert any(revision in warning for warning in historical["dados"]["avisos"])
    assert current["precos_consultar"](**{**query, "alvos": [previous_target]})["estado"] == "rejeitado"
    assert current["precos_consultar"](**{**query, "revisao": "unknown"})["estado"] == "rejeitado"
    assert old["precos_salvar"](registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[evaluation]))["estado"] == "rejeitado"
    # The factual evidence is still usable; a new judgment belongs only to the new target.
    saved_new = current["precos_salvar"](registro=dict(operacao="avaliar", referencia=observation, avaliacoes=[{
        **evaluation, "alvo": target, "grau": "Incerta", "uso": "complementar",
        "justificativa": "Atendimento emergencial não demonstrado no documento.",
    }]))
    assert saved_new["estado"] == "parcial", saved_new
    assert saved_new["dados"]["avaliacoes"][0]["apta_ao_calculo"] is False
    after = current["precos_consultar"](**{**query, "alvos": [target], "incluir_historico": False})["dados"]
    assert after["observacoes"] == previous["observacoes"]
    assert after["avaliacoes"][0]["avaliacao"]["grau"] == "Incerta"
    assert after["relatorios"][0]["estatisticas"]["mediana"] is None
    assert current["precos_consultar"](**{**query, "alvos": [previous_target], "revisao": "rev-source"})["dados"]["avaliacoes"] == previous["avaliacoes"]
