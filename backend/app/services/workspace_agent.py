import os
import json
import logging
from typing import List, Dict, Any, Optional, Generator
from sqlalchemy.orm import Session

from app.services.workspace_service import WorkspaceService
from app.db.workspace_models import WorkspaceChat
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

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

AGENT_SYSTEM_PROMPT = """Você é um Agente de Inteligência de Licitações operando sobre um Workspace de Levantamento de Mercado de Contratações Públicas (PNCP).

Suas capacidades:
1. Analisar métricas atuais do workspace, incluindo avaliação semântica, viabilidade rápida e decisão do usuário.
2. Consultar o diretório de candidatos na ordem natural do PNCP.
3. Obter detalhes e documentos de um candidato quando necessário.
4. Considerar priorização e exclusão reversível do usuário separadamente da avaliação semântica.

Regras de comportamento:
- Para perguntas quantitativas, use exclusivamente as métricas atuais fornecidas no contexto. Classificações históricas da antiga pré-triagem não são decisões atuais.
- Viabilidade rápida é consultiva e não exclui candidatos nem determina elegibilidade de evidência.
- Seja sempre objetivo, profissional e formate a resposta final em Markdown limpo e estruturado.
"""

class WorkspaceAgent:
    """Deprecated compatibility helper for callers outside active APIs.

    Active workspace turns are owned by ``MaestroAgentService`` and
    ``WorkspaceAgentRuntime``.  Keeping this adapter injectable preserves old
    library callers without constructing a second provider router.
    """

    def __init__(self, workspace_service: Optional[WorkspaceService] = None, llm: Optional[Any] = None):
        self.workspace_service = workspace_service or WorkspaceService()
        self.llm = llm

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

        stats = self.workspace_service.get_workspace_stats(db, workspace_id)
        candidates = self.workspace_service.get_candidates(db, workspace_id, limit=50)
        
        # Prepare context for the agent
        candidates_summary = [
            {
                "id": c.id,
                "numero_pncp": c.numero_controle_pncp,
                "title": c.title,
                "description": c.description[:200] if c.description else "",
                "valor_estimado": c.valor_estimado,
                "legacy_triage_resultado": c.triagem_resultado,
            }
            for c in candidates
        ]

        stats_summary = {
            "total_candidatos": stats.get("total_candidates", 0),
            "total_avaliados": stats.get("total_avaliados", 0),
            "total_pendentes": stats.get("total_pendentes", 0),
            "total_matches": stats.get("total_matches", 0),
            "avaliacao_semantica": stats.get("semantic_triage_counts", {}),
            "decisoes_usuario": stats.get("user_disposition_counts", {}),
            "viabilidade_rapida": stats.get("quick_viability_counts", {}),
            "valor_total_estimado_matches": stats.get("valor_total_matches", 0.0),
        }

        yield {"step": "thinking", "message": "Analisando contexto e métricas globais do workspace..."}

        user_prompt = f"""
Instrução do Usuário: {instruction}

Contexto do Workspace:
- ID: {ws.id}
- Necessidade: {ws.descricao_necessidade}

Métricas Globais do Workspace (USE ESTES NÚMEROS CONSOLIDADOS PARA PERGUNTAS QUANTITATIVAS):
{json.dumps(stats_summary, ensure_ascii=False, indent=2)}

Fila de Candidatos do Workspace ({len(candidates_summary)} exibidos de {stats.get("total_candidates", 0)}):
{json.dumps(candidates_summary, ensure_ascii=False, indent=2)}

Por favor, execute a tarefa e forneça a resposta estruturada em Markdown.
"""

        system_prompt = _load_skill_prompt("workspace_agent") or AGENT_SYSTEM_PROMPT

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ]

        try:
            if self.llm is None:
                yield {
                    "step": "error",
                    "message": "WorkspaceAgent é compatibilidade legada; use o runtime AGY.",
                }
                return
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
