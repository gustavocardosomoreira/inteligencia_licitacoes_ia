import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.notebooklm_service import clean_json_response, NotebookLMService
from app.services.deep_analysis_tools import NotebookLMDeepAnalysisTool, LocalDeepAnalysisTool
from app.services.maestro_agent import get_router_for_tier, MaestroAgentService
from app.db.workspace_models import Workspace, WorkspaceCandidate


def test_clean_json_response_defensive_parser():
    """
    Testa a sanitização Regex para extração de JSON da resposta conversacional do NotebookLM.
    """
    # 1. JSON simples sem marcação
    raw_json = '{"escopo_contratado": "Serviço TI", "valores_encontrados": true, "compatibilidade_referencia": "ALTA"}'
    assert clean_json_response(raw_json) == raw_json

    # 2. JSON envelopado em bloco ```json ... ``` com texto ao redor
    text_with_markdown = (
        "Aqui está a análise solicitada:\n"
        "```json\n"
        '{"escopo_contratado": "Serviço TI", "valores_encontrados": true, "compatibilidade_referencia": "ALTA"}\n'
        "```\n"
        "Espero ter ajudado!"
    )
    expected = '{"escopo_contratado": "Serviço TI", "valores_encontrados": true, "compatibilidade_referencia": "ALTA"}'
    assert clean_json_response(text_with_markdown) == expected

    # 3. JSON envelopado em bloco ``` ... ``` sem identificador de linguagem
    text_with_code_block = (
        "Com base nos manuais fornecidos:\n"
        "```\n"
        '{"escopo_contratado": "Manutenção", "valores_encontrados": false, "compatibilidade_referencia": "BAIXA"}\n'
        "```"
    )
    expected_code_block = '{"escopo_contratado": "Manutenção", "valores_encontrados": false, "compatibilidade_referencia": "BAIXA"}'
    assert clean_json_response(text_with_code_block) == expected_code_block

    # 4. Texto conversacional com JSON no meio sem blocos de código
    text_conversational = (
        "Analisando o documento, identificamos o seguinte resultado: "
        '{"escopo_contratado": "Licenciamento", "valores_encontrados": true, "compatibilidade_referencia": "MÉDIA"}'
        " fim do relatório."
    )
    expected_conv = '{"escopo_contratado": "Licenciamento", "valores_encontrados": true, "compatibilidade_referencia": "MÉDIA"}'
    assert clean_json_response(text_conversational) == expected_conv


def test_analyze_batch_chunking_and_selected_sources():
    """
    Testa o fatiamento (chunking) do analyze_batch e o repasse correto de selected_sources para query_candidate.
    """
    async def run_test():
        mock_nblm_service = AsyncMock(spec=NotebookLMService)
        mock_nblm_service.get_or_create_workspace_notebook.return_value = "nb_123"
        mock_nblm_service.sync_candidate_sources.return_value = ["src_1", "src_2", "src_3", "src_4", "src_5"]

        json_response_sample = (
            '{"escopo_contratado": "Equipamentos", "valores_encontrados": true, '
            '"compatibilidade_referencia": "ALTA"}'
        )
        mock_nblm_service.query_candidate.return_value = json_response_sample

        tool = NotebookLMDeepAnalysisTool(nblm_service=mock_nblm_service)

        # Cria 5 candidatos simulados
        candidates = []
        for i in range(1, 6):
            c = MagicMock(spec=WorkspaceCandidate)
            c.id = i
            c.numero_controle_pncp = f"12345678000100-1-00000{i}/2026"
            c.title = f"Candidato {i}"
            c.description = f"Descrição {i}"
            c.orgao_nome = f"Órgão {i}"
            candidates.append(c)

        mock_db = MagicMock()
        mock_ws = MagicMock(spec=Workspace)
        mock_ws.nome = "Workspace Teste"
        mock_db.query().filter_by().first.return_value = mock_ws

        mock_agent = MagicMock(spec=MaestroAgentService)
        mock_agent.ingestion_service = MagicMock()
        mock_agent.get_candidate_detail_with_files.side_effect = lambda db, ws_id, cand_id: {
            "arquivos": [{"id": cand_id, "titulo": f"doc_{cand_id}.pdf", "tipo_documento_id": 6, "url": "http://ex.com/doc.pdf"}]
        }

        with patch("app.services.deep_analysis_tools.FiltragemArquivosService.filtrar_arquivos_licitacao") as mock_filter, \
             patch("app.services.deep_analysis_tools.asyncio.to_thread", new_callable=AsyncMock) as mock_to_thread:
            
            def mock_to_thread_impl(func, *args, **kwargs):
                if getattr(func, "__name__", "") == "descompactar_e_salvar_disco":
                    return [args[0]]
                if len(args) > 1:
                    return f"/tmp/doc_{args[1]}.pdf"
                return "/tmp/doc_1.pdf"

            mock_filter.side_effect = lambda modalidade_id, documentos: documentos
            mock_to_thread.side_effect = mock_to_thread_impl

            results = await tool.analyze_batch(
                db=mock_db,
                workspace_id="ws_01",
                candidates=candidates,
                objeto_ref="Servidor de Banco de Dados",
                criterios_dict={"criterio_completo": "Proc vPro 64GB RAM"},
                agent=mock_agent,
                chunk_size=2,
                max_retries=1
            )

            assert len(results) == 5
            for item in results:
                assert item["result"]["status"] == "concluido"
                assert item["result"]["analise"]["escopo_contratado"] == "Equipamentos"

            assert mock_nblm_service.query_candidate.call_count == 5

    asyncio.run(run_test())


def test_analyze_batch_chunk_fallback_resilience():
    """
    Testa a resiliência e fallback granular: se um chunk falhar após os retries,
    aciona a LocalDeepAnalysisTool APENAS para os candidatos do chunk falho,
    mantendo os resultados bem-sucedidos dos outros chunks.
    """
    async def run_test():
        mock_nblm_service = AsyncMock(spec=NotebookLMService)
        mock_nblm_service.get_or_create_workspace_notebook.return_value = "nb_fallback_test"
        mock_nblm_service.sync_candidate_sources.return_value = ["src_1", "src_2", "src_3", "src_4"]

        json_response_ok = (
            '{"escopo_contratado": "Sucesso NotebookLM", "valores_encontrados": true, '
            '"compatibilidade_referencia": "ALTA"}'
        )

        async def side_effect_query(notebook_id, selected_sources, query):
            if "PNCP: 12345678000100-1-000003" in query or "PNCP: 12345678000100-1-000004" in query:
                raise TimeoutError("Erro de Timeout simulado no NotebookLM")
            return json_response_ok

        mock_nblm_service.query_candidate.side_effect = side_effect_query

        tool = NotebookLMDeepAnalysisTool(nblm_service=mock_nblm_service)

        candidates = []
        for i in range(1, 5):
            c = MagicMock(spec=WorkspaceCandidate)
            c.id = i
            c.numero_controle_pncp = f"12345678000100-1-00000{i}/2026"
            c.title = f"Candidato {i}"
            c.description = f"Descrição {i}"
            c.orgao_nome = f"Órgão {i}"
            candidates.append(c)

        mock_db = MagicMock()
        mock_ws = MagicMock(spec=Workspace)
        mock_ws.nome = "Workspace Fallback"
        mock_db.query().filter_by().first.return_value = mock_ws

        mock_local_tool = AsyncMock(spec=LocalDeepAnalysisTool)
        mock_local_tool.analyze.side_effect = lambda db, ws_id, cand, obj, crit, agent: {
            "status": "concluido",
            "analise": {
                "escopo_contratado": f"Sucesso Fallback Local C{cand.id}",
                "valores_encontrados": False,
                "compatibilidade_referencia": "MÉDIA"
            }
        }

        mock_agent = MagicMock(spec=MaestroAgentService)
        mock_agent.ingestion_service = MagicMock()
        mock_agent.local_tool = mock_local_tool
        mock_agent.get_candidate_detail_with_files.side_effect = lambda db, ws_id, cand_id: {
            "arquivos": [{"id": cand_id, "titulo": f"doc_{cand_id}.pdf", "tipo_documento_id": 6, "url": "http://ex.com/doc.pdf"}]
        }

        with patch("app.services.deep_analysis_tools.FiltragemArquivosService.filtrar_arquivos_licitacao") as mock_filter, \
             patch("app.services.deep_analysis_tools.asyncio.to_thread", new_callable=AsyncMock) as mock_to_thread:
            
            def mock_to_thread_impl(func, *args, **kwargs):
                if getattr(func, "__name__", "") == "descompactar_e_salvar_disco":
                    return [args[0]]
                if len(args) > 1:
                    return f"/tmp/doc_{args[1]}.pdf"
                return "/tmp/doc_1.pdf"

            mock_filter.side_effect = lambda modalidade_id, documentos: documentos
            mock_to_thread.side_effect = mock_to_thread_impl

            results = await tool.analyze_batch(
                db=mock_db,
                workspace_id="ws_fallback",
                candidates=candidates,
                objeto_ref="Nobreak 10kVA",
                criterios_dict={"criterio_completo": "Trifásico"},
                agent=mock_agent,
                chunk_size=2,
                max_retries=1
            )

            assert len(results) == 4

            res_c1 = next(r for r in results if r["candidate"].id == 1)
            res_c2 = next(r for r in results if r["candidate"].id == 2)
            assert res_c1["result"]["analise"]["escopo_contratado"] == "Sucesso NotebookLM"
            assert res_c2["result"]["analise"]["escopo_contratado"] == "Sucesso NotebookLM"

            res_c3 = next(r for r in results if r["candidate"].id == 3)
            res_c4 = next(r for r in results if r["candidate"].id == 4)
            assert res_c3["result"]["analise"]["escopo_contratado"] == "Sucesso Fallback Local C3"
            assert res_c4["result"]["analise"]["escopo_contratado"] == "Sucesso Fallback Local C4"

            assert mock_local_tool.analyze.call_count == 2

    asyncio.run(run_test())
