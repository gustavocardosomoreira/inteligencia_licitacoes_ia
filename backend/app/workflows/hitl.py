import os
import sqlite3
from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver

from app.domain.models import CriteriosBusca, ContratacaoPNCP
from app.llm.factory import obter_llm
from app.services.triage import TriageService
from app.services.ingestion import IngestionService
from app.db.session import DB_PATH, SessionLocal

# 1. State Schema
class WorkflowState(TypedDict):
    thread_id: str
    descricao_necessidade: str
    data_inicial: str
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
def node_gerar_criterios(state: WorkflowState) -> Dict[str, Any]:
    """
    Gera critérios de busca técnicos a partir da necessidade descrita pelo usuário.
    """
    try:
        llm = obter_llm()
        triage_service = TriageService(llm=llm)
        
        feedback = state.get("feedback_criterios", "")
        desc = state["descricao_necessidade"]
        if feedback:
            desc = f"{desc}\n\n[FEEDBACK ANTERIOR DO USUÁRIO PARA CORREÇÃO DOS CRITÉRIOS]: {feedback}"
            
        criterios: CriteriosBusca = triage_service.gerar_criterios_de_busca(
            descricao_necessidade=desc
        )
        
        return {
            "criterios": criterios,
            "criterios_aprovados": False,  # Reseta para aprovação humana
            "feedback_criterios": "",      # Reseta feedback após processar
            "mensagem_erro": None
        }
    except Exception as e:
        return {
            "mensagem_erro": f"Erro em node_gerar_criterios: {str(e)}"
        }

def node_buscar_e_triar(state: WorkflowState) -> Dict[str, Any]:
    """
    Busca as contratações no PNCP e realiza a triagem IA.
    """
    try:
        criterios = state.get("criterios")
        data_inicial = state.get("data_inicial")
        
        if not criterios:
            raise ValueError("Critérios de busca ausentes na transição.")
            
        # IngestionService exige Session do SQLAlchemy
        db = SessionLocal()
        try:
            ingestion_service = IngestionService(db_session=db)
            
            # Realiza a busca no PNCP com o objeto gerado
            candidatos: List[ContratacaoPNCP] = ingestion_service.buscar_lista_contratacoes(
                termo_busca=criterios.objeto,
                data_inicial=data_inicial
            )
            
            # Se não achou nada com o objeto principal, tenta buscar usando os sinônimos
            if not candidatos and criterios.sinonimos_tecnicos:
                for sinonimo in criterios.sinonimos_tecnicos:
                    candidatos = ingestion_service.buscar_lista_contratacoes(
                        termo_busca=sinonimo,
                        data_inicial=data_inicial
                    )
                    if candidatos:
                        break
        finally:
            db.close()
            
        # TriageService avalia os candidatos contra os critérios técnicos
        llm = obter_llm()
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
            
        resultados_triagem = triage_service.avaliar_candidatos(
            criterios=criterios_eval,
            candidatos=candidatos
        )
        
        # Filtrar candidatos excluídos manualmente
        excluidos = state.get("excluidos_ids", [])
        if excluidos:
            resultados_triagem = [
                r for r in resultados_triagem
                if str(r["contratacao"]["numero_controle_pncp"]) not in excluidos
            ]
        
        return {
            "candidatos": candidatos,
            "resultados_triagem": resultados_triagem,
            "resultados_aprovados": False,  # Reseta para aprovação humana
            "feedback_triagem": "",         # Reseta feedback após processar
            "mensagem_erro": None
        }
    except Exception as e:
        return {
            "mensagem_erro": f"Erro em node_buscar_e_triar: {str(e)}"
        }


def node_finalizar(state: WorkflowState) -> Dict[str, Any]:
    """
    Consolida e finaliza o fluxo.
    """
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

# Certifica que a pasta data/db/ existe fisicamente antes de conectar
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

# Conexão SQLite compartilhada para persistência thread-safe
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.execute("PRAGMA journal_mode=WAL;")
memory = SqliteSaver(conn)

workflow_app = workflow.compile(
    checkpointer=memory,
    interrupt_after=["node_gerar_criterios", "node_buscar_e_triar"]
)
