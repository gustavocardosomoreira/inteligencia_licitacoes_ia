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
from typing import AsyncGenerator, Optional, List

from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.maestro_agent import MaestroAgentService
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

    agent = MaestroAgentService()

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

            # --- CHECKPOINT 1 ---
            yield {
                "event": "checkpoint",
                "data": json.dumps({
                    "checkpoint_id": "cp1",
                    "mensagem": (
                        f"Varredura concluída: {resumo.get('ALTO', 0)} contratações com documentação rica. "
                        "Deseja prosseguir com a análise profunda dos mais ricos? "
                        "(Expandir = começa pelos ALTO; Redirecionar = especifique filtros; Parar = encerrar)"
                    ),
                    "opcoes": ["expandir", "redirecionar", "parar"]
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
                query = query.filter(WorkspaceCandidate.potencial_aprofundamento == apenas_potencial)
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

            # Análise real em thread separada para não bloquear o event loop
            resultado = await asyncio.to_thread(
                _analisar_candidato_individual, agent, db, workspace_id, cand, objeto_ref, criterios_dict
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


def _analisar_candidato_individual(
    agent: MaestroAgentService,
    db: Session,
    workspace_id: str,
    cand: WorkspaceCandidate,
    objeto_ref: str,
    criterios_dict: dict
) -> dict:
    """Wrapper síncrono para analisar um único candidato com a orquestração de subagentes."""
    from datetime import datetime
    from langchain_core.prompts import PromptTemplate
    from langchain_core.output_parsers import PydanticOutputParser
    from app.domain.models import ResultadoPesquisaMercado
    from app.services.maestro_agent import _load_skill_prompt
    from app.services.files import FiltragemArquivosService
    from app.services.pdf_extraction import extrair_texto_pdf

    try:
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
        for arq in arquivos:
            doc_id = arq.get("id") or arq.get("id_documento")
            if doc_id and doc_id in ids_aprovados:
                nome_raw = arq.get("titulo") or f"doc_{doc_id}.pdf"
                fpath = agent.ingestion_service.download_e_armazenar_arquivo(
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
        crit_comp = criterios_dict.get("criterio_completo", "") if criterios_dict else ""
        relatorios_worker = agent.executar_subagentes_worker(texto_final, objeto_ref, crit_comp)

        # Pass 2: Maestro consolida resultados
        analise = chain.invoke({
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

        cand.analise_profunda_json = json.dumps(analise.model_dump(), ensure_ascii=False)
        cand.analise_profunda_status = "analyzed"
        cand.analise_profunda_updated_at = datetime.utcnow()
        db.commit()

        return {"status": "concluido", "analise": analise.model_dump()}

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
