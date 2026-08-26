import logging
import os
from typing import TypedDict, List, Dict, Any, Optional, Set
from langgraph.graph import StateGraph, END
from langchain_core.runnables import RunnableConfig

from app.domain.models import CriteriosBusca, ContratacaoPNCP
from app.llm.factory import obter_llm
from app.services.triage import TriageService
from app.services.ingestion import IngestionService
from app.db.session import SessionLocal, DATABASE_URL
from app.db.database_url import postgres_checkpoint_database_url


# Uvicorn's logger is configured at INFO in Railway, unlike the application
# root logger, so this makes the selected checkpointer visible in deploy logs.
logger = logging.getLogger("uvicorn.error")

def update_workflow_progress(
    thread_id: Optional[str],
    step: str,
    status: str,
    processed: int = 0,
    total: int = 0
) -> None:
    if not thread_id:
        return
    try:
        from app.db.session import SessionLocal
        from app.db.models import WorkflowProgress
        db = SessionLocal()
        try:
            progress = db.query(WorkflowProgress).filter(WorkflowProgress.thread_id == thread_id).first()
            if progress:
                progress.current_step = step
                progress.status = status
                progress.processed_items = processed
                progress.total_items = total
            else:
                progress = WorkflowProgress(
                    thread_id=thread_id,
                    current_step=step,
                    status=status,
                    processed_items=processed,
                    total_items=total
                )
                db.add(progress)
            db.commit()
        finally:
            db.close()
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Error updating workflow progress: {e}")


# 1. State Schema
class WorkflowState(TypedDict):
    thread_id: str
    descricao_necessidade: str
    data_inicial: str
    data_final: Optional[str]   # optional end date for PNCP search
    status: str                 # PNCP status filter: todos|encerradas|propostas_encerradas|recebendo_proposta
    criterios: Optional[CriteriosBusca]
    criterios_aprovados: bool
    feedback_criterios: str
    candidatos: List[ContratacaoPNCP]
    resultados_triagem: List[Dict[str, Any]]
    excluidos_ids: List[str]
    resultados_aprovados: bool
    feedback_triagem: str
    mensagem_erro: Optional[str]

# 2. Node Functions
def node_gerar_criterios(state: WorkflowState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Gera critérios de busca técnicos a partir da necessidade descrita pelo usuário.
    """
    thread_id = config.get("configurable", {}).get("thread_id")
    update_workflow_progress(thread_id, "criteria", "running", 0, 1)
    try:
        llm = obter_llm(thread_id=thread_id)
        triage_service = TriageService(llm=llm)
        
        feedback = state.get("feedback_criterios", "")
        desc = state["descricao_necessidade"]
        if feedback:
            desc = f"{desc}\n\n[FEEDBACK ANTERIOR DO USUÁRIO PARA CORREÇÃO DOS CRITÉRIOS]: {feedback}"
            
        criterios: CriteriosBusca = triage_service.gerar_criterios_de_busca(
            descricao_necessidade=desc
        )
        
        update_workflow_progress(thread_id, "criteria", "completed", 1, 1)
        return {
            "criterios": criterios,
            "criterios_aprovados": False,  # Reseta para aprovação humana
            "feedback_criterios": "",      # Reseta feedback após processar
            "mensagem_erro": None
        }
    except Exception as e:
        update_workflow_progress(thread_id, "criteria", "error", 0, 1)
        return {
            "mensagem_erro": f"Erro em node_gerar_criterios: {str(e)}"
        }

def node_buscar_e_triar(state: WorkflowState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Busca as contratações no PNCP e realiza a triagem IA.
    On resume, skips the PNCP fetch if candidates are already in state
    and skips already-evaluated candidates in the triage loop.
    """
    thread_id = config.get("configurable", {}).get("thread_id")
    try:
        criterios = state.get("criterios")
        data_inicial = state.get("data_inicial")
        data_final = state.get("data_final")
        status_filter = state.get("status") or "todos"

        if not criterios:
            raise ValueError("Critérios de busca ausentes na transição.")

        # --- Resume optimisation: skip PNCP re-fetch if we already have candidates ---
        candidatos: List[ContratacaoPNCP] = state.get("candidatos") or []
        if not candidatos:
            db = SessionLocal()
            try:
                ingestion_service = IngestionService(db_session=db)

                # Realiza a busca no PNCP com o objeto gerado
                candidatos = ingestion_service.buscar_lista_contratacoes(
                    termo_busca=criterios.objeto,
                    data_inicial=data_inicial,
                    data_final=data_final,
                    status=status_filter
                )

                # Se não achou nada com o objeto principal, tenta buscar usando os sinônimos
                if not candidatos and criterios.sinonimos_tecnicos:
                    for sinonimo in criterios.sinonimos_tecnicos:
                        candidatos = ingestion_service.buscar_lista_contratacoes(
                            termo_busca=sinonimo,
                            data_inicial=data_inicial,
                            data_final=data_final,
                            status=status_filter
                        )
                        if candidatos:
                            break
            finally:
                db.close()

        update_workflow_progress(thread_id, "triage", "running", 0, len(candidatos))

        # --- Build set of already-evaluated IDs for resume support ---
        existing_results: List[Dict[str, Any]] = state.get("resultados_triagem") or []
        already_evaluated_ids: Set[str] = {
            str(r["contratacao"]["numero_controle_pncp"])
            for r in existing_results
            if "contratacao" in r and "numero_controle_pncp" in r["contratacao"]
        }

        # TriageService avalia os candidatos contra os critérios técnicos
        llm = obter_llm(thread_id=thread_id)
        triage_service = TriageService(llm=llm)
        
        criterios_eval = criterios
        feedback = state.get("feedback_triagem", "")
        if feedback:
            criterios_eval = CriteriosBusca(
                objeto=criterios.objeto,
                sinonimos_tecnicos=criterios.sinonimos_tecnicos,
                tipo_classificacao=criterios.tipo_classificacao,
                criterio_completo=f"{criterios.criterio_completo}\n\n[REFINAMENTO DO USUÁRIO]: {feedback}" if criterios.criterio_completo else f"[REFINAMENTO DO USUÁRIO]: {feedback}",
                criterio_parcial=f"{criterios.criterio_parcial}\n\n[REFINAMENTO DO USUÁRIO]: {feedback}" if criterios.criterio_parcial else f"[REFINAMENTO DO USUÁRIO]: {feedback}",
            )
            # Clear evaluated IDs so a re-triage re-evaluates everything
            already_evaluated_ids = set()

        novos_resultados = triage_service.avaliar_candidatos(
            criterios=criterios_eval,
            candidatos=candidatos,
            thread_id=thread_id,
            already_evaluated_ids=already_evaluated_ids
        )

        # Merge: keep previous partial results + new ones
        resultados_triagem = list(existing_results) + novos_resultados

        # Filtrar candidatos excluídos manualmente
        excluidos = state.get("excluidos_ids", [])
        if excluidos:
            resultados_triagem = [
                r for r in resultados_triagem
                if str(r["contratacao"]["numero_controle_pncp"]) not in excluidos
            ]

        # Check if we stopped early (paused)
        all_ids = {str(c.numero_controle_pncp) for c in candidatos}
        evaluated_ids = {str(r["contratacao"]["numero_controle_pncp"]) for r in resultados_triagem}
        is_complete = all_ids == evaluated_ids

        if is_complete:
            update_workflow_progress(thread_id, "triage", "completed", len(candidatos), len(candidatos))
        else:
            # Paused mid-way — keep status as 'paused' (already set by the stop endpoint)
            import logging
            logging.getLogger(__name__).info(
                f"[hitl] Thread {thread_id} paused after {len(evaluated_ids)}/{len(all_ids)} candidates."
            )

        return {
            "candidatos": candidatos,
            "resultados_triagem": resultados_triagem,
            "resultados_aprovados": False,  # Reseta para aprovação humana
            "feedback_triagem": "",         # Reseta feedback após processar
            "mensagem_erro": None
        }
    except Exception as e:
        update_workflow_progress(thread_id, "triage", "error", 0, 0)
        return {
            "mensagem_erro": f"Erro em node_buscar_e_triar: {str(e)}"
        }


def node_finalizar(state: WorkflowState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Consolida e finaliza o fluxo.
    """
    thread_id = config.get("configurable", {}).get("thread_id")
    update_workflow_progress(thread_id, "completed", "completed", 0, 0)
    return {
        "mensagem_erro": None
    }


# 3. Routing Functions
def route_after_criterios(state: WorkflowState) -> str:
    if state.get("criterios_aprovados"):
        return "node_buscar_e_triar"
    return "node_gerar_criterios"

def route_after_triage(state: WorkflowState) -> str:
    if state.get("resultados_aprovados"):
        return "node_finalizar"
    return "node_buscar_e_triar"

# 4. Graph Compilation
workflow = StateGraph(WorkflowState)

workflow.add_node("node_gerar_criterios", node_gerar_criterios)
workflow.add_node("node_buscar_e_triar", node_buscar_e_triar)
workflow.add_node("node_finalizar", node_finalizar)

workflow.set_entry_point("node_gerar_criterios")

workflow.add_conditional_edges(
    "node_gerar_criterios",
    route_after_criterios,
    {
        "node_buscar_e_triar": "node_buscar_e_triar",
        "node_gerar_criterios": "node_gerar_criterios"
    }
)

workflow.add_conditional_edges(
    "node_buscar_e_triar",
    route_after_triage,
    {
        "node_finalizar": "node_finalizar",
        "node_buscar_e_triar": "node_buscar_e_triar"
    }
)

workflow.add_edge("node_finalizar", END)

# Initialize checkpointer for LangGraph workflow state persistence.
# Production uses PostgreSQL; tests use MemorySaver (set by conftest.py).
postgres_url = postgres_checkpoint_database_url(DATABASE_URL)
if postgres_url:
    from langgraph.checkpoint.postgres import PostgresSaver
    logger.info("Configuring HITL checkpointer with PostgreSQL")
    _pg_saver_cm = PostgresSaver.from_conn_string(postgres_url)
    memory = _pg_saver_cm.__enter__()
    memory.setup()
else:
    # Test seam: MemorySaver for in-memory test databases
    from langgraph.checkpoint.memory import MemorySaver
    logger.info("Configuring HITL checkpointer with in-memory storage")
    memory = MemorySaver()

workflow_app = workflow.compile(
    checkpointer=memory,
    interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]
)
