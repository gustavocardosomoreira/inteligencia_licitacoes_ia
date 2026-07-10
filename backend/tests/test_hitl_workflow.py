from unittest.mock import MagicMock, patch
import pytest
from app.workflows.hitl import workflow_app
from app.domain.models import CriteriosBusca, ContratacaoPNCP, TipoClassificacao

def test_hitl_workflow_lifecycle():
    config = {"configurable": {"thread_id": "test-thread-hitl"}}
    initial_state = {
        "descricao_necessidade": "Serviços de cloud computing AWS",
        "data_inicial": "2026-07-01",
        "criterios": None,
        "criterios_aprovados": False,
        "candidatos": [],
        "resultados_triagem": [],
        "resultados_aprovados": False,
        "mensagem_erro": None
    }
    
    # Mock dos critérios gerados pelo TriageService na primeira etapa
    mock_criterios = CriteriosBusca(
        objeto="Hospedagem em nuvem",
        sinonimos_tecnicos=["cloud", "aws", "nuvem"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="Ambiente de nuvem gerenciada AWS",
        criterio_parcial="Hospedagem em nuvem sem suporte"
    )
    
    # Mock do obter_llm e TriageService para evitar inicializar ChatOllama e chamar LLM real
    with patch("app.workflows.hitl.obter_llm") as mock_obter_llm, \
         patch("app.workflows.hitl.TriageService") as mock_triage_class:
         
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        mock_triage_instance.gerar_criterios_de_busca.return_value = mock_criterios
        
        # Inicia a execução do grafo
        events = list(workflow_app.stream(initial_state, config))
        
    # 2. Verifica a pausa (interrupt_after) e o estado pós-geração de critérios
    state = workflow_app.get_state(config)
    assert state.values["criterios"] == mock_criterios
    assert state.values["criterios_aprovados"] is False
    assert state.next == ("node_gerar_criterios",)  # Pausa no interrupt_after de node_gerar_criterios; como criterios_aprovados é False, o roteamento aponta para si mesmo
    
    # 3. Usuário atualiza os critérios e aprova
    updated_criterios = CriteriosBusca(
        objeto="Hospedagem em nuvem AWS e Google Cloud",
        sinonimos_tecnicos=["cloud", "aws", "gcp"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="Ambiente de nuvem gerenciada",
        criterio_parcial="Hospedagem em nuvem"
    )
    
    workflow_app.update_state(
        config,
        {"criterios": updated_criterios, "criterios_aprovados": True},
        as_node="node_gerar_criterios"
    )
    
    # 4. Mocks de Ingestão, obter_llm e Triagem para a segunda etapa
    mock_candidatos = [
        ContratacaoPNCP(
            numero_controle_pncp="12345-2026-0001",
            orgao_nome="Ministério da Tecnologia",
            modalidade_id=1,
            data_publicacao_pncp="2026-07-05",
            valorTotalEstimado=150000.0,
            title="Licitação Nuvem",
            description="Contratação de infraestrutura de nuvem"
        )
    ]
    
    mock_resultados = [{
        "contratacao": mock_candidatos[0].model_dump(),
        "triagem_ia": {
            "analysis": "Adequado para os requisitos de nuvem.",
            "resultado": "MATCH"
        }
    }]
    
    with patch("app.workflows.hitl.obter_llm") as mock_obter_llm, \
         patch("app.workflows.hitl.TriageService") as mock_triage_class, \
         patch("app.workflows.hitl.IngestionService") as mock_ingestion_class:
         
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        mock_triage_instance.avaliar_candidatos.return_value = mock_resultados
        
        mock_ingestion_instance = MagicMock()
        mock_ingestion_class.return_value = mock_ingestion_instance
        mock_ingestion_instance.buscar_lista_contratacoes.return_value = mock_candidatos
        
        # Retoma a execução
        events2 = list(workflow_app.stream(None, config))
        
    # 5. Verifica a segunda pausa (após busca e triagem)
    state2 = workflow_app.get_state(config)
    assert len(state2.values["candidatos"]) == 1
    assert state2.values["candidatos"][0].numero_controle_pncp == "12345-2026-0001"
    assert state2.values["resultados_triagem"] == mock_resultados
    assert state2.values["resultados_aprovados"] is False
    assert state2.next == ("node_buscar_e_triar",)  # Pausa no interrupt_after de node_buscar_e_triar; como resultados_aprovados é False, o roteamento aponta para si mesmo
    
    # 6. Usuário aprova os resultados e finaliza
    workflow_app.update_state(
        config,
        {"resultados_aprovados": True},
        as_node="node_buscar_e_triar"
    )
    
    events3 = list(workflow_app.stream(None, config))
    
    # 7. Verifica conclusão
    final_state = workflow_app.get_state(config)
    assert final_state.next == ()  # Finalizado com sucesso
