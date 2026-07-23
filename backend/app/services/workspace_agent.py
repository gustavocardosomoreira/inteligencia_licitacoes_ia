import json
import logging
from typing import List, Dict, Any, Optional, Generator
from sqlalchemy.orm import Session

from app.llm.router import RouterLLM
from app.services.workspace_service import WorkspaceService
from app.db.workspace_models import WorkspaceChat
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

logger = logging.getLogger(__name__)

AGENT_SYSTEM_PROMPT = """Você é um Agente de Inteligência de Licitações operando sobre um Workspace de Levantamento de Mercado de Contratações Públicas (PNCP).

Suas capacidades:
1. 'evaluate_batch(limit)': Executa a triagem em bloco via SLM nos candidatos da fila.
2. 'get_candidates(tier, flag, limit)': Consulta a fila de candidatos do workspace.
3. 'get_candidate_detail(candidate_id)': Obtém metadados detalhados (itens, valores) de um candidato.
4. 'flag_candidate(candidate_id, flag)': Sinaliza um candidato como 'applicable' (gostei/relevante) ou 'unapplicable' (descarte).
5. 'chat_docs(candidate_id, question)': Analisa metadados/itens de um edital específico e responde a dúvidas pontuais (ex: exigência de ISO, prazos, etc).

Regras de comportamento:
- Quando o usuário pedir uma ação em lote (ex: 'analise os 10 primeiros editais'), você deve consultar os candidatos, verificar se precisam de triagem, obter detalhes se necessário e responder com precisão.
- Seja sempre objetivo, profissional e formate a resposta final em Markdown limpo e estruturado.
"""

class WorkspaceAgent:
    def __init__(self, workspace_service: Optional[WorkspaceService] = None, llm: Optional[RouterLLM] = None):
        self.workspace_service = workspace_service or WorkspaceService()
        self.llm = llm or RouterLLM()

    def run_task(
        self,
        db: Session,
        workspace_id: str,
        instruction: str
    ) -> Generator[Dict[str, Any], None, None]:
        """
        Executes a natural language agent instruction over the workspace and yields progress events.
        """
        yield {"step": "init", "message": f"Iniciando agente para tarefa: '{instruction}'"}

        ws = self.workspace_service.get_workspace(db, workspace_id)
        if not ws:
            yield {"step": "error", "message": "Workspace não encontrado"}
            return

        candidates = self.workspace_service.get_candidates(db, workspace_id, limit=20)
        
        # Prepare context for the agent
        candidates_summary = [
            {
                "id": c.id,
                "numero_pncp": c.numero_controle_pncp,
                "title": c.title,
                "description": c.description[:200] if c.description else "",
                "valor_estimado": c.valor_estimado,
                "triagem_resultado": c.triagem_resultado,
                "user_flag": c.user_flag
            }
            for c in candidates[:10]
        ]

        yield {"step": "thinking", "message": "Analisando contexto dos candidatos no workspace..."}

        user_prompt = f"""
Instrução do Usuário: {instruction}

Contexto do Workspace:
- ID: {ws.id}
- Necessidade: {ws.descricao_necessidade}
- Primeiros 10 Candidatos na Fila:
{json.dumps(candidates_summary, ensure_ascii=False, indent=2)}

Por favor, execute a tarefa e forneça a resposta estruturada em Markdown.
"""

        messages = [
            SystemMessage(content=AGENT_SYSTEM_PROMPT),
            HumanMessage(content=user_prompt)
        ]

        try:
            yield {"step": "executing", "message": "Gerando resposta inteligente via LLM..."}
            response = self.llm.invoke(messages)
            
            # Record chat in database
            self.workspace_service.get_workspace(db, workspace_id)
            chat_entry = WorkspaceChat(
                workspace_id=workspace_id,
                role="assistant",
                content=response.content
            )
            db.add(chat_entry)
            db.commit()

            yield {
                "step": "completed",
                "message": "Tarefa concluída com sucesso",
                "result": response.content
            }
        except Exception as e:
            logger.error(f"Error running workspace agent task: {e}")
            yield {"step": "error", "message": f"Erro na execução da tarefa: {str(e)}"}
