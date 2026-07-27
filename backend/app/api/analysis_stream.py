"""
SSE (Server-Sent Events) endpoint para análise profunda progressiva de workspaces.

Fluxo:
  1. POST /iniciar     → dispara a análise em background, retorna stream_url
  2. GET  /stream      → EventSourceResponse que emite eventos por candidato analisado
  3. POST /checkpoint  → usuário responde a um checkpoint (expandir/redirecionar/parar)
"""
import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import AsyncGenerator, Optional, List

from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.maestro_agent import MaestroAgentService
from app.services.notebooklm_service import NotebookLMService
from app.db.workspace_models import WorkspaceCandidate, Workspace

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Análise Profunda SSE"])

# Per-workspace asyncio queues used for HITL checkpoint coordination.
# Key: workspace_id  Value: asyncio.Queue with user decision strings
_checkpoint_queues: dict[str, asyncio.Queue] = {}

# Per-workspace flags to cancel ongoing analysis
_cancel_flags: dict[str, asyncio.Event] = {}


def _get_or_create_queue(workspace_id: str) -> asyncio.Queue:
    if workspace_id not in _checkpoint_queues:
        _checkpoint_queues[workspace_id] = asyncio.Queue(maxsize=1)
    return _checkpoint_queues[workspace_id]


def _get_or_create_cancel(workspace_id: str) -> asyncio.Event:
    if workspace_id not in _cancel_flags:
        _cancel_flags[workspace_id] = asyncio.Event()
    return _cancel_flags[workspace_id]


async def _analysis_event_generator(
    workspace_id: str,
    db: Session,
    candidate_ids: Optional[List[int]] = None,
) -> AsyncGenerator[dict, None]:
    """
    Generator async que produz eventos SSE durante a análise profunda.

    Eventos emitidos:
      - iniciando       : antes da Fase 1
      - varredura       : resultado da Fase 1 (panorama de potenciais)
      - checkpoint      : aguarda decisão do usuário
      - analisando      : antes de cada PDF
      - candidato       : resultado de um candidato analisado
      - concluido       : análise finalizada
      - erro            : exceção não recuperável
    """
    cancel_event = _get_or_create_cancel(workspace_id)
    cancel_event.clear()
    checkpoint_queue = _get_or_create_queue(workspace_id)

    # Drain any stale decisions from a previous run
    while not checkpoint_queue.empty():
        try:
            checkpoint_queue.get_nowait()
        except asyncio.QueueEmpty:
            break
    agent = MaestroAgentService(notebooklm_service=NotebookLMService(db))
    try:
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        criterios_dict = json.loads(ws.criterios_json) if ws and isinstance(ws.criterios_json, str) else {}
        objeto_ref = criterios_dict.get("objeto", ws.descricao_necessidade if ws else "")

        # Se for análise individual (candidate_ids fornecido), pula a Varredura (Fase 1) e Checkpoint 1
        if not candidate_ids:
            # --- Fase 1: Varredura Rápida ---
            yield {"event": "iniciando", "data": json.dumps({"mensagem": "Iniciando Varredura Rápida de documentos..."})}
            await asyncio.sleep(0)

            scan_result = await asyncio.to_thread(agent.executar_varredura_rapida, db, workspace_id)
            resumo = scan_result.get("resumo_potenciais", {})
            total = scan_result.get("total_avaliados", 0)

            yield {
                "event": "varredura",
                "data": json.dumps({
                    "total_avaliados": total,
                    "resumo_potenciais": resumo,
                    "mensagem": (
                        f"Dos {total} aprovados: "
                        f"{resumo.get('ALTO', 0)} com documentação rica (ALTO), "
                        f"{resumo.get('MÉDIO', 0)} com documentação média (MÉDIO), "
                        f"{resumo.get('BAIXO', 0)} com documentação fraca (BAIXO)."
                    )
                })
            }

            # --- CHECKPOINT 1 CONDICIONAL (Art. 23 Quorum Check) ---
            # Se já temos 3+ candidatos com potencial ALTO (MATCH 100%), aprova automaticamente sem bloquear o usuário
            auto_aprovar = resumo.get('ALTO', 0) >= 3
            if auto_aprovar:
                logger.info("Quórum de 3+ contratações MATCH 100% alcançado. Auto-aprovando prosseguimento sem bloqueio HITL.")
                decisao_payload = {"acao": "expandir", "apenas_potencial": "ALTO", "limite": 10}
            else:
                yield {
                    "event": "checkpoint",
                    "data": json.dumps({
                        "checkpoint_id": "cp1",
                        "mensagem": (
                            f"Varredura concluída: {resumo.get('ALTO', 0)} contratações com documentação rica (MATCH 100%). "
                            "Há itens parciais para completar a pesquisa de mercado (Art. 23). Como prefere prosseguir?"
                        ),
                        "opcoes": ["expandir", "apenas_100", "redirecionar", "parar"]
                    })
                }

                # Aguarda a resposta do usuário (até 10 minutos)
                try:
                    decisao_payload = await asyncio.wait_for(checkpoint_queue.get(), timeout=600)
                except asyncio.TimeoutError:
                    yield {"event": "erro", "data": json.dumps({"mensagem": "Timeout aguardando resposta do checkpoint."})}
                    return

            acao = decisao_payload.get("acao", "expandir")

            filtro_uf = decisao_payload.get("filtro_uf")
            apenas_potencial = decisao_payload.get("apenas_potencial", "ALTO")
            limite = decisao_payload.get("limite", 10)
            mensagem_livre = decisao_payload.get("mensagem_livre")

            # Se o usuário enviou instruções personalizadas, salva no workspace
            if mensagem_livre and ws:
                from datetime import datetime
                ws.maestro_instructions = (
                    (ws.maestro_instructions or "") +
                    f"\n\n[Instrução do Usuário - {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}]: {mensagem_livre}"
                ).strip()
                ws.maestro_instructions_updated_at = datetime.utcnow()
                db.commit()

            if acao == "parar" or cancel_event.is_set():
                yield {"event": "concluido", "data": json.dumps({"mensagem": "Análise encerrada pelo usuário após varredura.", "analisados": 0})}
                return
        else:
            yield {"event": "iniciando", "data": json.dumps({"mensagem": f"Iniciando Análise Profunda Direta para {len(candidate_ids)} candidato(s)..."})}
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
            query = query.filter(WorkspaceCandidate.id.in_(candidate_ids))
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
            if cancel_event.is_set():
                break

            yield {
                "event": "analisando",
                "data": json.dumps({
                    "candidato_id": cand.id,
                    "orgao_nome": cand.orgao_nome,
                    "progresso": {"atual": idx + 1, "total": total_fase2}
                })
            }
            await asyncio.sleep(0)

            # Análise real roteando para a tool selecionada (NotebookLM ou Local)
            resultado = await _analisar_candidato_individual(
                agent, db, workspace_id, cand, objeto_ref, criterios_dict
            )
            analisados += 1

            yield {
                "event": "candidato",
                "data": json.dumps({
                    "candidato_id": cand.id,
                    "orgao_nome": cand.orgao_nome,
                    "uf": cand.uf,
                    "status": resultado.get("status", "concluido"),
                    "analise": resultado.get("analise"),
                    "erro": resultado.get("erro"),
                    "progresso": {"atual": analisados, "total": total_fase2}
                })
            }

            # Checkpoint intermediário a cada 10 analisados
            if analisados > 0 and analisados % 10 == 0 and analisados < total_fase2:
                yield {
                    "event": "checkpoint",
                    "data": json.dumps({
                        "checkpoint_id": f"cp_{analisados}",
                        "mensagem": (
                            f"{analisados}/{total_fase2} analisados. "
                            "Deseja continuar, redirecionar ou encerrar?"
                        ),
                        "opcoes": ["expandir", "redirecionar", "parar"]
                    })
                }
                try:
                    decisao_int = await asyncio.wait_for(checkpoint_queue.get(), timeout=600)
                    if decisao_int.get("acao") == "parar":
                        break
                except asyncio.TimeoutError:
                    break

        yield {
            "event": "concluido",
            "data": json.dumps({
                "mensagem": f"Análise profunda concluída: {analisados} contratações analisadas.",
                "analisados": analisados
            })
        }

    except Exception as e:
        logger.exception(f"Erro no generator SSE para workspace {workspace_id}: {e}")
        yield {"event": "erro", "data": json.dumps({"mensagem": str(e)})}
    finally:
        _checkpoint_queues.pop(workspace_id, None)
        _cancel_flags.pop(workspace_id, None)


async def _analisar_candidato_individual(
    agent: MaestroAgentService,
    db: Session,
    workspace_id: str,
    cand: WorkspaceCandidate,
    objeto_ref: str,
    criterios_dict: dict
) -> dict:
    """Wrapper assíncrono para analisar um único candidato com a orquestração de subagentes / tools modulares."""
    import json
    from datetime import datetime

    try:
        force_local = False
        if agent.notebooklm_tool and not force_local:
            logger.info(f"Roteando SSE do candidato {cand.id} para NotebookLM_DeepAnalysis_Tool")
            res = await agent.notebooklm_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict, agent)
            if res.get("status") == "erro":
                logger.warning(f"NotebookLM falhou. Fazendo fallback para Local_DeepAnalysis_Tool para candidato {cand.id}")
                res = await agent.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict, agent)
        else:
            logger.info(f"Roteando SSE do candidato {cand.id} para Local_DeepAnalysis_Tool")
            res = await agent.local_tool.analyze(db, workspace_id, cand, objeto_ref, criterios_dict, agent)

        if res.get("status") == "concluido":
            cand.analise_profunda_json = json.dumps(res.get("analise"), ensure_ascii=False)
            cand.analise_profunda_status = "analyzed"
            cand.analise_profunda_updated_at = datetime.utcnow()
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


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@router.get(
    "/{workspace_id}/deep_analysis/stream",
    summary="Stream SSE de Análise Profunda — resultados em tempo real por candidato"
)
async def deep_analysis_stream(
    workspace_id: str,
    candidate_ids: Optional[str] = None,  # comma-separated IDs for individual analysis
    db: Session = Depends(get_db)
):
    ids = [int(x) for x in candidate_ids.split(",") if x.strip().isdigit()] if candidate_ids else None

    return EventSourceResponse(
        _analysis_event_generator(workspace_id, db, candidate_ids=ids),
        media_type="text/event-stream"
    )


from pydantic import BaseModel

class CheckpointResponseRequest(BaseModel):
    acao: str  # "expandir" | "redirecionar" | "parar"
    apenas_potencial: Optional[str] = "ALTO"
    filtro_uf: Optional[str] = None
    limite: Optional[int] = 10
    mensagem_livre: Optional[str] = None  # texto do usuário para redirecionamento

class IniciarAnaliseRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None  # None = lote completo
    apenas_potencial: Optional[str] = "ALTO"
    limite: Optional[int] = 10


@router.post(
    "/{workspace_id}/deep_analysis/iniciar",
    summary="Iniciar Análise Profunda (individual ou em lote) — retorna stream_url para SSE"
)
async def iniciar_analise(
    workspace_id: str,
    req: IniciarAnaliseRequest,
):
    """
    Retorna a URL do stream SSE. O frontend conecta-se ao stream_url via EventSource.
    A análise real começa quando o frontend se conectar ao stream.
    """
    ids_param = ",".join(str(i) for i in req.candidate_ids) if req.candidate_ids else None
    stream_url = f"/api/workspace/{workspace_id}/deep_analysis/stream"
    if ids_param:
        stream_url += f"?candidate_ids={ids_param}"

    return {
        "workspace_id": workspace_id,
        "stream_url": stream_url,
        "modo": "individual" if req.candidate_ids else "lote"
    }


@router.post(
    "/{workspace_id}/deep_analysis/checkpoint",
    summary="Responder a um checkpoint do Maestro (Expandir / Redirecionar / Parar)"
)
async def responder_checkpoint(
    workspace_id: str,
    req: CheckpointResponseRequest,
):
    """
    Desbloqueia o gerador SSE que está aguardando a decisão do usuário.
    """
    if req.acao == "parar":
        cancel = _get_or_create_cancel(workspace_id)
        cancel.set()

    queue = _get_or_create_queue(workspace_id)
    try:
        queue.put_nowait(req.model_dump())
    except asyncio.QueueFull:
        # Replace the stale decision
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        queue.put_nowait(req.model_dump())

    return {"status": "ok", "acao_recebida": req.acao}
