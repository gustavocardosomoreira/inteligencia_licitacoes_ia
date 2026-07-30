import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, AsyncGenerator
from sqlalchemy.orm import Session

from google.antigravity import Agent, LocalAgentConfig, CapabilitiesConfig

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


# Declaração das Ferramentas Cliente (Fire-and-Forget, unidirecionais para UI React)
CLIENT_TOOLS = [
    {
        "name": "destacar_candidato",
        "description": "Destaca visualmente um card de candidato na fila da UI por alguns segundos (Fire-and-Forget).",
        "parameters": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "string", "description": "ID do candidato a destacar"}
            },
            "required": ["candidate_id"]
        }
    },
    {
        "name": "filtrar_lista",
        "description": "Aplica um filtro instantâneo de texto na lista/fila de candidatos da UI (Fire-and-Forget).",
        "parameters": {
            "type": "object",
            "properties": {
                "termo": {"type": "string", "description": "Termo de busca/filtro a aplicar"}
            },
            "required": ["termo"]
        }
    },
    {
        "name": "rolar_para_card",
        "description": "Executa scroll suave no contêiner da UI até o card do candidato informado (Fire-and-Forget).",
        "parameters": {
            "type": "object",
            "properties": {
                "candidate_id": {"type": "string", "description": "ID do candidato para focalizar com scroll"}
            },
            "required": ["candidate_id"]
        }
    }
]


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
        self.local_tool = LocalDeepAnalysisTool(
            llm=self.llm,
            ingestion_service=self.ingestion_service,
            worker_executor=self.executar_subagentes_worker
        )
        self.notebooklm_tool = NotebookLMDeepAnalysisTool(
            nblm_service=self.notebooklm_service,
            ingestion_service=self.ingestion_service,
            local_tool=self.local_tool
        ) if self.notebooklm_service else None
        self.client_tools = CLIENT_TOOLS
        self.agent_harness = Agent(config=LocalAgentConfig(capabilities=CapabilitiesConfig(compaction_threshold=50000)))

    def destacar_candidato(self, candidate_id: Any) -> Dict[str, Any]:
        """Ferramenta cliente Fire-and-Forget para destacar visualmente um edital na UI."""
        return {
            "tool_name": "destacar_candidato",
            "arguments": {"candidate_id": str(candidate_id)}
        }

    def filtrar_lista(self, termo: str) -> Dict[str, Any]:
        """Ferramenta cliente Fire-and-Forget para aplicar filtro de busca na UI."""
        return {
            "tool_name": "filtrar_lista",
            "arguments": {"termo": termo}
        }

    def rolar_para_card(self, candidate_id: Any) -> Dict[str, Any]:
        """Ferramenta cliente Fire-and-Forget para rolar até o edital na UI."""
        return {
            "tool_name": "rolar_para_card",
            "arguments": {"candidate_id": str(candidate_id)}
        }

    def get_sdk_conversation_id(self, db: Session, workspace_id: str) -> Optional[str]:
        """Obtém o sdk_conversation_id salvo no banco SQLite para o workspace especificado."""
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        return ws.sdk_conversation_id if ws else None

    def save_sdk_conversation_id(self, db: Session, workspace_id: str, conversation_id: str) -> Optional[str]:
        """Salva ou atualiza o sdk_conversation_id para o workspace especificado no banco SQLite."""
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if ws:
            ws.sdk_conversation_id = conversation_id
            db.commit()
            return ws.sdk_conversation_id
        return None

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

    async def analisar_candidato_individual(
        self,
        db: Session,
        workspace_id: str,
        cand: WorkspaceCandidate,
        objeto_ref: str,
        criterios_dict: dict,
        force_local: bool = False
    ) -> Dict[str, Any]:
        """Wrapper assíncrono para analisar um único candidato com a orquestração de subagentes / tools modulares."""
        try:
            if self.notebooklm_tool and not force_local:
                logger.info(f"Roteando candidato {cand.id} para NotebookLMDeepAnalysisTool")
                res = await self.notebooklm_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict)
                if res.get("status") == "erro":
                    logger.warning(f"NotebookLM falhou. Fazendo fallback para LocalDeepAnalysisTool para candidato {cand.id}")
                    res = await self.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict)
            else:
                logger.info(f"Roteando candidato {cand.id} para LocalDeepAnalysisTool")
                res = await self.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict)

            if res.get("status") == "concluido":
                cand.analise_profunda_json = json.dumps(res.get("analise"), ensure_ascii=False)
                cand.analise_profunda_status = "analyzed"
                cand.analise_profunda_updated_at = datetime.now(timezone.utc)
                db.commit()
                return res
            else:
                cand.analise_profunda_status = "failed"
                db.commit()
                return res

        except Exception as e:
            logger.error(f"Erro ao analisar candidato {cand.id}: {e}")
            cand.analise_profunda_status = "failed"
            db.commit()
            return {"status": "erro", "erro": str(e)}

    async def run_analysis(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Optional[List[int]] = None,
        checkpoint_queue: Optional[Any] = None,
        cancel_event: Optional[Any] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Generator async de orquestração agêntica da Análise Profunda.
        Emite eventos de domínio puros sem acoplamento com transporte SSE:
          - iniciando
          - varredura
          - checkpoint
          - analisando
          - candidato
          - concluido
          - erro
        """
        import asyncio
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        criterios_dict = json.loads(ws.criterios_json) if ws and isinstance(ws.criterios_json, str) else {}
        objeto_ref = criterios_dict.get("objeto", ws.descricao_necessidade if ws else "")

        try:
            if not candidate_ids:
                # --- Fase 1: Varredura Rápida ---
                yield {"type": "iniciando", "payload": {"mensagem": "Iniciando Varredura Rápida de documentos..."}}
                yield {"type": "raciocinio", "payload": {"thoughts": "Iniciando Varredura Rápida de documentos para priorização dos candidatos..."}}
                yield {"type": "tool_call", "payload": {"tool_name": "executar_varredura_rapida", "arguments": {"workspace_id": workspace_id}}}
                await asyncio.sleep(0)

                scan_result = await asyncio.to_thread(self.executar_varredura_rapida, db, workspace_id)
                resumo = scan_result.get("resumo_potenciais", {})
                total = scan_result.get("total_avaliados", 0)

                yield {
                    "type": "varredura",
                    "payload": {
                        "total_avaliados": total,
                        "resumo_potenciais": resumo,
                        "mensagem": (
                            f"Dos {total} aprovados: "
                            f"{resumo.get('ALTO', 0)} com documentação rica (ALTO), "
                            f"{resumo.get('MÉDIO', 0)} com documentação média (MÉDIO), "
                            f"{resumo.get('BAIXO', 0)} com documentação fraca (BAIXO)."
                        )
                    }
                }

                # --- CHECKPOINT 1 CONDICIONAL (Art. 23 Quorum Check) ---
                auto_aprovar = resumo.get('ALTO', 0) >= 3
                if auto_aprovar:
                    logger.info("Quórum de 3+ contratações MATCH 100% alcançado. Auto-aprovando prosseguimento sem bloqueio HITL.")
                    decisao_payload = {"acao": "expandir", "apenas_potencial": "ALTO", "limite": 10}
                else:
                    yield {
                        "type": "checkpoint",
                        "payload": {
                            "checkpoint_id": "cp1",
                            "mensagem": (
                                f"Varredura concluída: {resumo.get('ALTO', 0)} contratações com documentação rica (MATCH 100%). "
                                "Há itens parciais para completar a pesquisa de mercado (Art. 23). Como prefere prosseguir?"
                            ),
                            "opcoes": ["expandir", "apenas_100", "redirecionar", "parar"]
                        }
                    }

                    if checkpoint_queue:
                        try:
                            decisao_payload = await asyncio.wait_for(checkpoint_queue.get(), timeout=600)
                        except asyncio.TimeoutError:
                            yield {"type": "erro", "payload": {"mensagem": "Timeout aguardando resposta do checkpoint."}}
                            return
                    else:
                        decisao_payload = {"acao": "expandir", "apenas_potencial": "ALTO", "limite": 10}

                acao = decisao_payload.get("acao", "expandir")
                filtro_uf = decisao_payload.get("filtro_uf")
                apenas_potencial = decisao_payload.get("apenas_potencial", "ALTO")
                limite = decisao_payload.get("limite", 10)
                mensagem_livre = decisao_payload.get("mensagem_livre")

                if mensagem_livre and ws:
                    ws.maestro_instructions = (
                        (ws.maestro_instructions or "") +
                        f"\n\n[Instrução do Usuário - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}]: {mensagem_livre}"
                    ).strip()
                    ws.maestro_instructions_updated_at = datetime.now(timezone.utc)
                    db.commit()

                if acao == "parar" or (cancel_event and cancel_event.is_set()):
                    yield {"type": "concluido", "payload": {"mensagem": "Análise encerrada pelo usuário após varredura.", "analisados": 0}}
                    return
            else:
                yield {"type": "iniciando", "payload": {"mensagem": f"Iniciando Análise Profunda Direta para {len(candidate_ids)} candidato(s)..."}}
                await asyncio.sleep(0)
                apenas_potencial = None
                filtro_uf = None
                limite = len(candidate_ids)

            # --- Fase 2: Análise Profunda Iterativa ---
            query = db.query(WorkspaceCandidate).filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.triagem_resultado.in_(["MATCH", "COMPLETO", "PARCIAL"])
            )

            if candidate_ids:
                candidates = query.filter(WorkspaceCandidate.id.in_(candidate_ids)).all()
            else:
                query = query.filter(WorkspaceCandidate.analise_profunda_status.in_(["scanned", "pending", None]))
                if apenas_potencial:
                    filtered_query = query.filter(WorkspaceCandidate.potencial_aprofundamento == apenas_potencial)
                    if filtro_uf:
                        filtered_query = filtered_query.filter(WorkspaceCandidate.uf == filtro_uf.upper())
                    candidates = filtered_query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limite).all()
                    if not candidates:
                        logger.info(f"Filtro '{apenas_potencial}' retornou 0 candidatos. Fazendo fallback para candidatos disponíveis.")
                        fallback_query = query
                        if filtro_uf:
                            fallback_query = fallback_query.filter(WorkspaceCandidate.uf == filtro_uf.upper())
                        candidates = fallback_query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limite).all()
                else:
                    if filtro_uf:
                        query = query.filter(WorkspaceCandidate.uf == filtro_uf.upper())
                    candidates = query.order_by(WorkspaceCandidate.blended_rank.asc()).limit(limite).all()

            total_fase2 = len(candidates)
            analisados = 0

            for idx, cand in enumerate(candidates):
                if cancel_event and cancel_event.is_set():
                    break

                yield {
                    "type": "analisando",
                    "payload": {
                        "candidato_id": cand.id,
                        "orgao_nome": cand.orgao_nome,
                        "progresso": {"atual": idx + 1, "total": total_fase2}
                    }
                }
                yield {
                    "type": "tool_call",
                    "payload": self.destacar_candidato(cand.id)
                }
                yield {
                    "type": "raciocinio",
                    "payload": {"thoughts": f"Analisando documentação e requisitos técnicos do candidato {cand.id} ({cand.orgao_nome})..."}
                }
                yield {
                    "type": "tool_call",
                    "payload": {
                        "tool_name": "analisar_candidato_individual",
                        "arguments": {"candidato_id": cand.id, "orgao_nome": cand.orgao_nome}
                    }
                }
                await asyncio.sleep(0)

                resultado = await self.analisar_candidato_individual(
                    db, workspace_id, cand, objeto_ref, criterios_dict
                )
                analisados += 1

                yield {
                    "type": "candidato",
                    "payload": {
                        "candidato_id": cand.id,
                        "orgao_nome": cand.orgao_nome,
                        "uf": cand.uf,
                        "status": resultado.get("status", "concluido"),
                        "analise": resultado.get("analise"),
                        "erro": resultado.get("erro"),
                        "progresso": {"atual": analisados, "total": total_fase2}
                    }
                }

                if analisados > 0 and analisados % 10 == 0 and analisados < total_fase2:
                    yield {
                        "type": "checkpoint",
                        "payload": {
                            "checkpoint_id": f"cp_{analisados}",
                            "mensagem": (
                                f"{analisados}/{total_fase2} analisados. "
                                "Deseja continuar, redirecionar ou encerrar?"
                            ),
                            "opcoes": ["expandir", "redirecionar", "parar"]
                        }
                    }
                    if checkpoint_queue:
                        try:
                            decisao_int = await asyncio.wait_for(checkpoint_queue.get(), timeout=600)
                            if decisao_int.get("acao") == "parar":
                                break
                        except asyncio.TimeoutError:
                            break

            yield {
                "type": "concluido",
                "payload": {
                    "mensagem": f"Análise profunda concluída: {analisados} contratações analisadas.",
                    "analisados": analisados
                }
            }
        except Exception as e:
            logger.exception(f"Erro na execução da análise para workspace {workspace_id}: {e}")
            yield {"type": "erro", "payload": {"mensagem": str(e)}}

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

        if self.notebooklm_tool and not force_local:
            logger.info(f"Roteando lote de {len(candidates)} candidatos para NotebookLMDeepAnalysisTool.analyze_batch")
            batch_output = await self.notebooklm_tool.analyze_batch(
                db=db,
                workspace_id=workspace_id,
                candidates=candidates,
                objeto_ref=objeto_ref,
                criterios_dict=criterios_dict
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
                res = await self.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict)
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

