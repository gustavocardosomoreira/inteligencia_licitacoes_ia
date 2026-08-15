import json
import pytest
from unittest.mock import patch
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

def test_obter_detalhes_candidato(db_session):
    """Tool delegates enrichment to FileEnrichmentService."""
    arquivos_mock = [
        {"id": 1, "titulo": "Termo_de_Referencia.pdf", "tipo_documento_id": 4, "tipo_documento_nome": "Termo de Referência", "source": "compra"},
        {"id": 2, "titulo": "Ata_de_Sessao_Lances.pdf", "tipo_documento_id": 16, "tipo_documento_nome": "Outros", "source": "compra"}
    ]
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(
        workspace_id="ws-1",
        numero_controle_pncp="111",
        orgao_nome="Org 1",
        arquivos_json=json.dumps(arquivos_mock)
    )
    db_session.add_all([ws, cand])
    db_session.commit()

    with patch("app.domain.tools.FileEnrichmentService") as MockEnrichment:
        mock_instance = MockEnrichment.return_value
        mock_instance.enrich_candidate_files.return_value = arquivos_mock
        tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
        details = tools["obter_detalhes_candidato"](candidate_id=cand.id)

        # Verify service was called with the candidate
        mock_instance.enrich_candidate_files.assert_called_once()
        call_args = mock_instance.enrich_candidate_files.call_args[0][0]
        assert call_args.id == cand.id

    assert "arquivos" in details
    assert len(details["arquivos"]) == 2

    # tipo_documento_nome should be populated based on the enums
    doc_4 = next(a for a in details["arquivos"] if a["id"] == 1)
    doc_16 = next(a for a in details["arquivos"] if a["id"] == 2)

    assert doc_4["tipo_documento_nome"] == "Termo de Referência"
    assert doc_16["tipo_documento_nome"] == "Outros"

    # source field should be present
    assert "source" in doc_4
    assert "source" in doc_16

def test_extrair_especificacoes_alvo_tr(db_session):
    criterios = {"objeto": "Servidores Dell PowerEdge", "criterio_completo": "Proc. 16 cores, 64GB RAM"}
    ws = Workspace(id="ws-1", descricao_necessidade="Servidores", criterios_json=json.dumps(criterios))
    db_session.add(ws)
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["extrair_especificacoes"](alvo="tr")

    assert res["alvo"] == "tr"
    assert "especificacoes" in res
    assert len(res["especificacoes"]) > 0

def test_extrair_especificacoes_alvo_candidate(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", title="Servidor HP")
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["extrair_especificacoes"](alvo=cand.id)

    assert res["alvo"] == cand.id
    assert "especificacoes" in res
    assert "itens_precificados" in res

def test_ler_documento_with_strategy(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(
        workspace_id="ws-1",
        numero_controle_pncp="111",
        title="Servidor HP",
        arquivos_json=json.dumps([{"id": 1, "nome": "edital.pdf", "tipo": "edital"}])
    )
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["ler_documento"](
        candidate_id=cand.id,
        pergunta="Qual o prazo de garantia?",
        estrategia="auto"
    )

    # The response may be an error (no real PDF to download) or a success
    # We verify the structure is correct
    assert "candidate_id" in res or "erro" in res
    if "candidate_id" in res:
        assert res["candidate_id"] == cand.id
        assert "resposta" in res or "texto" in res

def test_comparar_itens_by_candidate_id(db_session):
    criterios = {"objeto": "Servidores", "criterio_completo": "Proc 16 cores, 64GB RAM"}
    ws = Workspace(id="ws-1", descricao_necessidade="Servidores", criterios_json=json.dumps(criterios))
    cand = WorkspaceCandidate(
        workspace_id="ws-1",
        numero_controle_pncp="111",
        analise_profunda_json=json.dumps({
            "especificacoes_tecnicas": ["Processador 16 cores", "32GB RAM"],
            "valores_encontrados": True
        })
    )
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    result = tools["comparar_itens"](candidate_id=cand.id)

    assert "grau_compatibilidade" in result
    assert isinstance(result["grau_compatibilidade"], float)
    assert "recomendacao" in result
    assert result["recomendacao"] in ["MATCH_AUTO_APROVADO", "REQUER_HITL", "DISCARD"]

def test_salvar_analise_persists_to_db(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["salvar_analise"](
        candidate_id=cand.id,
        analise_dict={"compatibilidade": "ALTA", "valor_estimado": 150000.0},
        raciocinio_comparacao={"RAM": "MATCH", "Garantia": "PARCIAL"},
        duvidas_pendentes="Prazo de entrega não explicitado no anexo"
    )

    assert res["status"] == "sucesso"

    db_cand = db_session.query(WorkspaceCandidate).filter_by(id=cand.id).first()
    assert db_cand.analise_profunda_status == "analyzed"
    assert "150000.0" in db_cand.analise_profunda_json
    assert "PARCIAL" in db_cand.raciocinio_comparacao
    assert db_cand.duvidas_pendentes == "Prazo de entrega não explicitado no anexo"

def test_gerar_relatorio_art23_statistics(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    
    # 5 analisados para atingir quórum
    cands = []
    for i, val in enumerate([1000.0, 1200.0, 1500.0, 1800.0, 2000.0]):
        cands.append(WorkspaceCandidate(
            workspace_id="ws-1",
            numero_controle_pncp=f"pncp_{i}",
            analise_profunda_status="analyzed",
            valor_estimado=val,
            analise_profunda_json=json.dumps({
                "valores_encontrados": True,
                "valor_global_estimado": val
            })
        ))
    db_session.add(ws)
    db_session.add_all(cands)
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    rep = tools["gerar_relatorio_art23"]()

    assert rep["total_analisados"] == 5
    assert rep["quorum_alcançado"] is True
    assert rep["media"] == 1500.0
    assert rep["mediana"] == 1500.0
    assert rep["p25"] == 1200.0
    assert rep["p75"] == 1800.0
