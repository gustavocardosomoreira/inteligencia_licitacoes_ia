import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, AsyncGenerator
from sqlalchemy.orm import Session

from google.antigravity import Agent, LocalAgentConfig, CapabilitiesConfig

from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext, AgentProtocol
from app.domain.hitl import HitlCheckpointInterrupt, HitlState
from app.domain.tools import create_domain_tools
from app.llm.router import RouterLLM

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
    Retorna uma instância de RouterLLM configurada com os providers habilitados do tier solicitado.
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
                providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()
        else:
            providers = query.order_by(LLMProvider.priority.asc(), LLMProvider.id.asc()).all()

        if providers:
            configs = [
                {"model": p.model, "api_key": p.api_key or "", "api_base": p.api_base}
                for p in providers
            ]
            return RouterLLM(models_config=configs)
    except Exception as e:
        logger.warning(f"Erro ao carregar LLMProvider: {e}")
    finally:
        db.close()

    return RouterLLM()


class MaestroAgentService:
    """
    Serviço principal do Maestro utilizando o SDK Agent loop (google.antigravity).
    Implementa o contrato AgentProtocol.
    """

    def __init__(self, llm: Optional[RouterLLM] = None):
        self.llm = llm or get_router_for_tier("maestro")
        self.agent_harness = Agent(
            config=LocalAgentConfig(
                capabilities=CapabilitiesConfig(compaction_threshold=50000)
            )
        )

    def get_sdk_conversation_id(self, db: Session, workspace_id: str) -> Optional[str]:
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        return ws.sdk_conversation_id if ws else None

    def save_sdk_conversation_id(self, db: Session, workspace_id: str, conversation_id: str) -> Optional[str]:
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if ws:
            ws.sdk_conversation_id = conversation_id
            db.commit()
            return ws.sdk_conversation_id
        return None

    def build_system_prompt(self, context: AgentInputContext) -> str:
        """Contrói o system prompt completo integrando o prompt modular com as instruções evoluídas do workspace."""
        skill_name = f"{context.workspace_type}_skill"
        base_prompt = _load_skill_prompt(skill_name)
        if not base_prompt:
            base_prompt = "Você é o Maestro Especialista em Pesquisa de Preços (Art. 23 da Lei 14.133/2021)."

        system_parts = [base_prompt]
        system_parts.append(f"\n\n# CONTEXTO DO WORKSPACE\nWorkspace ID: {context.workspace_id}")
        system_parts.append(f"Descrição da Necessidade: {context.descricao_necessidade}")
        if context.criterios:
            system_parts.append(f"Critérios de Busca: {json.dumps(context.criterios, ensure_ascii=False)}")

        if context.maestro_instructions:
            system_parts.append(f"\n\n# INSTRUÇÕES EVOLUÍDAS (MEMÓRIA EXPERIENCIAL)\n{context.maestro_instructions}")

        return "\n".join(system_parts)

    async def stream_run(
        self,
        context: AgentInputContext,
        db: Optional[Session] = None
    ) -> AsyncGenerator[AgentEvent, None]:
        """
        Executa o loop agêntico do SDK Antigravity emitindo eventos contínuos de AgentEvent.
        Suporta o protocolo de Stateless Suspension em caso de HITL Checkpoint.
        """
        from app.db.session import SessionLocal
        session = db or SessionLocal()

        try:
            domain_tools = create_domain_tools(db=session, workspace_id=context.workspace_id)
            system_prompt = self.build_system_prompt(context)

            history = context.chat_history or []
            if context.user_message:
                history.append({"role": "user", "content": context.user_message})

            # Stream run do SDK Antigravity
            try:
                async for sdk_event in self.agent_harness.chat(
                    messages=history,
                    system=system_prompt,
                    tools=domain_tools,
                ):
                    event_type = getattr(sdk_event, "type", None) or "message"
                    payload = getattr(sdk_event, "payload", {}) or {}

                    if event_type == "thought":
                        yield AgentEvent(event_type=AgentEventType.THOUGHT, payload=payload)
                    elif event_type == "tool_call":
                        yield AgentEvent(event_type=AgentEventType.TOOL_CALL, payload=payload)
                    elif event_type == "tool_result":
                        yield AgentEvent(event_type=AgentEventType.TOOL_RESULT, payload=payload)
                    else:
                        yield AgentEvent(event_type=AgentEventType.MESSAGE, payload=payload)

            except HitlCheckpointInterrupt as hitl:
                # Trata a interrupção HITL: salva o HitlState no banco e emite o evento CHECKPOINT
                hitl_state = HitlState(
                    checkpoint_id=hitl.checkpoint_id,
                    pergunta=hitl.pergunta,
                    opcoes=hitl.opcoes,
                    conversation_history=history,
                    pending_tool_call_id=hitl.pending_tool_call_id
                )
                ws = session.query(Workspace).filter_by(id=context.workspace_id).first()
                if ws:
                    ws.hitl_state_json = hitl_state.model_dump_json()
                    session.commit()

                yield AgentEvent(
                    event_type=AgentEventType.CHECKPOINT,
                    payload={
                        "checkpoint_id": hitl.checkpoint_id,
                        "pergunta": hitl.pergunta,
                        "opcoes": hitl.opcoes
                    }
                )

        except Exception as e:
            logger.exception(f"Erro na execução do MaestroAgentService: {e}")
            yield AgentEvent(
                event_type=AgentEventType.ERROR,
                payload={"mensagem": str(e)}
            )
        finally:
            if not db:
                session.close()

    def build_resume_history(
        self,
        db: Session,
        workspace_id: str,
        user_answer: str
    ) -> List[Dict[str, Any]]:
        """
        Carrega o HitlState salvo no banco e injeta a resposta do usuário como retorno de ferramenta (Tool Return).
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws or not ws.hitl_state_json:
            raise ValueError(f"Nenhum estado de HITL pendente encontrado para o workspace {workspace_id}")

        hitl_state = HitlState.model_validate_json(ws.hitl_state_json)
        history = list(hitl_state.conversation_history)

        # Injeta a mensagem de retorno da ferramenta
        history.append({
            "role": "tool",
            "tool_call_id": hitl_state.pending_tool_call_id,
            "content": json.dumps({"resposta_usuario": user_answer}, ensure_ascii=False)
        })

        # Limpa o estado HITL pendente do banco após a retomada
        ws.hitl_state_json = None
        db.commit()

        return history
