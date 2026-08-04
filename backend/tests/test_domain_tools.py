import json
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.hitl import HitlCheckpointInterrupt
from app.domain.tools import create_domain_tools

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_solicitar_decisao_usuario_raises_hitl_interrupt(db_session):
    ws = Workspace(
        id="ws-test-123",
        descricao_necessidade="Teste HITL Tool",
        criterios_json='{"objeto": "test"}'
    )
    db_session.add(ws)
    db_session.commit()

    tools_dict = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-test-123")}
    assert "solicitar_decisao_usuario" in tools_dict
    
    solicitar_tool = tools_dict["solicitar_decisao_usuario"]

    with pytest.raises(HitlCheckpointInterrupt) as exc_info:
        solicitar_tool(
            pergunta="Deseja aceitar o candidato parcial?",
            opcoes=["aprovar", "rejeitar"]
        )

    err = exc_info.value
    assert err.pergunta == "Deseja aceitar o candidato parcial?"
    assert err.opcoes == ["aprovar", "rejeitar"]
    assert err.checkpoint_id.startswith("cp_")

def test_listar_candidatos_scopes_by_workspace(db_session):
    ws1 = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    ws2 = Workspace(id="ws-2", descricao_necessidade="WS 2", criterios_json="{}")
    db_session.add_all([ws1, ws2])
    db_session.commit()

    cand1 = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    cand2 = WorkspaceCandidate(workspace_id="ws-2", numero_controle_pncp="222", orgao_nome="Org 2")
    db_session.add_all([cand1, cand2])
    db_session.commit()

    tools1 = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    cands_ws1 = tools1["listar_candidatos"]()

    assert len(cands_ws1) == 1
    assert cands_ws1[0]["numero_controle_pncp"] == "111"

def test_salvar_analise_persists_to_db(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["salvar_analise"](
        candidate_id=cand.id,
        analise_json={"compatibilidade": "ALTA", "valor_estimado": 150000.0},
        raciocinio_comparacao={"RAM": "MATCH", "Garantia": "PARCIAL"},
        duvidas_pendentes="Prazo de entrega não explicitado no anexo"
    )

    assert res["status"] == "sucesso"

    db_cand = db_session.query(WorkspaceCandidate).filter_by(id=cand.id).first()
    assert db_cand.analise_profunda_status == "analyzed"
    assert "150000.0" in db_cand.analise_profunda_json
    assert "PARCIAL" in db_cand.raciocinio_comparacao
    assert db_cand.duvidas_pendentes == "Prazo de entrega não explicitado no anexo"

def test_comparar_itens_returns_grade():
    tools = {t.__name__: t for t in create_domain_tools(db=None, workspace_id="ws-1")}
    result = tools["comparar_itens"](
        especificacoes_tr=["Estufa 5x10m aço galvanizado"],
        especificacoes_candidato=["Estufa 6x15m aço galvanizado tubular"]
    )

    assert "grau_compatibilidade" in result
    assert isinstance(result["grau_compatibilidade"], float)
    assert "raciocinio_comparacao" in result

def test_gerar_relatorio_art23(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand1 = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", analise_profunda_status="analyzed")
    cand2 = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="222", analise_profunda_status="pending")
    db_session.add_all([ws, cand1, cand2])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    rep = tools["gerar_relatorio_art23"]()

    assert rep["total_analisados"] == 1
    assert rep["quorum_alcançado"] is False
