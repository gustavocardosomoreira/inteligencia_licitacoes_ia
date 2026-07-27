import abc
import json
import logging
import asyncio
from typing import List, Dict, Any, Optional, TYPE_CHECKING
from datetime import datetime
from sqlalchemy.orm import Session
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import PydanticOutputParser

from app.domain.models import ResultadoPesquisaMercado
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.files import FiltragemArquivosService
from app.services.pdf_extraction import extrair_texto_pdf
from app.services.notebooklm_service import NotebookLMService

if TYPE_CHECKING:
    from app.services.maestro_agent import MaestroAgentService

logger = logging.getLogger(__name__)

class BaseDeepAnalysisTool(abc.ABC):
    """Base class for deep analysis tools (Modular Architecture)."""
    @abc.abstractmethod
    async def analyze(self, db: Session, workspace_id: str, cand: WorkspaceCandidate, objeto_ref: str, criterios_dict: dict, agent: 'MaestroAgentService') -> Dict[str, Any]:
        pass

class LocalDeepAnalysisTool(BaseDeepAnalysisTool):
    """Fallback tool using local PyPDF extraction and multiple LangChain worker skills."""
    async def analyze(self, db: Session, workspace_id: str, cand: WorkspaceCandidate, objeto_ref: str, criterios_dict: dict, agent: 'MaestroAgentService') -> Dict[str, Any]:
        try:
            from app.services.maestro_agent import _load_skill_prompt
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            maestro_prompt_base = (ws.maestro_instructions if ws else None) or _load_skill_prompt("pesquisa_mercado")
            if not maestro_prompt_base:
                maestro_prompt_base = "Você é o Orquestrador Maestro de Pesquisa de Mercado. Consolide os relatórios dos subagentes no formato ResultadoPesquisaMercado."

            parser = PydanticOutputParser(pydantic_object=ResultadoPesquisaMercado)
            prompt_tmpl = PromptTemplate(
                template=maestro_prompt_base + "\n\n"
                "# CONTEXTO E DADOS\n"
                "Objeto Referência: {objeto_referencia}\n"
                "Órgão: {orgao_nome} ({uf})\n"
                "Título: {candidato_titulo}\n"
                "Valor PNCP: {candidato_valor}\n\n"
                "# RELATÓRIOS DAS MICRO-SKILLS DOS SUBAGENTES WORKER\n"
                "Escopo: {relatorio_escopo}\n"
                "Preços: {relatorio_precos}\n"
                "Especificações: {relatorio_specs}\n"
                "Compatibilidade Avaliada: {relatorio_compatibilidade}\n\n"
                "# FORMATO DE SAÍDA EXIGIDO (JSON)\n"
                "{format_instructions}",
                input_variables=["objeto_referencia", "orgao_nome", "uf", "candidato_titulo", "candidato_valor",
                                 "relatorio_escopo", "relatorio_precos", "relatorio_specs", "relatorio_compatibilidade"],
                partial_variables={"format_instructions": parser.get_format_instructions()}
            )
            chain = prompt_tmpl | agent.llm | parser

            detail = agent.get_candidate_detail_with_files(db, workspace_id, cand.id)
            arquivos = detail.get("arquivos", [])

            doc_objs = [
                type("Doc", (), {"id": a.get("id") or a.get("id_documento") or 0,
                                 "nome_arquivo": a.get("titulo") or a.get("tipo_documento_nome") or ""})()\
                for a in arquivos
            ]
            doc_objs_filtrados = FiltragemArquivosService.filtrar_arquivos_licitacao(modalidade_id=6, documentos=doc_objs)
            ids_aprovados = {d.id for d in doc_objs_filtrados}

            texto_acumulado = []
            import asyncio
            for arq in arquivos:
                doc_id = arq.get("id") or arq.get("id_documento")
                if doc_id and doc_id in ids_aprovados:
                    nome_raw = arq.get("titulo") or f"doc_{doc_id}.pdf"
                    # Pode envolver IO bloqueante, ideal seria to_thread se ingestion_service não for async
                    fpath = await asyncio.to_thread(
                        agent.ingestion_service.download_e_armazenar_arquivo,
                        cand.numero_controle_pncp,
                        doc_id,
                        nome_raw,
                        arq.get("url")
                    )
                    if fpath:
                        from app.utils.archive import descompactar_e_salvar_disco
                        unpacked_paths = await asyncio.to_thread(descompactar_e_salvar_disco, fpath)
                        for upath in unpacked_paths:
                            ext_res = await asyncio.to_thread(extrair_texto_pdf, upath, 30)
                            if ext_res.get("texto"):
                                texto_acumulado.append(f"--- DOCUMENTO: {os.path.basename(upath)} ---\n{ext_res['texto'][:15000]}")

            texto_final = "\n\n".join(texto_acumulado).strip() or "Nenhum texto pôde ser extraído dos anexos PDF."

            crit_comp = criterios_dict.get("criterio_completo", "") if criterios_dict else ""
            relatorios_worker = await asyncio.to_thread(
                agent.executar_subagentes_worker, texto_final, objeto_ref, crit_comp
            )

            analise = await chain.ainvoke({
                "objeto_referencia": objeto_ref,
                "orgao_nome": cand.orgao_nome or "Desconhecido",
                "uf": cand.uf or "BR",
                "candidato_titulo": cand.title or cand.description or "",
                "candidato_valor": f"{cand.valor_estimado:,.2f}" if cand.valor_estimado else "Não Informado",
                "relatorio_escopo": relatorios_worker.get("escopo", "N/A"),
                "relatorio_precos": relatorios_worker.get("precos", "N/A"),
                "relatorio_specs": relatorios_worker.get("specs", "N/A"),
                "relatorio_compatibilidade": relatorios_worker.get("compatibilidade", "N/A")
            })

            return {"status": "concluido", "analise": analise.model_dump()}

        except Exception as e:
            logger.error(f"Erro no LocalDeepAnalysisTool para candidato {cand.id}: {e}")
            return {"status": "erro", "erro": str(e)}

class NotebookLMDeepAnalysisTool(BaseDeepAnalysisTool):
    """Default tool leveraging Google NotebookLM zero-token RAG."""
    def __init__(self, nblm_service: NotebookLMService):
        self.nblm_service = nblm_service

    async def analyze_batch(
        self,
        db: Session,
        workspace_id: str,
        candidates: List[WorkspaceCandidate],
        objeto_ref: str,
        criterios_dict: dict,
        agent: 'MaestroAgentService',
        chunk_size: int = 4,
        max_retries: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Executa a análise profunda de uma lista de candidatos em modo lote (chunked map-reduce),
        sincronizando os documentos com o NotebookLM e dividindo o lote em chunks (3 a 5 itens).
        Aplica retry com exponential backoff e fallback granular por chunk para LocalDeepAnalysisTool.
        Retorna uma lista de dicionários no formato:
        [{"candidate": cand, "result": {"status": "concluido", "analise": dict} | {"status": "erro", ...}}, ...]
        """
        import asyncio
        from app.services.maestro_agent import _load_skill_prompt

        if not candidates:
            return []

        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        workspace_title = ws.nome if ws and ws.nome else f"Workspace {workspace_id}"

        notebook_id = await self.nblm_service.get_or_create_workspace_notebook(workspace_id, workspace_title)

        # 1. Download de todos os arquivos do lote e mapeamento candidato -> arquivos locais
        cand_files_map: Dict[int, List[str]] = {}
        all_local_paths: List[str] = []

        for cand in candidates:
            detail = agent.get_candidate_detail_with_files(db, workspace_id, cand.id)
            arquivos = detail.get("arquivos", [])

            doc_objs = [
                type("Doc", (), {"id": a.get("id") or a.get("id_documento") or 0,
                                 "nome_arquivo": a.get("titulo") or a.get("tipo_documento_nome") or ""})()\
                for a in arquivos
            ]
            doc_objs_filtrados = FiltragemArquivosService.filtrar_arquivos_licitacao(modalidade_id=6, documentos=doc_objs)
            ids_aprovados = {d.id for d in doc_objs_filtrados}

            local_pdf_paths = []
            for arq in arquivos:
                doc_id = arq.get("id") or arq.get("id_documento")
                if doc_id and doc_id in ids_aprovados:
                    nome_raw = arq.get("titulo") or f"doc_{doc_id}.pdf"
                    fpath = await asyncio.to_thread(
                        agent.ingestion_service.download_e_armazenar_arquivo,
                        cand.numero_controle_pncp,
                        doc_id,
                        nome_raw,
                        arq.get("url")
                    )
                    if fpath:
                        from app.utils.archive import descompactar_e_salvar_disco
                        unpacked_paths = await asyncio.to_thread(descompactar_e_salvar_disco, fpath)
                        local_pdf_paths.extend(unpacked_paths)

            cand_files_map[cand.id] = local_pdf_paths
            all_local_paths.extend(local_pdf_paths)

        # 2. Sincroniza todas as fontes únicas com o NotebookLM de uma vez
        unique_paths = list(dict.fromkeys(all_local_paths))
        source_ids = await self.nblm_service.sync_candidate_sources(notebook_id, unique_paths) if unique_paths else []
        path_to_source_id = dict(zip(unique_paths, source_ids))

        # Mapeia cada candidato às suas respectivas fontes (source_ids)
        cand_source_ids_map: Dict[int, List[str]] = {
            cand.id: [path_to_source_id[p] for p in cand_files_map.get(cand.id, []) if p in path_to_source_id]
            for cand in candidates
        }

        parser = PydanticOutputParser(pydantic_object=ResultadoPesquisaMercado)
        prompt_nblm = _load_skill_prompt("notebooklm_analyst")
        if not prompt_nblm:
            prompt_nblm = "Você é um especialista em licitações analisando documentos restritos."

        # 3. Fatiamento em chunks (3 a 5 itens)
        chunks = [candidates[i:i + chunk_size] for i in range(0, len(candidates), chunk_size)]
        batch_results: List[Dict[str, Any]] = []

        for chunk_idx, chunk in enumerate(chunks):
            logger.info(f"Processando chunk {chunk_idx + 1}/{len(chunks)} com {len(chunk)} candidatos...")
            
            chunk_sources = list(dict.fromkeys([
                src_id
                for cand in chunk
                for src_id in cand_source_ids_map.get(cand.id, [])
            ]))

            chunk_success = False
            chunk_cand_results: Dict[int, Dict[str, Any]] = {}
            retry_count = 0
            backoff = 1.0

            # Loop de retry com exponential backoff para a query do chunk
            while retry_count <= max_retries:
                try:
                    for cand in chunk:
                        cand_sources = cand_source_ids_map.get(cand.id, [])
                        selected_sources = cand_sources if cand_sources else chunk_sources

                        if not selected_sources:
                            raise ValueError("Nenhuma fonte PDF disponível no NotebookLM para este candidato.")

                        query = (

                            f"{prompt_nblm}\n\n"
                            f"Candidato: {cand.title or cand.description or ''} (PNCP: {cand.numero_controle_pncp})\n"
                            f"Órgão: {cand.orgao_nome or 'Desconhecido'}\n"
                            f"Objeto de Referência: {objeto_ref}\n"
                            f"Critérios Técnicos: {criterios_dict.get('criterio_completo', '')}\n\n"
                            "Sua resposta DEVE ser estritamente no seguinte formato JSON:\n"
                            f"{parser.get_format_instructions()}"
                        )

                        json_response = await self.nblm_service.query_candidate(
                            notebook_id,
                            selected_sources,
                            query
                        )
                        analise_pydantic = parser.parse(json_response)
                        chunk_cand_results[cand.id] = {
                            "status": "concluido",
                            "analise": analise_pydantic.model_dump()
                        }

                    chunk_success = True
                    break

                except Exception as e:
                    retry_count += 1
                    if retry_count > max_retries:
                        logger.error(
                            f"Chunk {chunk_idx + 1} falhou após {max_retries} tentativas: {e}. "
                            "Acionando LocalDeepAnalysisTool como fallback apenas para este chunk."
                        )
                        break
                    logger.warning(
                        f"Tentativa {retry_count} falhou no chunk {chunk_idx + 1}: {e}. "
                        f"Aguardando {backoff}s para retry (exponential backoff)..."
                    )
                    await asyncio.sleep(backoff)
                    backoff *= 2.0

            if chunk_success:
                for cand in chunk:
                    batch_results.append({
                        "candidate": cand,
                        "result": chunk_cand_results[cand.id]
                    })
            else:
                # Fallback granular: executa LocalDeepAnalysisTool APENAS para os candidatos do chunk falho
                for cand in chunk:
                    logger.info(f"Executando LocalDeepAnalysisTool fallback para candidato {cand.id} no chunk {chunk_idx + 1}")
                    fallback_res = await agent.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict, agent)
                    batch_results.append({
                        "candidate": cand,
                        "result": fallback_res
                    })

        return batch_results

    async def analyze(self, db: Session, workspace_id: str, cand: WorkspaceCandidate, objeto_ref: str, criterios_dict: dict, agent: 'MaestroAgentService') -> Dict[str, Any]:
        results = await self.analyze_batch(db, workspace_id, [cand], objeto_ref, criterios_dict, agent)
        if results:
            return results[0]["result"]
        return {"status": "erro", "erro": "Nenhum resultado gerado pelo NotebookLM."}

