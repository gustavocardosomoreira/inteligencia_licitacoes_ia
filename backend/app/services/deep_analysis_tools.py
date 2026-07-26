import abc
import json
import logging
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
                        ext_res = await asyncio.to_thread(extrair_texto_pdf, fpath, 30)
                        if ext_res.get("texto"):
                            texto_acumulado.append(f"--- DOCUMENTO: {nome_raw} ---\n{ext_res['texto'][:15000]}")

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

    async def analyze(self, db: Session, workspace_id: str, cand: WorkspaceCandidate, objeto_ref: str, criterios_dict: dict, agent: 'MaestroAgentService') -> Dict[str, Any]:
        try:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            workspace_title = ws.nome if ws and ws.nome else f"Workspace {workspace_id}"
            
            notebook_id = await self.nblm_service.get_or_create_workspace_notebook(workspace_id, workspace_title)
            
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
            import asyncio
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
                        local_pdf_paths.append(fpath)

            source_ids = await self.nblm_service.sync_candidate_sources(notebook_id, local_pdf_paths)
            
            if not source_ids:
                return {"status": "erro", "erro": "Nenhuma fonte pôde ser enviada para o NotebookLM."}

            parser = PydanticOutputParser(pydantic_object=ResultadoPesquisaMercado)
            
            from app.services.maestro_agent import _load_skill_prompt
            prompt_nblm = _load_skill_prompt("notebooklm_analyst")
            if not prompt_nblm:
                prompt_nblm = "Você é um especialista em licitações analisando documentos restritos."
                
            query = (
                f"{prompt_nblm}\n\n"
                f"Objeto de Referência: {objeto_ref}\n"
                f"Critérios Técnicos: {criterios_dict.get('criterio_completo', '')}\n\n"
                "Sua resposta DEVE ser estritamente no seguinte formato JSON:\n"
                f"{parser.get_format_instructions()}"
            )
            
            json_response = await self.nblm_service.query_candidate(notebook_id, source_ids, query)
            
            try:
                analise_pydantic = parser.parse(json_response)
                return {"status": "concluido", "analise": analise_pydantic.model_dump()}
            except Exception as parse_e:
                logger.error(f"Erro ao parsear JSON do NotebookLM: {parse_e}\nResposta: {json_response}")
                return {"status": "erro", "erro": f"Falha no parse do JSON: {parse_e}"}

        except Exception as e:
            logger.error(f"Erro no NotebookLMDeepAnalysisTool para candidato {cand.id}: {e}")
            return {"status": "erro", "erro": str(e)}
