import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session


from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.models import ResultadoPesquisaMercado
from app.services.files import FiltragemArquivosService, TECHNICAL_IDS
from app.services.pdf_extraction import extrair_texto_pdf
from app.services.ingestion import IngestionService
from app.llm.router import RouterLLM
from app.services.notebooklm_service import NotebookLMService
from app.services.deep_analysis_tools import LocalDeepAnalysisTool, NotebookLMDeepAnalysisTool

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
    Para o tier 'maestro', força o filtro/priorização de modelos da família Gemini Pro (ex: gemini-1.5-pro, gemini-2.0-pro-exp).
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

        if tier == "maestro" and providers:
            # Prioriza modelos da família Gemini Pro (ex: gemini-1.5-pro, gemini-2.0-pro-exp)
            def maestro_sort_key(p):
                m = (p.model or "").lower()
                is_gemini_pro = "gemini" in m and "pro" in m
                return (0 if is_gemini_pro else 1, p.priority, p.id)
            providers.sort(key=maestro_sort_key)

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

    if tier == "maestro":
        default_configs = [
            {"model": "gemini-1.5-pro", "api_key": os.getenv("GEMINI_API_KEY", "")},
            {"model": "gemini-2.0-pro-exp", "api_key": os.getenv("GEMINI_API_KEY", "")}
        ]
        return RouterLLM(models_config=default_configs)

    return RouterLLM()


class MaestroAgentService:
    def __init__(
        self,
        llm: Optional[RouterLLM] = None,
        worker_llm: Optional[RouterLLM] = None,
        ingestion_service: Optional[IngestionService] = None,
        notebooklm_service: Optional[NotebookLMService] = None
    ):
        self.llm = llm or get_router_for_tier("maestro")
        self.worker_llm = worker_llm or get_router_for_tier("worker")
        self.ingestion_service = ingestion_service or IngestionService()
        self.notebooklm_service = notebooklm_service
        self.local_tool = LocalDeepAnalysisTool()
        self.notebooklm_tool = NotebookLMDeepAnalysisTool(self.notebooklm_service) if self.notebooklm_service else None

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

    async def executar_analise_profunda_amostra(
        self,
        db: Session,
        workspace_id: str,
        limit: int = 10,
        apenas_potencial: Optional[str] = "ALTO",
        force_local: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Fase 2: Análise Profunda Seletiva com Orquestração de Subagentes.
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            return []

        criterios_dict = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json or {}
        objeto_ref = criterios_dict.get("objeto", ws.descricao_necessidade)

        query = db.query(WorkspaceCandidate).filter(
            WorkspaceCandidate.workspace_id == workspace_id,
            WorkspaceCandidate.triagem_resultado.in_(["MATCH", "COMPLETO", "PARCIAL"]),
            WorkspaceCandidate.analise_profunda_status.in_(["scanned", "pending", None])
        )
        if apenas_potencial:
            candidates = query.filter(WorkspaceCandidate.potencial_aprofundamento == apenas_potencial).order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()
            if not candidates:
                logger.info(f"Nenhum candidato com potencial '{apenas_potencial}' encontrado. Aplicando fallback para todos os potenciais.")
                candidates = query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()
        else:
            candidates = query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limit).all()

        resultados = []

        if not candidates:
            logger.warning(f"Nenhum candidato apto encontrado no workspace {workspace_id} para análise profunda.")
            return []


        # Roteamento de Tool: NotebookLM em lote (analyze_batch) vs Local Deep Analysis Tool
        if self.notebooklm_tool and not force_local:
            logger.info(f"Roteando lote de {len(candidates)} candidatos para NotebookLMDeepAnalysisTool.analyze_batch")
            batch_output = await self.notebooklm_tool.analyze_batch(
                db=db,
                workspace_id=workspace_id,
                candidates=candidates,
                objeto_ref=objeto_ref,
                criterios_dict=criterios_dict,
                agent=self
            )
            for item in batch_output:
                cand = item["candidate"]
                res = item["result"]
                if res.get("status") == "concluido":
                    cand.analise_profunda_json = json.dumps(res.get("analise"), ensure_ascii=False)
                    cand.analise_profunda_status = "analyzed"
                    cand.analise_profunda_updated_at = datetime.now(timezone.utc)
                    db.commit()

                    resultados.append({
                        "candidate_id": cand.id,
                        "numero_controle_pncp": cand.numero_controle_pncp,
                        "orgao_nome": cand.orgao_nome,
                        "analise_profunda": res.get("analise")
                    })
                else:
                    cand.analise_profunda_status = "failed"
                    db.commit()
        else:
            logger.info(f"Roteando {len(candidates)} candidatos para LocalDeepAnalysisTool")
            for cand in candidates:
                res = await self.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict, self)
                if res.get("status") == "concluido":
                    cand.analise_profunda_json = json.dumps(res.get("analise"), ensure_ascii=False)
                    cand.analise_profunda_status = "analyzed"
                    cand.analise_profunda_updated_at = datetime.now(timezone.utc)
                    db.commit()


                    resultados.append({
                        "candidate_id": cand.id,
                        "numero_controle_pncp": cand.numero_controle_pncp,
                        "orgao_nome": cand.orgao_nome,
                        "analise_profunda": res.get("analise")
                    })
                else:
                    cand.analise_profunda_status = "failed"
                    db.commit()

        return resultados

    def get_candidate_detail_with_files(self, db: Session, workspace_id: str, candidate_id: int) -> Dict[str, Any]:
        """Auxiliar para carregar metadados e arquivos do candidato."""
        from app.services.workspace_service import WorkspaceService
        ws_svc = WorkspaceService(ingestion_service=self.ingestion_service)
        return ws_svc.get_candidate_detail(db, workspace_id, candidate_id) or {}
