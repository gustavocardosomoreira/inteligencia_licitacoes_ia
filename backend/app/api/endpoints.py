from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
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
from app.db.session import get_db
from app.db.models import (
    LLMProvider,
    LLMCallLog,
)
from app.domain.models import LLMProviderSchema, LLMProviderOrderSchema, LLMToggleSchema
from app.llm.factory import obter_llm
from app.llm.circuit_breaker import circuit_breaker
from app.llm.router import check_model_rate_limit
from app.services.backup import BackupService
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
    """Compatibility tombstone for the retired pre-triage workflow."""
    raise HTTPException(status_code=410, detail="Pesquisa inteligente legada aposentada")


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
# Retired HITL Workflow Endpoints
# ==========================================

@router.post("/workflow/start")
def iniciar_workflow(requisicao: RequisicaoPesquisa, db: Session = Depends(get_db)):
    """Compatibility tombstone for the retired LangGraph research workflow."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.get("/workflow/{thread_id}/stream")
def stream_workflow(thread_id: str):
    """Compatibility tombstone for the retired workflow event stream."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.post("/workflow/{thread_id}/approve")
def aprovar_etapa(thread_id: str, payload: Dict[str, Any], background_tasks: BackgroundTasks):
    """Compatibility tombstone for retired workflow approvals."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.post("/workflow/{thread_id}/feedback")
def enviar_feedback(thread_id: str, payload: Dict[str, Any], background_tasks: BackgroundTasks):
    """Compatibility tombstone for retired workflow feedback."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.post("/workflow/{thread_id}/stop")
def parar_workflow(thread_id: str, db: Session = Depends(get_db)):
    """Compatibility tombstone for retired workflow stop requests."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.post("/workflow/{thread_id}/resume")
def retomar_workflow(thread_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Compatibility tombstone for retired workflow resume requests."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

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
    """Compatibility tombstone for retired workflow history."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")

@router.get("/workflow/{thread_id}/result")
def obter_resultado_workflow(thread_id: str):
    """Compatibility tombstone for retired workflow results."""
    raise HTTPException(status_code=410, detail="Workflow de pesquisa legado aposentado")
