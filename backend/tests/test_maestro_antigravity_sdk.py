import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.maestro_agent import MaestroAgentService
from app.services.deep_analysis_tools import NotebookLMDeepAnalysisTool, LocalDeepAnalysisTool
from google.antigravity import Agent, LocalAgentConfig, CapabilitiesConfig


@pytest.fixture
def db_session():
    """Cria um banco de dados SQLite em memória para os testes do SDK."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_sdk_harness_initialization_with_compaction():
    """
    1. test_sdk_harness_initialization_with_compaction:
    Verifica se MaestroAgentService().agent_harness é instanciado com
    LocalAgentConfig(compaction_threshold=50000).
    """
    service = MaestroAgentService()
    assert hasattr(service, "agent_harness")
    assert isinstance(service.agent_harness, Agent)
    assert service.agent_harness._config is not None
    assert service.agent_harness._config.capabilities is not None
    assert service.agent_harness._config.capabilities.compaction_threshold == 50000


def test_sdk_conversation_id_persistence(db_session):
    """
    2. test_sdk_conversation_id_persistence:
    Testa save_sdk_conversation_id e get_sdk_conversation_id criando um workspace
    em banco SQLite em memória.
    """
    ws = Workspace(
        descricao_necessidade="Teste Persistência SDK Conversation ID",
        criterios_json='{"objeto": "aquisição de servidores"}'
    )
    db_session.add(ws)
    db_session.commit()

    service = MaestroAgentService()

    # Inicialmente deve ser None
    conv_id_initial = service.get_sdk_conversation_id(db_session, ws.id)
    assert conv_id_initial is None

    # Salva novo conversation ID
    target_conv_id = "conv-sdk-antigravity-777"
    saved_id = service.save_sdk_conversation_id(db_session, ws.id, target_conv_id)
    assert saved_id == target_conv_id

    # Recupera e confirma persistência
    retrieved_id = service.get_sdk_conversation_id(db_session, ws.id)
    assert retrieved_id == target_conv_id


@pytest.mark.asyncio
async def test_run_analysis_yields_thoughts_and_tool_calls(db_session):
    """
    3. test_run_analysis_yields_thoughts_and_tool_calls:
    Verifica se o gerador run_analysis produz eventos 'raciocinio' e 'tool_call'.
    """
    ws = Workspace(
        descricao_necessidade="Licitação para infraestrutura cloud",
        criterios_json='{"objeto": "serviços cloud"}'
    )
    db_session.add(ws)
    db_session.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345678000100-1-000001/2026",
        orgao_nome="Ministério da Tecnologia",
        title="Contratação Cloud AWS",
        triagem_resultado="MATCH",
        blended_rank=1
    )
    db_session.add(cand)
    db_session.commit()

    service = MaestroAgentService()

    # Moca a varredura rápida e a análise individual para evitar chamadas de rede/LLM
    mock_scan_res = {
        "workspace_id": ws.id,
        "total_avaliados": 1,
        "resumo_potenciais": {"ALTO": 1, "MÉDIO": 0, "BAIXO": 0},
        "status": "checkpoint_varredura_completa"
    }

    mock_analysis_res = {
        "status": "concluido",
        "analise": {"compatibilidade": "ALTA", "escopo": "Valido"}
    }

    with patch.object(service, "executar_varredura_rapida", return_value=mock_scan_res), \
         patch.object(service, "analisar_candidato_individual", new_callable=AsyncMock, return_value=mock_analysis_res):

        events = []
        async for event in service.run_analysis(db_session, ws.id):
            events.append(event)

        # Verifica se eventos do tipo 'raciocinio' foram emitidos
        raciocinio_events = [e for e in events if e.get("type") == "raciocinio"]
        assert len(raciocinio_events) > 0
        assert "thoughts" in raciocinio_events[0]["payload"]

        # Verifica se eventos do tipo 'tool_call' foram emitidos
        tool_call_events = [e for e in events if e.get("type") == "tool_call"]
        assert len(tool_call_events) > 0
        assert "tool_name" in tool_call_events[0]["payload"]


@pytest.mark.asyncio
async def test_fallback_on_tool_failure(db_session):
    """
    4. test_fallback_on_tool_failure:
    Testa a resiliência e fallback para LocalDeepAnalysisTool quando NotebookLMDeepAnalysisTool simula erro.
    """
    ws = Workspace(
        descricao_necessidade="Teste Fallback NotebookLM",
        criterios_json='{"objeto": "equipamentos de rede"}'
    )
    db_session.add(ws)
    db_session.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345678000100-1-000002/2026",
        orgao_nome="Prefeitura de São Paulo",
        title="Aquisição Switches",
        triagem_resultado="MATCH"
    )
    db_session.add(cand)
    db_session.commit()

    service = MaestroAgentService()

    # Moca NotebookLMDeepAnalysisTool simulando erro
    mock_nblm_tool = AsyncMock(spec=NotebookLMDeepAnalysisTool)
    mock_nblm_tool.analyze.return_value = {"status": "erro", "erro": "NotebookLM API temporariamente indisponível"}

    # Moca LocalDeepAnalysisTool retornando sucesso
    mock_local_tool = AsyncMock(spec=LocalDeepAnalysisTool)
    mock_local_tool.analyze.return_value = {
        "status": "concluido",
        "analise": {"compatibilidade": "MÉDIA", "resumo": "Análise realizada via LocalDeepAnalysisTool fallback"}
    }

    service.notebooklm_tool = mock_nblm_tool
    service.local_tool = mock_local_tool

    result = await service.analisar_candidato_individual(
        db=db_session,
        workspace_id=ws.id,
        cand=cand,
        objeto_ref="equipamentos de rede",
        criterios_dict={"objeto": "equipamentos de rede"},
        force_local=False
    )

    # Garante que o NotebookLMTool foi tentado primeiro
    mock_nblm_tool.analyze.assert_called_once_with(
        db_session, ws.id, cand, "equipamentos de rede", {"objeto": "equipamentos de rede"}
    )

    # Garante que o LocalDeepAnalysisTool foi chamado como fallback após a falha
    mock_local_tool.analyze.assert_called_once_with(
        db_session, ws.id, cand, "equipamentos de rede", {"objeto": "equipamentos de rede"}
    )

    # Verifica se o resultado final veio do fallback com status "concluido"
    assert result.get("status") == "concluido"
    assert result.get("analise", {}).get("resumo") == "Análise realizada via LocalDeepAnalysisTool fallback"
    assert cand.analise_profunda_status == "analyzed"


def test_client_tools_declaration_and_fire_and_forget():
    """
    5. test_client_tools_declaration_and_fire_and_forget:
    Verifica se MaestroAgentService possui as ferramentas cliente (destacar_candidato,
    filtrar_lista, rolar_para_card) declaradas e funcionando de forma unidirecional (Fire-and-Forget).
    """
    service = MaestroAgentService()

    # Verifica se as 3 ferramentas cliente estão registradas em client_tools
    tool_names = [t["name"] for t in service.client_tools]
    assert "destacar_candidato" in tool_names
    assert "filtrar_lista" in tool_names
    assert "rolar_para_card" in tool_names

    # Testa execução unidirecional de destacar_candidato
    destacar_res = service.destacar_candidato(123)
    assert destacar_res["tool_name"] == "destacar_candidato"
    assert destacar_res["arguments"]["candidate_id"] == "123"

    # Testa execução unidirecional de filtrar_lista
    filtrar_res = service.filtrar_lista("servidores")
    assert filtrar_res["tool_name"] == "filtrar_lista"
    assert filtrar_res["arguments"]["termo"] == "servidores"

    # Testa execução unidirecional de rolar_para_card
    rolar_res = service.rolar_para_card(456)
    assert rolar_res["tool_name"] == "rolar_para_card"
    assert rolar_res["arguments"]["candidate_id"] == "456"

