from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import json
import logging
import uuid
import asyncio
from concurrent.futures import ThreadPoolExecutor

from datetime import datetime, timedelta
from sqlalchemy import func
from app.db.session import get_db, SessionLocal, engine
from app.db.models import (
    CacheContratacao,
    CacheArquivo,
    LLMProvider,
    LLMCallLog,
    WorkflowProgress,
)
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.models import CriteriosBusca, LLMProviderSchema, LLMProviderOrderSchema, LLMToggleSchema
from app.llm.factory import obter_llm
from app.llm.circuit_breaker import circuit_breaker
from app.llm.router import check_model_rate_limit
from app.services.triage import TriageService
from app.services.ingestion import IngestionService
from app.services.backup import BackupService
from app.workflows.hitl import workflow_app
from app.integrations.pncp import PNCPClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Licitacoes"])

@router.get("/notebooklm/status", summary="Verifica o status da integração com NotebookLM")
async def check_notebooklm_status(db: Session = Depends(get_db)):
    """Verifica se o NotebookLM está conectado e os tokens são válidos."""
    from app.services.notebooklm_service import NotebookLMService
    import os
    try:
        service = NotebookLMService(db)
        # Em vez de chamar get_client() que abre Playwright interativo no backend se falhar,
        # fazemos uma verificação seca baseada na existência do token.
        from notebooklm.paths import get_storage_path
        storage_path = get_storage_path("default")
        if not os.path.exists(storage_path):
            return {"status": "unauthenticated", "message": "Nenhum storage de sessão encontrado. Requer login."}
            
        # Se existe, tenta usar
        client = await service.get_client()
        if client.is_connected:
            return {"status": "ready", "message": "NotebookLM está autenticado e pronto."}
        else:
            return {"status": "error", "message": "Cliente instanciado mas não conectado."}
    except Exception as e:
        logger.error(f"Erro ao verificar NotebookLM: {e}")
        return {"status": "error", "message": f"Erro de autenticação ou configuração: {str(e)}"}


class RequisicaoPesquisa(BaseModel):
    descricao_necessidade: str
    data_inicial: str
    data_final: Optional[str] = None
    modo: str # "pesquisa_mercado" ou "benchmarking"
    status: str = "todos"  # PNCP status filter: todos|encerradas|propostas_encerradas|recebendo_proposta

class PreSearchCountsRequest(BaseModel):
    objeto: str
    sinonimos: List[str]
    data_inicial: str
    data_final: Optional[str] = None
    status: str = "todos"  # PNCP status filter

@router.post("/pesquisa-inteligente")
def executar_pesquisa_inteligente(requisicao: RequisicaoPesquisa, db: Session = Depends(get_db)):
    """
    Endpoint principal que realiza o fluxo completo:
    1. Geração de critérios via IA.
    2. Busca de licitações vivas no PNCP.
    3. Triagem profunda via IA (Match/Completo/Parcial/Discard).
    """
    try:
        # 1. Inicializa o serviço de IA com o LLM agnóstico
        llm = obter_llm()
        triage_service = TriageService(llm)
        
        # 2. Gera os critérios estruturados
        criterios: CriteriosBusca = triage_service.gerar_criterios_de_busca(requisicao.descricao_necessidade)
        
        # 3. Ingestão de dados PNCP
        ingestion_service = IngestionService(db)
        
        # Faz a busca principal usando o objeto padrão
        candidatos = ingestion_service.buscar_lista_contratacoes(
            termo_busca=criterios.objeto,
            data_inicial=requisicao.data_inicial,
            data_final=requisicao.data_final
        )
        
        # Se não achou nada com o objeto principal, tenta buscar usando os sinônimos
        if not candidatos and criterios.sinonimos_tecnicos:
            for sinonimo in criterios.sinonimos_tecnicos:
                candidatos = ingestion_service.buscar_lista_contratacoes(
                    termo_busca=sinonimo,
                    data_inicial=requisicao.data_inicial,
                    data_final=requisicao.data_final
                )
                if candidatos:
                    break

        if not candidatos:
            return {
                "criterios": criterios.model_dump(),
                "resultados": [],
                "mensagem": "Nenhuma contratação encontrada no PNCP para estes critérios."
            }

        # 4. Triagem Inteligente via IA
        resultados_triados = triage_service.avaliar_candidatos(criterios, candidatos)
        
        # 5. Filtragem por Caso de Uso
        # No caso de "pesquisa_mercado", descartamos o que não é MATCH/COMPLETO
        if requisicao.modo == "pesquisa_mercado":
            resultados_filtrados = [
                r for r in resultados_triados 
                if r["triagem_ia"]["resultado"] in ["MATCH", "COMPLETO"]
            ]
        else:
            # No benchmarking/ETP, mantemos também os PARCIAIS
            resultados_filtrados = [
                r for r in resultados_triados 
                if r["triagem_ia"]["resultado"] in ["MATCH", "COMPLETO", "PARCIAL"]
            ]

        return {
            "criterios": criterios.model_dump(),
            "resultados": resultados_filtrados
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro interno no processamento: {str(e)}")


@router.post("/backup")
def disparar_backup(background_tasks: BackgroundTasks):
    """
    Endpoint para disparar manualmente o backup físico para o Google Drive
    como uma tarefa em background (não trava a requisição HTTP).
    """
    backup_service = BackupService()
    background_tasks.add_task(backup_service.executar_backup_completo)
    return {"message": "Rotina de backup iniciada em segundo plano."}

# ==========================================
# LLM Providers Config Endpoints
# ==========================================

@router.get("/config/llm", response_model=List[LLMProviderSchema])
def listar_provedores_llm(db: Session = Depends(get_db)):
    """
    Retorna a lista de provedores de LLM cadastrados, ordenados por prioridade.
    """
    return db.query(LLMProvider).order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()


@router.post("/llm/test")
async def testar_router_llm():
    """Executa uma chamada mínima pelo RouterLLM configurado no runtime atual."""
    try:
        llm = obter_llm(thread_id=f"router-test-{uuid.uuid4().hex[:8]}")
        response = await asyncio.to_thread(llm.invoke, "Responda somente OK.")
        content = response.content
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)

        return {
            "ok": True,
            "response": content,
            "model_used": response.additional_kwargs.get("model_used"),
        }
    except Exception as exc:
        logger.exception("Falha no teste manual do RouterLLM")
        raise HTTPException(
            status_code=502,
            detail=f"Falha no teste do RouterLLM: {exc}",
        ) from exc

@router.post("/config/llm", response_model=LLMProviderSchema)
def criar_provedor_llm(provider: LLMProviderSchema, db: Session = Depends(get_db)):
    """
    Cadastra um novo provedor de LLM.
    """
    priority = provider.priority
    if priority == 0:
        max_priority = db.query(LLMProvider).order_by(LLMProvider.priority.desc()).first()
        priority = (max_priority.priority + 1) if max_priority else 1

    db_provider = LLMProvider(
        name=provider.name,
        model=provider.model,
        api_key=provider.api_key,
        api_base=provider.api_base,
        input_token_limit=provider.input_token_limit,
        output_token_limit=provider.output_token_limit,
        monthly_cost_limit=provider.monthly_cost_limit,
        timeout=provider.timeout or 30,
        retries=provider.retries or 1,
        max_retries=provider.max_retries if provider.max_retries is not None else 3,
        base_backoff_seconds=provider.base_backoff_seconds if provider.base_backoff_seconds is not None else 1.0,
        enabled=provider.enabled,
        priority=priority,
        tier=provider.tier or "any"
    )
    db.add(db_provider)
    db.commit()
    db.refresh(db_provider)
    return db_provider

@router.put("/config/llm/order")
def reordenar_provedores_llm(order: LLMProviderOrderSchema, db: Session = Depends(get_db)):
    """
    Atualiza a prioridade/ordem dos provedores de LLM com base na lista de IDs enviada.
    """
    for idx, provider_id in enumerate(order.ids):
        db.query(LLMProvider).filter(LLMProvider.id == provider_id).update(
            {"priority": idx + 1}
        )
    db.commit()
    return {"message": "Ordenação atualizada com sucesso"}

@router.put("/config/llm/{provider_id}", response_model=LLMProviderSchema)
def atualizar_provedor_llm(provider_id: int, provider: LLMProviderSchema, db: Session = Depends(get_db)):
    """
    Atualiza as configurações de um provedor de LLM existente.
    """
    db_provider = db.query(LLMProvider).filter(LLMProvider.id == provider_id).first()
    if not db_provider:
        raise HTTPException(status_code=404, detail="Provedor de LLM não encontrado")

    db_provider.name = provider.name
    db_provider.model = provider.model
    db_provider.api_key = provider.api_key
    db_provider.api_base = provider.api_base
    db_provider.input_token_limit = provider.input_token_limit
    db_provider.output_token_limit = provider.output_token_limit
    db_provider.monthly_cost_limit = provider.monthly_cost_limit
    db_provider.timeout = provider.timeout if provider.timeout is not None else 30
    db_provider.retries = provider.retries if provider.retries is not None else 1
    if provider.max_retries is not None:
        db_provider.max_retries = provider.max_retries
    if provider.base_backoff_seconds is not None:
        db_provider.base_backoff_seconds = provider.base_backoff_seconds
    if provider.tier is not None:
        db_provider.tier = provider.tier
    db_provider.enabled = provider.enabled
    db_provider.priority = provider.priority

    db.commit()
    db.refresh(db_provider)
    return db_provider


@router.patch("/config/llm/{provider_id}/toggle", response_model=LLMProviderSchema)
def toggle_provedor_llm(provider_id: int, payload: LLMToggleSchema, db: Session = Depends(get_db)):
    """
    Alterna rapidamente o status enabled (ativo/inativo) de um provedor LLM.
    """
    db_provider = db.query(LLMProvider).filter(LLMProvider.id == provider_id).first()
    if not db_provider:
        raise HTTPException(status_code=404, detail="Provedor de LLM não encontrado")

    db_provider.enabled = payload.enabled
    db.commit()
    db.refresh(db_provider)
    return db_provider

@router.delete("/config/llm/{provider_id}")
def excluir_provedor_llm(provider_id: int, db: Session = Depends(get_db)):
    """
    Exclui um provedor de LLM do banco de dados.
    """
    db_provider = db.query(LLMProvider).filter(LLMProvider.id == provider_id).first()
    if not db_provider:
        raise HTTPException(status_code=404, detail="Provedor de LLM não encontrado")

    db.delete(db_provider)
    db.commit()
    return {"message": f"Provedor {provider_id} excluído com sucesso"}

@router.get("/llm/status")
def obter_status_llm(db: Session = Depends(get_db)):
    """
    Retorna o status de saúde em tempo real, circuito e telemetria de uso dos provedores de LLM.
    """
    providers = db.query(LLMProvider).order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
    now = datetime.utcnow()
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    seven_days_ago = now - timedelta(days=7)
    thirty_days_ago = now - timedelta(days=30)

    result_providers = []

    for p in providers:
        # 1. Circuit breaker state
        cb_allowed, cb_state, cb_cooldown = circuit_breaker.should_allow_request(p.model)
        
        # 2. Rate limit check
        is_limited, rl_reason, rl_remaining = check_model_rate_limit(p.model)

        # 3. Aggregated token usage & cost helper
        def get_usage(since_date):
            logs = db.query(
                func.coalesce(func.sum(LLMCallLog.prompt_tokens), 0),
                func.coalesce(func.sum(LLMCallLog.completion_tokens), 0),
                func.coalesce(func.sum(LLMCallLog.estimated_cost), 0.0),
                func.count(LLMCallLog.id)
            ).filter(
                LLMCallLog.model == p.model,
                LLMCallLog.status == "success",
                LLMCallLog.timestamp >= since_date
            ).first()

            p_tok = int(logs[0]) if logs else 0
            c_tok = int(logs[1]) if logs else 0
            cost = float(logs[2]) if logs else 0.0
            count = int(logs[3]) if logs else 0
            return {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": p_tok + c_tok,
                "estimated_cost": round(cost, 6),
                "call_count": count
            }

        usage_data = {
            "today": get_usage(start_of_day),
            "week": get_usage(seven_days_ago),
            "month": get_usage(thirty_days_ago)
        }

        # 4. Last call details
        last_log = db.query(LLMCallLog).filter(
            LLMCallLog.model == p.model
        ).order_by(LLMCallLog.timestamp.desc()).first()

        last_call_data = None
        if last_log:
            last_call_data = {
                "status": last_log.status,
                "latency": round(last_log.latency, 2) if last_log.latency is not None else None,
                "timestamp": last_log.timestamp.isoformat() if last_log.timestamp else None,
                "error": last_log.error
            }

        # 5. External dashboard URL resolution
        model_lower = p.model.lower()
        dashboard_url = None
        if "gemini" in model_lower or "google" in model_lower:
            dashboard_url = "https://aistudio.google.com/apikey"
        elif "openai" in model_lower:
            dashboard_url = "https://platform.openai.com/usage"
        elif "anthropic" in model_lower:
            dashboard_url = "https://console.anthropic.com/settings/billing"
        elif "openrouter" in model_lower:
            dashboard_url = "https://openrouter.ai/credits"
        elif "groq" in model_lower:
            dashboard_url = "https://console.groq.com/keys"

        result_providers.append({
            "id": p.id,
            "name": p.name,
            "model": p.model,
            "enabled": p.enabled,
            "priority": p.priority,
            "circuit_state": cb_state,
            "circuit_failure_count": p.circuit_failure_count or 0,
            "circuit_cooldown_remaining": round(cb_cooldown, 1) if cb_cooldown else None,
            "rate_limited": is_limited,
            "rate_limit_reason": rl_reason,
            "rate_limit_remaining_seconds": round(rl_remaining, 1) if rl_remaining else None,
            "usage": usage_data,
            "last_call": last_call_data,
            "dashboard_url": dashboard_url
        })

    return {"providers": result_providers}

# ==========================================
# HITL Workflow Endpoints
# ==========================================

def run_workflow_in_background(thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    try:
        # Resumes graph execution until next pause/end
        for event in workflow_app.stream(None, config):
            pass
    except Exception as e:
        logger.error(f"Erro em background task do workflow {thread_id}: {e}")

@router.post("/workflow/start")
def iniciar_workflow(requisicao: RequisicaoPesquisa, db: Session = Depends(get_db)):
    """
    Inicia um novo fluxo HITL. Executa a geração de critérios de busca (nó 1)
    e retorna os critérios estruturados criados pela IA, pausando o fluxo.
    """
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    
    initial_state = {
        "descricao_necessidade": requisicao.descricao_necessidade,
        "data_inicial": requisicao.data_inicial,
        "data_final": requisicao.data_final,
        "status": requisicao.status or "todos",
        "criterios": None,
        "criterios_aprovados": False,
        "feedback_criterios": "",
        "candidatos": [],
        "resultados_triagem": [],
        "excluidos_ids": [],
        "resultados_aprovados": False,
        "feedback_triagem": "",
        "mensagem_erro": None
    }
    
    try:
        # Executa o grafo para gerar critérios
        for event in workflow_app.stream(initial_state, config):
            pass
            
        state = workflow_app.get_state(config)
        criterios = state.values.get("criterios")
        mensagem_erro = state.values.get("mensagem_erro")

        if not criterios or mensagem_erro:
            raise HTTPException(
                status_code=500,
                detail=mensagem_erro or "Falha ao gerar critérios de busca. Verifique a configuração e disponibilidade das LLMs."
            )
        
        return {
            "thread_id": thread_id,
            "status": "criteria_ready",
            "criterios": criterios
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao iniciar workflow: {str(e)}")

@router.get("/workflow/{thread_id}/stream")
def stream_workflow(thread_id: str):
    """
    SSE stream que permite ao frontend ouvir as mudanças de estado
    do workflow em tempo real.
    """
    config = {"configurable": {"thread_id": thread_id}}
    
    async def event_generator():
        last_status = None
        
        try:
            # Poll state every 1.5 seconds, up to 10 minutes
            for _ in range(400):
                state = workflow_app.get_state(config)
                if not state.values:
                    yield "event: error\ndata: {\"detail\": \"Workflow não encontrado\"}\n\n"
                    return
                    
                # Query workflow progress and LLM call logs to stream in real-time
                from app.db.session import SessionLocal
                from app.db.models import WorkflowProgress, LLMCallLog
                
                db = SessionLocal()
                try:
                    progress_obj = db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).first()
                    if progress_obj:
                        progress_data = {
                            "step": progress_obj.current_step,
                            "status": progress_obj.status,
                            "processed": progress_obj.processed_items,
                            "total": progress_obj.total_items
                        }
                        yield f"event: progress\ndata: {json.dumps(progress_data)}\n\n"

                        # If paused, emit a paused event and stop streaming
                        if progress_obj.status == "paused":
                            paused_data = {
                                "processed": progress_obj.processed_items,
                                "total": progress_obj.total_items
                            }
                            yield f"event: paused\ndata: {json.dumps(paused_data)}\n\n"
                            return
                        
                    logs_obj = db.query(LLMCallLog).filter(LLMCallLog.thread_id == thread_id).order_by(LLMCallLog.id.asc()).all()
                    if logs_obj:
                        logs_data = [
                            {
                                "model": log.model,
                                "attempt": log.attempt,
                                "status": log.status,
                                "error": log.error,
                                "prompt_tokens": log.prompt_tokens,
                                "completion_tokens": log.completion_tokens,
                                "latency": log.latency,
                                "timestamp": log.timestamp.isoformat() if log.timestamp else None
                            }
                            for log in logs_obj
                        ]
                        yield f"event: llm_logs\ndata: {json.dumps(logs_data)}\n\n"

                    # Compute and stream active cooldowns for all enabled providers
                    from app.db.models import LLMProvider
                    from app.llm.router import check_model_rate_limit
                    enabled_providers = db.query(LLMProvider).filter(LLMProvider.enabled == True).all()
                    cooldowns_data = []
                    for provider in enabled_providers:
                        is_limited, reason, remaining = check_model_rate_limit(provider.model)
                        if is_limited:
                            cooldowns_data.append({
                                "model": provider.model,
                                "name": provider.name,
                                "reason": reason,
                                "remaining_seconds": remaining
                            })
                    yield f"event: llm_cooldowns\ndata: {json.dumps(cooldowns_data)}\n\n"
                except Exception as db_err:
                    logger.error(f"Error querying progress/logs in SSE stream: {db_err}")
                finally:
                    db.close()
                    
                next_nodes = state.next
                
                # If there are no next nodes, the workflow has finished
                if not next_nodes:
                    yield "event: finished\ndata: {\"status\": \"completed\"}\n\n"
                    return
                    
                current_node = next_nodes[0]
                
                if current_node == "node_gerar_criterios":
                    criterios = state.values.get("criterios")
                    # If criteria is present and user has not approved it yet, it is ready for review
                    if criterios and not state.values.get("criterios_aprovados"):
                        yield f"event: criteria_ready\ndata: {json.dumps(criterios.model_dump() if hasattr(criterios, 'model_dump') else criterios)}\n\n"
                        return
                    else:
                        if last_status != "generating":
                            yield "event: status\ndata: {\"message\": \"Gerando critérios técnicos...\"}\n\n"
                            last_status = "generating"
                            
                elif current_node == "node_buscar_e_triar":
                    # If criteria was approved, we are waiting for PNCP search and AI triage results
                    if state.values.get("criterios_aprovados") and not state.values.get("resultados_aprovados"):
                        resultados = state.values.get("resultados_triagem")
                        # If we have results, they are ready for review
                        if resultados:
                            yield f"event: triage_ready\ndata: {json.dumps(resultados)}\n\n"
                            return
                        else:
                            if last_status != "triaging":
                                yield "event: status\ndata: {\"message\": \"Buscando editais no PNCP e realizando triagem IA...\"}\n\n"
                                last_status = "triaging"
                                
                await asyncio.sleep(1.5)
                
            yield "event: error\ndata: {\"detail\": \"Timeout aguardando processamento do workflow\"}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {{\"detail\": \"{str(e)}\"}}\n\n"

            
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.post("/workflow/{thread_id}/approve")
def aprovar_etapa(thread_id: str, payload: Dict[str, Any], background_tasks: BackgroundTasks):
    """
    Aprova a etapa atual. 
    Se a etapa atual for 'criterios', recebe os critérios editados e inicia a busca + triagem (Fase 2) em background.
    Se a etapa atual for 'triagem', finaliza o fluxo em background.
    """
    config = {"configurable": {"thread_id": thread_id}}
    state = workflow_app.get_state(config)
    
    if not state.values:
        raise HTTPException(status_code=404, detail="Workflow não encontrado")
        
    next_nodes = state.next
    if not next_nodes:
        return {"thread_id": thread_id, "status": "completed", "message": "Workflow já concluído"}
        
    current_node = next_nodes[0]
    
    if current_node == "node_gerar_criterios":
        criterios_data = payload.get("criterios")
        if not criterios_data:
            raise HTTPException(status_code=400, detail="Critérios não informados no payload")
            
        criterios = CriteriosBusca(**criterios_data)

        # Build state update – include date and status overrides if provided
        state_update: Dict[str, Any] = {
            "criterios_aprovados": True,
            "criterios": criterios
        }
        if "data_inicial" in payload:
            state_update["data_inicial"] = payload["data_inicial"]
        if "data_final" in payload:
            state_update["data_final"] = payload["data_final"]
        if "status" in payload:
            state_update["status"] = payload["status"]
        
        # Injeta aprovação e novos critérios
        workflow_app.update_state(
            config,
            state_update,
            as_node="node_gerar_criterios"
        )
        
        # Executa a busca + triagem em segundo plano
        background_tasks.add_task(run_workflow_in_background, thread_id)
        
        return {
            "thread_id": thread_id,
            "status": "processing_triage",
            "message": "Busca e triagem de contratações PNCP iniciadas em segundo plano."
        }
        
    elif current_node == "node_buscar_e_triar":
        excluidos = payload.get("excluidos_ids", [])
        
        # Injeta aprovação e os IDs dos contratos excluídos
        workflow_app.update_state(
            config,
            {"resultados_aprovados": True, "excluidos_ids": excluidos},
            as_node="node_buscar_e_triar"
        )
        
        # Finaliza o fluxo em segundo plano
        background_tasks.add_task(run_workflow_in_background, thread_id)
        
        return {
            "thread_id": thread_id,
            "status": "finalizing",
            "message": "Finalizando workflow e consolidando resultados."
        }

@router.post("/workflow/{thread_id}/feedback")
def enviar_feedback(thread_id: str, payload: Dict[str, Any], background_tasks: BackgroundTasks):
    """
    Rejeita a etapa atual e envia feedback textual.
    Se a etapa for 'criterios', gera novos critérios usando o feedback.
    Se a etapa for 'triagem', executa nova triagem usando o feedback.
    """
    config = {"configurable": {"thread_id": thread_id}}
    state = workflow_app.get_state(config)
    
    if not state.values:
        raise HTTPException(status_code=404, detail="Workflow não encontrado")
        
    next_nodes = state.next
    if not next_nodes:
        raise HTTPException(status_code=400, detail="Workflow já concluído")
        
    current_node = next_nodes[0]
    feedback = payload.get("feedback", "")
    
    if current_node == "node_gerar_criterios":
        # Injeta feedback e marca aprovado = False
        workflow_app.update_state(
            config,
            {"criterios_aprovados": False, "feedback_criterios": feedback},
            as_node="node_gerar_criterios"
        )
        
        # Executa regeneração em segundo plano
        background_tasks.add_task(run_workflow_in_background, thread_id)
        
        return {
            "thread_id": thread_id,
            "status": "regenerating_criteria",
            "message": "Regeneração de critérios iniciada em segundo plano com o feedback."
        }
        
    elif current_node == "node_buscar_e_triar":
        # Injeta feedback e marca aprovado = False
        workflow_app.update_state(
            config,
            {"resultados_aprovados": False, "feedback_triagem": feedback},
            as_node="node_buscar_e_triar"
        )
        
        # Executa re-triagem em segundo plano
        background_tasks.add_task(run_workflow_in_background, thread_id)
        
        return {
            "thread_id": thread_id,
            "status": "retrying_triage",
            "message": "Re-triagem de contratações iniciada com o feedback em segundo plano."
        }

# ==========================================
# Stop / Resume Endpoints
# ==========================================

@router.post("/workflow/{thread_id}/stop")
def parar_workflow(thread_id: str, db: Session = Depends(get_db)):
    """
    Sinaliza que o workflow deve ser pausado. A triagem em andamento terminará
    o candidato atual e então sairá do loop de forma limpa.
    """
    from app.db.models import WorkflowProgress
    progress = db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).first()
    if not progress:
        raise HTTPException(status_code=404, detail="Workflow não encontrado ou ainda não iniciou a triagem.")
    
    if progress.status not in ("running",):
        raise HTTPException(status_code=400, detail=f"Workflow não está em execução (status atual: {progress.status}).")

    progress.status = "paused"
    db.commit()
    return {"thread_id": thread_id, "status": "paused", "message": "Sinal de pausa enviado. A triagem será pausada após o candidato atual."}


@router.post("/workflow/{thread_id}/resume")
def retomar_workflow(thread_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """
    Retoma um workflow pausado de onde parou.
    """
    from app.db.models import WorkflowProgress
    config = {"configurable": {"thread_id": thread_id}}
    state = workflow_app.get_state(config)

    if not state.values:
        raise HTTPException(status_code=404, detail="Workflow não encontrado.")

    progress = db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).first()
    if not progress:
        raise HTTPException(status_code=404, detail="Registro de progresso não encontrado.")

    if progress.status != "paused":
        raise HTTPException(status_code=400, detail=f"Workflow não está pausado (status atual: {progress.status}).")

    progress.status = "running"
    db.commit()

    background_tasks.add_task(run_workflow_in_background, thread_id)
    return {
        "thread_id": thread_id,
        "status": "processing_triage",
        "message": "Triagem retomada em segundo plano.",
        "processed": progress.processed_items,
        "total": progress.total_items
    }

# ==========================================
# Pre-Search Counts Endpoint
# ==========================================

@router.post("/workflow/pre-search-counts")
def pre_search_counts(request: PreSearchCountsRequest):
    """
    Executa contagens paralelas no PNCP para o objeto principal e seus sinônimos.
    Não faz chamadas LLM — apenas bate na API pública do PNCP com tamanho_pagina=1
    e retorna o totalRegistros de cada termo.
    """
    client = PNCPClient(timeout=15)
    termos = [request.objeto] + list(request.sinonimos)

    def fetch_count(termo: str) -> int:
        return client.buscar_contagem_por_texto(
            query=termo,
            data_inicial=request.data_inicial,
            data_final=request.data_final,
            status=request.status
        )

    counts: Dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=min(len(termos), 8)) as executor:
        futures = {executor.submit(fetch_count, termo): termo for termo in termos}
        for future, termo in futures.items():
            try:
                counts[termo] = future.result(timeout=20)
            except Exception as e:
                logger.error(f"Erro ao buscar contagem para '{termo}': {e}")
                counts[termo] = 0

    return {
        "objeto": request.objeto,
        "counts": counts
    }

@router.get("/workflow/history")
def listar_historico_workflows():
    """
    Lista todos os workflows registrados no PostgreSQL LangGraph checkpointer.
    """
    from app.workflows.hitl import memory

    thread_ids: list[str] = []
    try:
        for checkpoint in memory.list(None):
            tid = checkpoint.config.get("configurable", {}).get("thread_id")
            if tid and tid not in thread_ids:
                thread_ids.append(tid)
    except Exception as e:
        logger.error(f"Erro ao listar threads do PostgreSQL: {e}")

    history = []
    for tid in thread_ids:
        try:
            config = {"configurable": {"thread_id": tid}}
            state = workflow_app.get_state(config)
            if state.values:
                history.append({
                    "thread_id": tid,
                    "descricao_necessidade": state.values.get("descricao_necessidade"),
                    "data_inicial": state.values.get("data_inicial"),
                    "data_final": state.values.get("data_final"),
                    "status": "completed" if not state.next else state.next[0],
                    "criterios_aprovados": state.values.get("criterios_aprovados"),
                    "resultados_aprovados": state.values.get("resultados_aprovados"),
                    "num_candidatos": len(state.values.get("candidatos", []))
                })
        except Exception as e:
            logger.error(f"Erro ao buscar estado da thread {tid}: {e}")

    return history

@router.get("/workflow/{thread_id}/result")
def obter_resultado_workflow(thread_id: str):
    """
    Retorna o estado detalhado atualizado do workflow da thread_id fornecida.
    """
    config = {"configurable": {"thread_id": thread_id}}
    state = workflow_app.get_state(config)
    if not state.values:
        raise HTTPException(status_code=404, detail="Workflow não encontrado")
        
    return {
        "thread_id": thread_id,
        "values": state.values,
        "next": state.next
    }
