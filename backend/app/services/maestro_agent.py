import os
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.models import ResultadoPesquisaMercado
from app.services.files import FiltragemArquivosService, TECHNICAL_IDS
from app.services.pdf_extraction import extrair_texto_pdf
from app.services.ingestion import IngestionService
from app.llm.router import RouterLLM

logger = logging.getLogger(__name__)

def _load_skill_prompt(skill_name: str) -> str:
    """Carrega o conteúdo Markdown de uma skill localizada em backend/app/skills/."""
    skills_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills")
    file_path = os.path.join(skills_dir, f"{skill_name}.md")
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            logger.warning(f"Erro ao ler skill '{skill_name}': {e}")
    return ""

def get_router_for_tier(tier: str = "any") -> RouterLLM:
    """
    Retorna uma instância de RouterLLM configurada com providers habilitados do tier solicitado ('maestro', 'worker', ou 'any').
    Se nenhum provider do tier específico estiver ativo, faz fallback para todos os ativos ('any').
    """
    from app.db.session import SessionLocal
    from app.db.models import LLMProvider

    db = SessionLocal()
    try:
        query = db.query(LLMProvider).filter(LLMProvider.enabled == True)
        if tier in ("maestro", "worker"):
            tier_query = query.filter(LLMProvider.tier == tier)
            providers = tier_query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
            if not providers:
                logger.info(f"Nenhum LLMProvider ativo encontrado para tier '{tier}'. Aplicando fallback para tier 'any'.")
                providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
        else:
            providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()

        if providers:
            configs = [
                {"model": p.model, "api_key": p.api_key or "", "api_base": p.api_base}
                for p in providers
            ]
            return RouterLLM(models_config=configs)
    except Exception as e:
        logger.warning(f"Erro ao filtrar LLMProvider por tier '{tier}': {e}. Usando RouterLLM padrão.")
    finally:
        db.close()

    return RouterLLM()


class MaestroAgentService:
    def __init__(
        self,
        llm: Optional[RouterLLM] = None,
        worker_llm: Optional[RouterLLM] = None,
        ingestion_service: Optional[IngestionService] = None
    ):
        self.llm = llm or get_router_for_tier("maestro")
        self.worker_llm = worker_llm or get_router_for_tier("worker")
        self.ingestion_service = ingestion_service or IngestionService()

    def executar_varredura_rapida(self, db: Session, workspace_id: str) -> Dict[str, Any]:
        """
        Fase 1: Varredura Rápida (Custo $0.01/item).
        Avalia o potencial de aprofundamento de todos os candidatos aprovados na triagem SLM
        baseando-se nos metadados e nomes dos arquivos anexos (sem ler PDFs).
        """
        candidates = db.query(WorkspaceCandidate).filter(
            WorkspaceCandidate.workspace_id == workspace_id,
            WorkspaceCandidate.triagem_resultado.in_(["MATCH", "COMPLETO", "PARCIAL"])
        ).all()

        resumo_potenciais = {"ALTO": 0, "MÉDIO": 0, "BAIXO": 0}
        candidatos_atualizados = []

        for cand in candidates:
            potencial = "BAIXO"
            arquivos = json.loads(cand.arquivos_json) if cand.arquivos_json else []
            
            if arquivos:
                has_tech_doc = any(
                    arq.get("tipo_documento_id") in TECHNICAL_IDS or
                    any(t in (arq.get("titulo") or "").lower() for t in ["termo", "referencia", "projeto", "memorial", "planilha", "orcament"])
                    for arq in arquivos
                )
                has_edital = any(arq.get("tipo_documento_id") == 2 or "edital" in (arq.get("titulo") or "").lower() for arq in arquivos)

                if has_tech_doc:
                    potencial = "ALTO"
                elif has_edital:
                    potencial = "MÉDIO"
            elif cand.triagem_resultado in ["MATCH", "COMPLETO"]:
                potencial = "MÉDIO"

            cand.potencial_aprofundamento = potencial
            cand.analise_profunda_status = "scanned"
            resumo_potenciais[potencial] += 1
            candidatos_atualizados.append(cand)

        db.commit()

        return {
            "workspace_id": workspace_id,
            "total_avaliados": len(candidates),
            "resumo_potenciais": resumo_potenciais,
            "status": "checkpoint_varredura_completa"
        }

    def executar_subagentes_worker(
        self,
        texto_documento: str,
        objeto_ref: str,
        crit_comp: str
    ) -> Dict[str, str]:
        """
        Executa sequencialmente as 4 micro-skills de Worker usando o worker_llm.
        Retorna dicionário com os relatórios das micro-skills.
        """
        from langchain_core.prompts import PromptTemplate
        from langchain_core.output_parsers import StrOutputParser

        str_parser = StrOutputParser()
        relatorios = {}

        # 1. Micro-Skill: analisar_escopo
        prompt_escopo = _load_skill_prompt("analisar_escopo")
        if prompt_escopo:
            tmpl = PromptTemplate.from_template(
                prompt_escopo + "\n\nTEXTO DO DOCUMENTO:\n{texto_documento}"
            )
            chain = tmpl | self.worker_llm | str_parser
            try:
                relatorios["escopo"] = chain.invoke({"texto_documento": texto_documento[:20000]})
            except Exception as e:
                logger.warning(f"Erro na micro-skill analisar_escopo: {e}")
                relatorios["escopo"] = "Não foi possível analisar o escopo."

        # 2. Micro-Skill: extrair_precos
        prompt_precos = _load_skill_prompt("extrair_precos")
        if prompt_precos:
            tmpl = PromptTemplate.from_template(
                prompt_precos + "\n\nTEXTO DO DOCUMENTO:\n{texto_documento}"
            )
            chain = tmpl | self.worker_llm | str_parser
            try:
                relatorios["precos"] = chain.invoke({"texto_documento": texto_documento[:20000]})
            except Exception as e:
                logger.warning(f"Erro na micro-skill extrair_precos: {e}")
                relatorios["precos"] = "Não foi possível extrair preços."

        # 3. Micro-Skill: comparar_specs
        prompt_specs = _load_skill_prompt("comparar_specs")
        if prompt_specs:
            tmpl = PromptTemplate.from_template(
                prompt_specs + "\n\nCRITÉRIO COMPLETO:\n{criterio_completo}\n\nTEXTO DO DOCUMENTO:\n{texto_documento}"
            )
            chain = tmpl | self.worker_llm | str_parser
            try:
                relatorios["specs"] = chain.invoke({
                    "criterio_completo": crit_comp or "N/A",
                    "texto_documento": texto_documento[:20000]
                })
            except Exception as e:
                logger.warning(f"Erro na micro-skill comparar_specs: {e}")
                relatorios["specs"] = "Não foi possível comparar especificações."

        # 4. Micro-Skill: avaliar_compatibilidade
        prompt_comp = _load_skill_prompt("avaliar_compatibilidade")
        if prompt_comp:
            tmpl = PromptTemplate.from_template(
                prompt_comp + "\n\nRELATÓRIO DE ESCOPO:\n{escopo}\n\nRELATÓRIO DE PREÇOS:\n{precos}\n\nRELATÓRIO DE SPECS:\n{specs}"
            )
            chain = tmpl | self.worker_llm | str_parser
            try:
                relatorios["compatibilidade"] = chain.invoke({
                    "escopo": relatorios.get("escopo", ""),
                    "precos": relatorios.get("precos", ""),
                    "specs": relatorios.get("specs", "")
                })
            except Exception as e:
                logger.warning(f"Erro na micro-skill avaliar_compatibilidade: {e}")
                relatorios["compatibilidade"] = "Não foi possível avaliar compatibilidade."

        return relatorios

    def executar_analise_profunda_amostra(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 10,
        apenas_potencial: Optional[str] = "ALTO"
    ) -> List[Dict[str, Any]]:
        """
        Fase 2: Análise Profunda Seletiva com Orquestração de Subagentes.
        """
        from langchain_core.prompts import PromptTemplate
        from langchain_core.output_parsers import PydanticOutputParser

        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            return []

        criterios_dict = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json or {}
        objeto_ref = criterios_dict.get("objeto", ws.descricao_necessidade)
        crit_comp = criterios_dict.get("criterio_completo", "")
        crit_parc = criterios_dict.get("criterio_parcial", "")

        # Usa as instruções dinâmicas/evoluídas do Maestro no workspace se existirem, senão a skill padrão
        maestro_prompt_base = ws.maestro_instructions or _load_skill_prompt("pesquisa_mercado")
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
        chain = prompt_tmpl | self.llm | parser

        query = db.query(WorkspaceCandidate).filter(
            WorkspaceCandidate.workspace_id == workspace_id,
            WorkspaceCandidate.triagem_resultado.in_(["MATCH", "COMPLETO", "PARCIAL"]),
            WorkspaceCandidate.analise_profunda_status.in_(["scanned", "pending", None])
        )
        if apenas_potencial:
            query = query.filter(WorkspaceCandidate.potencial_aprofundamento == apenas_potencial)

        candidates = query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()
        resultados = []

        for cand in candidates:
            detail = self.get_candidate_detail_with_files(db, workspace_id, cand.id)
            arquivos = detail.get("arquivos", [])
            
            doc_objs = [
                type("Doc", (), {"id": a.get("id") or a.get("id_documento") or 0, "nome_arquivo": a.get("titulo") or a.get("tipo_documento_nome") or ""})()
                for a in arquivos
            ]
            doc_objs_filtrados = FiltragemArquivosService.filtrar_arquivos_licitacao(modalidade_id=6, documentos=doc_objs)
            ids_aprovados = {d.id for d in doc_objs_filtrados}

            texto_acumulado = []
            for arq in arquivos:
                doc_id = arq.get("id") or arq.get("id_documento")
                if doc_id and doc_id in ids_aprovados:
                    nome_raw = arq.get("titulo") or f"doc_{doc_id}.pdf"
                    fpath = self.ingestion_service.download_e_armazenar_arquivo(
                        numero_controle_pncp=cand.numero_controle_pncp,
                        id_documento=doc_id,
                        nome_arquivo=nome_raw,
                        url_direta=arq.get("url")
                    )
                    if fpath:
                        ext_res = extrair_texto_pdf(fpath, max_pages=30)
                        if ext_res.get("texto"):
                            texto_acumulado.append(f"--- DOCUMENTO: {nome_raw} ---\n{ext_res['texto'][:15000]}")

            texto_final = "\n\n".join(texto_acumulado).strip() or "Nenhum texto pôde ser extraído dos anexos PDF."

            # Pass 1: Executa subagentes Worker para extração especializada
            relatorios_worker = self.executar_subagentes_worker(texto_final, objeto_ref, crit_comp)

            # Pass 2: Maestro consolida resultados
            try:
                analise_pydantic: ResultadoPesquisaMercado = chain.invoke({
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

                cand.analise_profunda_json = json.dumps(analise_pydantic.model_dump(), ensure_ascii=False)
                cand.analise_profunda_status = "analyzed"
                cand.analise_profunda_updated_at = datetime.utcnow()
                db.commit()

                resultados.append({
                    "candidate_id": cand.id,
                    "numero_controle_pncp": cand.numero_controle_pncp,
                    "orgao_nome": cand.orgao_nome,
                    "analise_profunda": analise_pydantic.model_dump()
                })
            except Exception as e:
                logger.error(f"Erro na análise profunda do candidato {cand.id}: {e}")
                cand.analise_profunda_status = "failed"
                db.commit()

        return resultados

    def get_candidate_detail_with_files(self, db: Session, workspace_id: str, candidate_id: int) -> Dict[str, Any]:
        """Auxiliar para carregar metadados e arquivos do candidato."""
        from app.services.workspace_service import WorkspaceService
        ws_svc = WorkspaceService(ingestion_service=self.ingestion_service)
        return ws_svc.get_candidate_detail(db, workspace_id, candidate_id) or {}
