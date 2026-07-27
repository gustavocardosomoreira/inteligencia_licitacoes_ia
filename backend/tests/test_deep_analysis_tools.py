import pytest
import json
from unittest.mock import AsyncMock, patch, MagicMock
from app.services.deep_analysis_tools import LocalDeepAnalysisTool, NotebookLMDeepAnalysisTool
from app.domain.models import ResultadoPesquisaMercado

@pytest.fixture
def mock_db_session():
    return MagicMock()

@pytest.fixture
def mock_agent():
    agent = MagicMock()
    # Mocks dependencies for the local fallback
    agent.get_candidate_detail_with_files = MagicMock(return_value={"arquivos": []})
    agent.ingestion_service = MagicMock()
    
    mock_llm_chain = MagicMock()
    mock_llm_chain.ainvoke = AsyncMock(return_value=ResultadoPesquisaMercado(
        escopo_contratado="Escopo OK",
        valores_encontrados=True,
        compatibilidade_referencia="ALTA",
        itens_precificados=[],
        valor_global_estimado=0.0
    ))
    agent.llm = mock_llm_chain
    # Hack to mock the chain | parser in the Local tool:
    # Actually, the Local tool builds the chain itself. We can just patch 'ainvoke' of the RunnableSequence it creates, or we can patch 'extrair_texto_pdf' and 'executar_subagentes_worker'.
    
    agent.executar_subagentes_worker = MagicMock(return_value={"escopo": "ok", "precos": "ok", "specs": "ok", "compatibilidade": "MATCH COMPLETO"})
    
    mock_local = MagicMock()
    mock_local.analyze = AsyncMock(return_value={"status": "concluido", "analise": {"escopo_contratado": "Fallback Local OK"}})
    agent.local_tool = mock_local

    return agent


@pytest.fixture
def mock_candidate():
    cand = MagicMock()
    cand.id = 1
    cand.numero_controle_pncp = "12345"
    cand.orgao_nome = "Orgao Teste"
    cand.uf = "SP"
    cand.title = "Edital Teste"
    cand.valor_estimado = 1000.0
    return cand

@pytest.mark.anyio
async def test_notebooklm_tool_success(mock_db_session, mock_agent, mock_candidate):
    mock_nblm_service = MagicMock()
    mock_nblm_service.get_or_create_workspace_notebook = AsyncMock(return_value="nb_123")
    mock_nblm_service.sync_candidate_sources = AsyncMock(return_value=["src_1"])
    
    # Prepara um JSON de resposta válido para o PydanticOutputParser
    valid_json = json.dumps({
        "escopo_contratado": "Aprovado via NBLM",
        "valores_encontrados": True,
        "compatibilidade_referencia": "ALTA",
        "itens_precificados": [],
        "valor_global_estimado": 1200.50
    })
    mock_nblm_service.query_candidate = AsyncMock(return_value=valid_json)
    
    tool = NotebookLMDeepAnalysisTool(mock_nblm_service)
    
    mock_agent.get_candidate_detail_with_files = MagicMock(return_value={"arquivos": [{"id": 1, "titulo": "Edital.pdf"}]})
    mock_doc = MagicMock()
    mock_doc.id = 1
    mock_agent.ingestion_service.download_e_armazenar_arquivo = MagicMock(return_value="/tmp/file.pdf")

    
    with patch("app.services.deep_analysis_tools.FiltragemArquivosService.filtrar_arquivos_licitacao", return_value=[mock_doc]), \
         patch("app.utils.archive.descompactar_e_salvar_disco", return_value=["/tmp/file.pdf"]):
        res = await tool.analyze(
            db=mock_db_session,
            workspace_id="ws_1",
            cand=mock_candidate,
            objeto_ref="Notebook",
            criterios_dict={"criterio_completo": "Intel Core i7"},
            agent=mock_agent
        )
        
        assert res["status"] == "concluido"
        assert res["analise"]["escopo_contratado"] == "Aprovado via NBLM"
        assert res["analise"]["valor_global_estimado"] == 1200.50
        
        mock_nblm_service.get_or_create_workspace_notebook.assert_awaited_once()
        mock_nblm_service.query_candidate.assert_awaited_once()


@pytest.mark.anyio
async def test_notebooklm_tool_fallback_on_no_sources(mock_db_session, mock_agent, mock_candidate):
    mock_nblm_service = MagicMock()
    mock_nblm_service.get_or_create_workspace_notebook = AsyncMock(return_value="nb_123")
    # Retorna sources vazios (simulando falha de upload ou nenhum PDF válido)
    mock_nblm_service.sync_candidate_sources = AsyncMock(return_value=[])
    
    tool = NotebookLMDeepAnalysisTool(mock_nblm_service)
    
    with patch("app.services.deep_analysis_tools.FiltragemArquivosService.filtrar_arquivos_licitacao", return_value=[]):
        res = await tool.analyze(
            db=mock_db_session,
            workspace_id="ws_1",
            cand=mock_candidate,
            objeto_ref="Notebook",
            criterios_dict={"criterio_completo": "Intel Core i7"},
            agent=mock_agent
        )
        
        assert res["status"] == "concluido"
        assert res["analise"]["escopo_contratado"] == "Fallback Local OK"
        # Verifica se query_candidate NAO foi chamado
        mock_nblm_service.query_candidate.assert_not_called()

@pytest.mark.anyio
async def test_notebooklm_tool_invalid_json_fallback(mock_db_session, mock_agent, mock_candidate):
    mock_nblm_service = MagicMock()
    mock_nblm_service.get_or_create_workspace_notebook = AsyncMock(return_value="nb_123")
    mock_nblm_service.sync_candidate_sources = AsyncMock(return_value=["src_1"])
    
    # Retorna JSON inválido
    mock_nblm_service.query_candidate = AsyncMock(return_value="Isso não é um JSON!")
    
    tool = NotebookLMDeepAnalysisTool(mock_nblm_service)
    
    with patch("app.services.deep_analysis_tools.FiltragemArquivosService.filtrar_arquivos_licitacao", return_value=[]):
        res = await tool.analyze(
            db=mock_db_session,
            workspace_id="ws_1",
            cand=mock_candidate,
            objeto_ref="Notebook",
            criterios_dict={"criterio_completo": "Intel Core i7"},
            agent=mock_agent
        )
        
        assert res["status"] == "concluido"
        assert res["analise"]["escopo_contratado"] == "Fallback Local OK"

