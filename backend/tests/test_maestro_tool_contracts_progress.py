import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.price_evidence_models import PriceObservation
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.maestro_tool_schema import tool_schema
from app.domain.tools import create_scoped_domain_tools
from app.investigation.persistence import WorkspaceInvestigation
from app.investigation.progress_persistence import WorkspaceProgressRevision


@pytest.fixture
def workspace():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add_all([Workspace(id=ref, descricao_necessidade="Água", criterios_json="{}")
                    for ref in ("local", "foreign")])
        db.flush()
        candidates = [WorkspaceCandidate(workspace_id="local", numero_controle_pncp=str(i),
                                         title=f"Água {i}") for i in range(3)]
        db.add_all(candidates)
        db.flush()
        refs = [f"@candidate-{item.id}" for item in candidates]
        db.commit()
    return sessions, refs


def catalog(sessions, workspace_id="local"):
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        sessions, workspace_id)}

    def call(name, **args):
        result = tools[name](**args)
        Draft202012Validator(tool_schema(name, "output")).validate(result)
        return result

    return call


def query(call, scope, **kwargs):
    return call("progresso_consultar", escopo=scope, contratacoes=kwargs.get("contratacoes"),
                pagina=kwargs.get("pagina", {"limite": 50, "continuacao": None}),
                populacao=kwargs.get("populacao"), visao=kwargs.get("visao", "resumo"))


def register(call, scope, base, **kwargs):
    return call("progresso_registrar", escopo=scope, base_progresso=base,
                anotacao=kwargs.get("anotacao"), pendencias=kwargs.get("pendencias"),
                cobertura=kwargs.get("cobertura"), achados=kwargs.get("achados", []))


def start(call, text, refs=()):
    result = call("pergunta_iniciar", pergunta=text, finalidade="benchmarking",
                  contratacoes=list(refs), alvos=[])
    assert result["estado"] == "sucesso"
    return {"tipo": "pergunta", "pergunta": result["dados"]["pergunta"]}, result["dados"]["base_progresso"]


def test_explicit_questions_resume_conflict_and_close(workspace):
    sessions, refs = workspace
    first = catalog(sessions)
    q1, base1 = start(first, "Prazo de entrega?", refs[:2])
    q2, base2 = start(first, "Critérios de seleção?", refs[1:])
    assert q1 != q2
    saved = register(first, q1, base1, anotacao="Análise parcial", pendencias=["Ler edital"])
    assert saved["estado"] == "sucesso"
    assert register(first, q1, base1, anotacao="Análise parcial", pendencias=["Ler edital"]) == saved
    assert register(first, q2, base2, anotacao="Outra pergunta")["estado"] == "sucesso"
    resumed = catalog(sessions)
    assert query(resumed, q1)["dados"]["anotacao"] == "Análise parcial"
    assert query(resumed, q2)["dados"]["anotacao"] == "Outra pergunta"
    conflict = register(resumed, q1, base1, anotacao="Sobrescrever")
    assert conflict["estado"] == "conflito"
    assert query(resumed, q1)["dados"]["anotacao"] == "Análise parcial"
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).filter_by(status="open").count() == 2
        assert db.query(WorkspaceProgressRevision).count() == 4
    invalid = register(resumed, q1, saved["dados"]["base_progresso"],
                       anotacao="Não gravar", pendencias=[" "])
    assert invalid["estado"] == "rejeitado"
    assert query(resumed, q1)["dados"]["anotacao"] == "Análise parcial"
    closed = resumed("pergunta_concluir", pergunta=q1["pergunta"],
                     resultado="concluida_com_limitacoes", justificativa="Edital incompleto", achados=[])
    assert closed["dados"]["estado_pergunta"] == "concluida_com_limitacoes"
    assert query(catalog(sessions, "foreign"), q1)["estado"] == "rejeitado"
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).filter_by(status="completed").count() == 1
        assert db.query(WorkspaceInvestigation).filter_by(status="open").count() == 1


def test_price_progress_without_question_and_frozen_coverage(workspace):
    sessions, refs = workspace
    call = catalog(sessions)
    scope = {"tipo": "pesquisa_precos"}
    initial = query(call, scope)["dados"]
    population = initial["populacao_disponivel"]
    first = register(call, scope, initial["base_progresso"], anotacao="Conferir preços",
                     cobertura={"populacao": population, "resultados": [
                         {"contratacao": refs[0], "estado": "resolvida", "observacao": None}]})
    assert first["dados"]["cobertura"]["quantidade"] == 3
    with sessions() as db:
        db.add(WorkspaceCandidate(workspace_id="local", numero_controle_pncp="nova", title="Nova"))
        db.commit()
        assert db.query(WorkspaceInvestigation).count() == 0
    resumed = catalog(sessions)
    updated = register(resumed, scope, first["dados"]["base_progresso"], cobertura={
        "populacao": population, "resultados": [
            {"contratacao": refs[1], "estado": "contraditoria", "observacao": "Divergência"}]})
    coverage = updated["dados"]["cobertura"]
    assert coverage["quantidade"] == 3
    assert coverage["avaliadas"] == 2
    assert coverage["pendentes"] == 1
    assert coverage["contradicoes"]
    assert query(resumed, scope, populacao=population)["dados"]["anotacao"] == "Conferir preços"
    assert query(resumed, scope, contratacoes=refs[:1])["dados"]["populacao_disponivel"] != population
    cleared = register(resumed, scope, updated["dados"]["base_progresso"], anotacao="", pendencias=[])
    assert cleared["dados"]["anotacao"] == ""
    assert cleared["dados"]["pendencias"] == []
    with sessions() as db:
        assert db.query(WorkspaceInvestigation).count() == 0


def test_findings_require_scoped_support_and_preserve_history(workspace):
    sessions, refs = workspace
    with sessions() as db:
        observation = PriceObservation(
            workspace_id="local", candidate_id=int(refs[0][11:]),
            source_identity="source", item_key="1", description="Água mineral",
            quantity=10, unit="unidade", unit_price=5,
            price_basis="homologated", evidence_quote="Água mineral, preço unitário de R$ 5,00.",
            verification_state="verified",
        )
        db.add(observation)
        db.flush()
        observation_id = observation.id
        db.commit()
    call = catalog(sessions)
    scope = {"tipo": "pesquisa_precos"}
    base = query(call, scope)["dados"]["base_progresso"]
    finding = dict(substitui=None, texto="O preço unitário é R$ 5,00.",
                   contratacoes=refs[:1], alvos=[], suporte=[],
                   observacoes_preco=[observation_id], avaliacoes_preco=[], natureza="factual")
    saved = register(call, scope, base, achados=[finding])
    assert saved["estado"] == "sucesso"
    first_ref = saved["dados"]["achados"][0]["referencia"]
    base = saved["dados"]["base_progresso"]
    foreign = register(call, scope, base, anotacao="Não deve persistir",
                       achados=[{**finding, "contratacoes": refs[1:2]}])
    assert foreign["estado"] == "rejeitado"
    assert query(call, scope)["dados"]["anotacao"] is None
    changed = register(call, scope, base, achados=[
        {**finding, "substitui": first_ref, "texto": "A fonte informa preço unitário de R$ 5,00."}])
    assert changed["estado"] == "sucesso"
    history = query(catalog(sessions), scope, visao="achados")["dados"]["achados"]
    assert len(history) == 2 and history[1]["substitui"] == first_ref
    question, base = start(call, "Benchmarking", refs)
    blocked = register(call, question, base, achados=[finding], anotacao="Não deve persistir")
    assert blocked["estado"] == "rejeitado"
    assert blocked["impedimentos"][0]["codigo"] == "capacidade_indisponivel"
    assert query(call, question)["dados"]["anotacao"] is None

def test_price_deletion_appends_progress_revision_and_retains_receipt(workspace):
    from app.investigation.progress_persistence import WorkspaceProgressReceipt
    from app.services.price_evidence_service import PriceEvidenceService

    sessions, refs = workspace
    with sessions() as db:
        observation = PriceObservation(
            workspace_id="local", candidate_id=int(refs[0][11:]),
            source_identity="source", item_key="1", description="Água mineral",
            unit="unidade", unit_price=5, price_basis="homologated",
            evidence_quote="Preço unitário de R$ 5,00.", verification_state="verified",
        )
        db.add(observation)
        db.flush()
        observation_id = observation.id
        db.commit()
    call = catalog(sessions)
    scope = {"tipo": "pesquisa_precos"}
    base = query(call, scope)["dados"]["base_progresso"]
    finding = dict(substitui=None, texto="Preço unitário de R$ 5,00.",
                   contratacoes=refs[:1], alvos=[], suporte=[],
                   observacoes_preco=[observation_id], avaliacoes_preco=[], natureza="factual")
    saved = register(call, scope, base, achados=[finding])
    assert saved["estado"] == "sucesso"
    old_base = saved["dados"]["base_progresso"]
    with sessions() as db:
        receipt_count = db.query(WorkspaceProgressReceipt).count()
        PriceEvidenceService().delete_observation(
            db, "local", observation_id, rationale="Fonte incorreta.",
        )
        assert db.query(WorkspaceProgressReceipt).count() == receipt_count
        assert observation_id in db.query(WorkspaceProgressRevision).filter_by(id=old_base).one().state_json
    current = query(call, scope, visao="achados")["dados"]
    assert current["achados"] == []
    assert current["base_progresso"] != old_base
    assert register(call, scope, old_base, anotacao="Base antiga")["estado"] == "conflito"
    assert register(call, scope, base, achados=[finding]) == saved
