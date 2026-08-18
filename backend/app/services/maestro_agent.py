import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, AsyncGenerator, Literal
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

    async def run_candidate_evaluation(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: List[int],
        criterios: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Run HITL evaluation loop for up to 15 candidates.
        For each candidate: extract data → compare → generate score.
        Returns aggregate report when all candidates are evaluated.
        """
        from app.services.hitl_aggregate import HITLAggregateStrategy

        if len(candidate_ids) > 15:
            return {"erro": "Máximo de 15 candidatos por avaliação", "status": "erro"}

        # Get workspace criteria
        if not criterios:
            ws = db.query(Workspace).filter_by(id=workspace_id).first()
            if ws and ws.criterios_json:
                try:
                    import json
                    criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
                except (json.JSONDecodeError, TypeError):
                    criterios = {}
            else:
                criterios = {}

        # Create tools once (outside the loop)
        from app.domain.tools import create_domain_tools
        tools = create_domain_tools(db=db, workspace_id=workspace_id)
        tool_dict = {fn.__name__: fn for fn in tools}
        comparar_fn = tool_dict.get("comparar_candidato")

        # Evaluate each candidate
        avaliacoes = []
        for cid in candidate_ids:
            try:
                if comparar_fn:
                    result = comparar_fn(candidate_id=cid, criterios=criterios)
                    if result.get("status") != "erro":
                        avaliacoes.append({
                            "candidate_id": cid,
                            "title": result.get("candidate_title", f"Candidato {cid}"),
                            "similaridade": result.get("score", 0),
                            "conformidade": len(result.get("especificacoes_atendidas", [])) * 10,
                            "completude": 100 - len(result.get("especificacoes_nao_atendidas", [])) * 10,
                            "confianca": 0.8 if result.get("score", 0) > 50 else 0.5,
                            "tipo_objeto": "bem",  # Default; could be extracted from candidate metadata
                            "especificacoes_atendidas": result.get("especificacoes_atendidas", []),
                            "especificacoes_nao_atendidas": result.get("especificacoes_nao_atendidas", []),
                            "justificativa": result.get("justificativa", ""),
                        })
            except Exception as e:
                logger.warning(f"Erro ao avaliar candidato {cid}: {e}")
                avaliacoes.append({
                    "candidate_id": cid,
                    "title": f"Candidato {cid}",
                    "similaridade": 0,
                    "conformidade": 0,
                    "completude": 0,
                    "confianca": 0.0,
                    "tipo_objeto": "desconhecido",
                    "especificacoes_atendidas": [],
                    "especificacoes_nao_atendidas": [],
                    "justificativa": f"Erro na avaliação: {e}",
                })

        # Generate aggregate report
        strategy = HITLAggregateStrategy(llm=self.llm)
        report = strategy.calcular_agregado(avaliacoes, criterios=criterios)

        return {
            "status": "sucesso",
            "total_avaliados": report.total_avaliados,
            "ranking": [
                {
                    "candidate_id": r.candidate_id,
                    "title": r.title,
                    "score": r.score_sintetico,
                    "similaridade": r.similaridade_score,
                    "conformidade": r.conformidade_score,
                    "especificacoes_atendidas": r.especificacoes_atendidas,
                    "especificacoes_nao_atendidas": r.especificacoes_nao_atendidas,
                }
                for r in report.ranking
            ],
            "especificacoes_comuns": report.especificacoes_comuns,
            "outliers": report.outliers,
            "alertas": report.alertas,
            "resumo_executivo": report.resumo_executivo,
            "recomendacao": {
                "candidate_id": report.recomendacao.candidate_id,
                "title": report.recomendacao.title,
                "score": report.recomendacao.score,
                "justificativa": report.recomendacao.justificativa,
            } if report.recomendacao else None,
        }

    def capture_user_decision(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        decisao: Literal["aprovar", "rejeitar", "aprofundar", "ajustar"],
        justificativa: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Capture user decision for a candidate in the HITL flow.
        Persists to workspace memory for future reference.
        """
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        if not ws:
            return {"erro": "Workspace não encontrado", "status": "erro"}

        candidate = db.query(WorkspaceCandidate).filter_by(
            id=candidate_id, workspace_id=workspace_id
        ).first()
        if not candidate:
            return {"erro": f"Candidato {candidate_id} não encontrado", "status": "erro"}

        # Update candidate status based on decision
        if decisao == "aprovar":
            candidate.potencial_aprofundamento = "aprovado"
        elif decisao == "rejeitar":
            candidate.potencial_aprofundamento = "rejeitado"
            candidate.situacao = "descartado"
        elif decisao == "aprofundar":
            candidate.potencial_aprofundamento = "aprofundar"
            candidate.analise_profunda_status = "pendente"
        elif decisao == "ajustar":
            # User wants to modify criteria; no candidate status change
            pass

        # Store decision in workspace memory
        memoria = ws.maestro_instructions or ""
        memoria += f"\n[CANDIDATO {candidate_id}] Decisão: {decisao}"
        if justificativa:
            memoria += f" — {justificativa}"
        ws.maestro_instructions = memoria.strip()

        db.commit()

        return {
            "status": "sucesso",
            "candidate_id": candidate_id,
            "decisao": decisao,
            "mensagem": f"Decisão '{decisao}' registrada para candidato {candidate_id}.",
        }
