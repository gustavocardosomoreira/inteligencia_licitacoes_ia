"""Persistence and projection of safe AGY turn activity.

AGY remains the source of truth for conversation history.  This module owns a
small application projection used by the UI and audit surfaces; it deliberately
does not serialize SDK event payloads.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
import hashlib
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceTurn, WorkspaceTurnActivity
from app.domain.agent_contract import AgentEvent, AgentEventType


_MAX_SUMMARY_LENGTH = 1_000
_MAX_TOOL_NAME_LENGTH = 120
_MAX_SUBAGENT_ID_LENGTH = 120
_SAFE_IDENTIFIER = re.compile(r"^[a-zA-Z0-9_.:-]+$")
_SAFE_RUNTIME_ERROR_MESSAGES = frozenset({
    "Sessão AGY não encontrada.",
    "A conversa salva do agente é inválida e não pode ser retomada.",
})
_SAFE_ACTIVITY_EVENT_TYPES = frozenset({
    "turn", "reasoning", "tool", "progress", "checkpoint", "artifact", "message", "error"
})


def _bounded_text(value: Any, *, fallback: str, limit: int = _MAX_SUMMARY_LENGTH) -> str:
    if not isinstance(value, str) or not value.strip():
        return fallback
    return value.strip()[:limit]


def public_runtime_error_message(value: Any) -> str:
    """Expose only stable, intentionally user-facing runtime errors."""
    return value if isinstance(value, str) and value in _SAFE_RUNTIME_ERROR_MESSAGES else "A execução encontrou um erro."


def _safe_identifier(value: Any, *, limit: int) -> Optional[str]:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > limit or not _SAFE_IDENTIFIER.fullmatch(value):
        return None
    return value


def _event_type(event: AgentEvent) -> AgentEventType:
    value = event.event_type
    if isinstance(value, AgentEventType):
        return value
    try:
        return AgentEventType(value)
    except (TypeError, ValueError):
        return AgentEventType.MESSAGE


def _safe_progress_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep only bounded progress counters from a pipeline event."""
    metadata: dict[str, Any] = {}
    for key in ("step", "status"):
        value = _safe_identifier(payload.get(key), limit=120)
        if value is not None:
            metadata[key] = value
    for key in ("current", "total", "completed", "count"):
        value = payload.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and 0 <= value <= 1_000_000:
            metadata[key] = value
    return metadata


def _safe_checkpoint_options(value: Any) -> list[Any]:
    """Keep only the small, user-facing choice data needed by HITL UI."""
    if not isinstance(value, list):
        return []
    options: list[Any] = []
    for option in value[:20]:
        if isinstance(option, str):
            bounded = _bounded_text(option, fallback="", limit=200)
            if bounded:
                options.append(bounded)
        elif isinstance(option, dict):
            safe_option: dict[str, str] = {}
            for key in ("id", "value", "label"):
                identifier = _safe_identifier(option.get(key), limit=120)
                if identifier:
                    safe_option[key] = identifier
                elif key == "label":
                    label = _bounded_text(option.get(key), fallback="", limit=200)
                    if label:
                        safe_option[key] = label
            if safe_option:
                options.append(safe_option)
    return options


def _safe_activity_metadata(metadata: Any) -> dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    safe: dict[str, Any] = {}
    for key in ("tool_name", "step", "status"):
        value = _safe_identifier(metadata.get(key), limit=120)
        if value:
            safe[key] = value
    if "opcoes" in metadata:
        safe["opcoes"] = _safe_checkpoint_options(metadata["opcoes"])
    for key in ("current", "total", "completed", "count"):
        value = metadata.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1_000_000:
            safe[key] = value
    return safe


def _safe_activity_summary(
    event_type: str, status: str, metadata: dict[str, Any], supplied: Any
) -> str:
    if event_type == "reasoning":
        return "O agente atualizou o raciocínio."
    if event_type == "tool":
        tool_name = metadata.get("tool_name", "ferramenta")
        suffix = "em execução" if status == "started" else "falhou" if status == "failed" else "concluída"
        return f"{tool_name} {suffix}."
    if event_type == "progress":
        return f"Etapa {metadata.get('step', 'pipeline')}: {metadata.get('status', status or 'progress')}."
    if event_type == "checkpoint":
        return _bounded_text(supplied, fallback="O agente aguarda uma decisão.")
    if event_type == "error":
        return "A execução encontrou um erro."
    if event_type == "artifact":
        return "Um resultado estruturado está disponível."
    if event_type == "turn":
        return "Turn iniciado." if status == "running" else "Turn atualizado."
    return "Resposta atualizada."


def _safe_step_id(payload: dict[str, Any], fallback: str) -> str:
    """Use an application-provided stable step id when one is available."""
    explicit = payload.get("step_id")
    if explicit:
        return _safe_identifier(explicit, limit=180) or fallback
    call_id = payload.get("tool_call_id") or payload.get("call_id")
    if call_id:
        digest = hashlib.md5(str(call_id).encode()).hexdigest()[:8]
        return f"{fallback}:{digest}"
    return fallback


def project_agent_event(event: AgentEvent) -> dict[str, Any]:
    """Convert one agent event into a safe, displayable activity projection.

    The return value is an allow-list, not a filtered copy of the original
    payload.  In particular, thought text, tool arguments/results, call IDs,
    provider payloads, and exception details are never copied.
    """
    payload = event.payload if isinstance(event.payload, dict) else {}
    kind = _event_type(event)

    if kind is AgentEventType.THOUGHT:
        return {
            "event_type": "reasoning",
            "step_id": "reasoning",
            "status": "progress",
            "summary": "O agente atualizou o raciocínio.",
            "metadata": {},
        }

    if kind is AgentEventType.TOOL_CALL:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        metadata = {"tool_name": tool_name} if tool_name else {}
        label = tool_name or "ferramenta"
        return {
            "event_type": "tool",
            "step_id": _safe_step_id(payload, f"tool:{label}"),
            "status": "started",
            "summary": f"Executando {label}.",
            "metadata": metadata,
        }

    if kind is AgentEventType.TOOL_RESULT:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        failed = payload.get("status") in {"error", "failed", "erro", "falhou"} or bool(payload.get("error"))
        metadata = {"tool_name": tool_name} if tool_name else {}
        label = tool_name or "Ferramenta"
        return {
            "event_type": "tool",
            "step_id": _safe_step_id(payload, f"tool:{label}"),
            "status": "failed" if failed else "completed",
            "summary": f"{label} {'falhou' if failed else 'concluída'}.",
            "metadata": metadata,
        }

    if kind is AgentEventType.PIPELINE_STEP:
        metadata = _safe_progress_metadata(payload)
        step = metadata.get("step", "pipeline")
        status = metadata.get("status", "progress")
        return {
            "event_type": "progress",
            "step_id": _safe_step_id(payload, f"pipeline:{step}"),
            "status": status,
            "summary": f"Etapa {step}: {status}.",
            "metadata": metadata,
        }

    if kind is AgentEventType.CHECKPOINT:
        # The question/options are user-facing HITL content, unlike tool
        # payloads. Keep only the bounded question in the durable projection.
        dto = CheckpointDTO.from_payload(payload)
        return {
            "event_type": "checkpoint",
            "step_id": "checkpoint",
            "status": "waiting_for_input",
            "summary": dto.pergunta,
            "metadata": {"opcoes": dto.opcoes} if dto.opcoes else {},
        }

    if kind is AgentEventType.ERROR:
        # Runtime/provider exception strings can contain request data or
        # credentials. The UI receives the live error separately; durable
        # activity records only a stable generic outcome.
        return {
            "event_type": "error",
            "step_id": "error",
            "status": "failed",
            "summary": "A execução encontrou um erro.",
            "metadata": {},
        }

    if kind is AgentEventType.ARTIFACT:
        return {
            "event_type": "artifact",
            "step_id": "artifact",
            "status": "available",
            "summary": "Um resultado estruturado está disponível.",
            "metadata": {},
        }

    return {
        "event_type": "message",
        "step_id": "response",
        "status": "updated",
        "summary": "Resposta atualizada.",
        "metadata": {},
    }



@dataclass(frozen=True)
class CheckpointDTO:
    """The complete, allow-listed representation of a resumable checkpoint."""

    pergunta: str
    opcoes: list[Any]
    checkpoint_id: Optional[str]

    @classmethod
    def from_payload(cls, payload: Any) -> "CheckpointDTO":
        payload = payload if isinstance(payload, dict) else {}
        pergunta = _bounded_text(
            payload.get("pergunta") or payload.get("mensagem"),
            fallback="O agente aguarda uma decisão.",
        )
        opcoes = _safe_checkpoint_options(payload.get("opcoes"))
        checkpoint_id = _safe_identifier(
            payload.get("checkpoint_id") or payload.get("id"),
            limit=120,
        )
        return cls(pergunta=pergunta, opcoes=opcoes, checkpoint_id=checkpoint_id)

    def public_payload(self) -> dict[str, Any]:
        """Return precisely the user-visible checkpoint fields.

        A missing or malformed identifier is intentionally omitted.  Callers
        that need to persist a resumable wait must reject it rather than
        manufacture a replacement ID.
        """
        payload: dict[str, Any] = {"pergunta": self.pergunta, "opcoes": self.opcoes}
        if self.checkpoint_id is not None:
            payload["checkpoint_id"] = self.checkpoint_id
        return payload


def public_agent_event_payload(event: AgentEvent) -> dict[str, Any]:
    """Return the payload safe to send over the live application SSE stream.

    User-visible response text and supported checkpoint questions remain
    available. SDK thoughts and tool boundaries are reduced to status-only
    envelopes so clients cannot accidentally render private payloads.
    """
    payload = event.payload if isinstance(event.payload, dict) else {}
    kind = _event_type(event)
    if kind is AgentEventType.THOUGHT:
        return {"summary": "O agente atualizou o raciocínio."}
    if kind is AgentEventType.TOOL_CALL:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        return {"tool_name": tool_name, "status": "started"} if tool_name else {"status": "started"}
    if kind is AgentEventType.TOOL_RESULT:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        failed = payload.get("status") in {"error", "failed", "erro", "falhou"} or bool(payload.get("error"))
        result = {"status": "failed" if failed else "completed"}
        if tool_name:
            result["tool_name"] = tool_name
        return result
    if kind is AgentEventType.PIPELINE_STEP:
        return _safe_progress_metadata(payload)
    if kind is AgentEventType.CHECKPOINT:
        dto = CheckpointDTO.from_payload(payload)
        return dto.public_payload()
    if kind is AgentEventType.ERROR:
        return {
            "mensagem": public_runtime_error_message(payload.get("mensagem")),
            "summary": "A execução encontrou um erro.",
        }
    if kind is AgentEventType.MESSAGE:
        text = payload.get("text")
        if not isinstance(text, str):
            text = payload.get("content")
        return {"text": text if isinstance(text, str) else ""}
    if kind is AgentEventType.ARTIFACT:
        return {"status": "available"}
    return {}


class TurnStateError(ValueError):
    pass

class TurnActivityService:
    """Record and query ordered safe activity for workspace turns."""

    def __init__(self, db: Session):
        self.db = db

    def _conversation_id(self, workspace_id: str, explicit: Optional[str]) -> Optional[str]:
        workspace = self.db.query(Workspace).filter_by(id=workspace_id).first()
        if explicit:
            conversation = self.db.query(WorkspaceConversation).filter_by(
                id=explicit, workspace_id=workspace_id
            ).first()
            if conversation is not None:
                return conversation.id
        if workspace is None:
            return None
        conversation = self.db.query(WorkspaceConversation).filter_by(
            workspace_id=workspace_id
        ).order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()).first()
        return conversation.id if conversation is not None else None

    def _next_sequence(self, turn_id: str) -> int:
        current = self.db.query(func.max(WorkspaceTurnActivity.sequence)).filter_by(turn_id=turn_id).scalar()
        return (int(current) if current is not None else -1) + 1

    def _append(
        self,
        workspace_id: str,
        turn_id: str,
        projection: dict[str, Any],
        *,
        conversation_id: Optional[str] = None,
        subagent_id: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
    ) -> WorkspaceTurnActivity:
        step_id = _safe_identifier(projection.get("step_id"), limit=180) or "activity"
        row = self.db.query(WorkspaceTurnActivity).filter_by(
            turn_id=turn_id,
            step_id=step_id,
        ).one_or_none()
        now = datetime.now(timezone.utc)
        effective_conversation_id = self._conversation_id(workspace_id, conversation_id)
        if effective_conversation_id is None and conversation_id is None:
            turn = self.db.query(WorkspaceTurn).filter_by(id=turn_id).first()
            if turn is not None:
                effective_conversation_id = turn.conversation_id
        if row is None:
            row = WorkspaceTurnActivity(
                workspace_id=workspace_id,
                conversation_id=effective_conversation_id,
                turn_id=turn_id,
                sequence=self._next_sequence(turn_id),
                step_id=step_id,
                created_at=occurred_at or now,
            )
            self.db.add(row)
        else:
            row.conversation_id = effective_conversation_id or row.conversation_id
        row.event_type = projection["event_type"]
        row.status = projection["status"]
        row.summary = _bounded_text(projection.get("summary"), fallback="Atividade do agente.")
        row.subagent_id = _safe_identifier(subagent_id, limit=_MAX_SUBAGENT_ID_LENGTH)
        row.metadata_json = json.dumps(projection.get("metadata") or {}, ensure_ascii=False, sort_keys=True)
        row.updated_at = now
        self.db.commit()
        self.db.refresh(row)
        return row

    def resume_turn(
        self,
        workspace_id: str,
        checkpoint_id: str,
        *,
        conversation_id: Optional[str] = None,
    ) -> str:
        active_turn = self.validate_resume_checkpoint(
            workspace_id,
            checkpoint_id,
            conversation_id=conversation_id,
        )
        active_turn.outcome_status = "running"
        self.db.commit()
        return active_turn.id

    def validate_resume_checkpoint(
        self,
        workspace_id: str,
        checkpoint_id: str,
        *,
        conversation_id: Optional[str] = None,
    ) -> WorkspaceTurn:
        """Validate checkpoint identity and ownership without changing turn state."""
        safe_checkpoint_id = _safe_identifier(checkpoint_id, limit=120)
        if safe_checkpoint_id is None:
            raise TurnStateError("O checkpoint não possui um identificador seguro para retomar.")
        active_turn = self.db.query(WorkspaceTurn).filter(
            WorkspaceTurn.workspace_id == workspace_id,
            WorkspaceTurn.outcome_status.in_(["waiting_for_input", "awaiting_input"])
        )
        if conversation_id is not None:
            active_turn = active_turn.filter(
                WorkspaceTurn.conversation_id == conversation_id
            )
        active_turn = active_turn.first()
        if not active_turn:
            raise TurnStateError("Nenhum turn aguardando input.")
        if not active_turn.checkpoint_id:
            raise TurnStateError("O checkpoint legado não possui um identificador seguro para retomar.")
        if active_turn.checkpoint_id != safe_checkpoint_id:
            raise TurnStateError("Checkpoint ID mismatch.")
        return active_turn

    def start_turn(
        self,
        workspace_id: str,
        *,
        conversation_id: Optional[str] = None,
        turn_id: Optional[str] = None,
    ) -> str:
        active_turn = self.db.query(WorkspaceTurn).filter(
            WorkspaceTurn.workspace_id == workspace_id,
            WorkspaceTurn.outcome_status.in_(["running", "waiting_for_input", "awaiting_input"])
        ).first()
        if active_turn:
            raise TurnStateError("O workspace já possui um turn ativo.")

        resolved_turn_id = turn_id or uuid.uuid4().hex
        self.db.add(
            WorkspaceTurn(
                id=resolved_turn_id,
                workspace_id=workspace_id,
                conversation_id=self._conversation_id(workspace_id, conversation_id),
                started_at=datetime.now(timezone.utc),
                outcome_status="running",
            )
        )
        self.db.commit()
        return resolved_turn_id

    def record_event(
        self,
        workspace_id: str,
        turn_id: str,
        event: AgentEvent,
        *,
        conversation_id: Optional[str] = None,
        subagent_id: Optional[str] = None,
    ) -> WorkspaceTurnActivity:
        return self._append(
            workspace_id,
            turn_id,
            project_agent_event(event),
            conversation_id=conversation_id,
            subagent_id=subagent_id,
            occurred_at=event.timestamp,
        )

    def finish_turn(
        self,
        workspace_id: str,
        turn_id: str,
        *,
        status: str = "completed",
        conversation_id: Optional[str] = None,
        checkpoint_id: Optional[str] = None,
        checkpoint_question: Optional[str] = None,
        checkpoint_options: Optional[list[Any]] = None,
    ) -> Optional[WorkspaceTurn]:
        safe_status = status if status in {"completed", "failed", "cancelled", "waiting_for_input", "awaiting_input"} else "completed"
        if safe_status == "awaiting_input":
            safe_status = "waiting_for_input"
        if safe_status == "waiting_for_input" and not checkpoint_id:
            raise TurnStateError("checkpoint_id is required when status is waiting_for_input")
            
        turn = self.db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if turn is not None:
            turn.completed_at = datetime.now(timezone.utc)
            turn.outcome_status = safe_status
            turn.conversation_id = self._conversation_id(workspace_id, conversation_id) or turn.conversation_id
            turn.checkpoint_id = checkpoint_id
            turn.checkpoint_question = checkpoint_question
            turn.checkpoint_options_json = json.dumps(checkpoint_options) if checkpoint_options is not None else None
            self.db.commit()
        return turn

    def list_activity(
        self,
        workspace_id: str,
        *,
        turn_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        limit: int = 500,
    ) -> list[WorkspaceTurnActivity]:
        safe_limit = max(1, min(int(limit), 1_000))
        query = self.db.query(WorkspaceTurnActivity).filter_by(workspace_id=workspace_id)
        if turn_id:
            query = query.filter_by(turn_id=turn_id)
        if conversation_id:
            query = query.filter_by(conversation_id=conversation_id)
        if turn_id:
            # Sequence is the arrival order for a turn. Event timestamps can
            # be supplied by an upstream stream and must not reorder it.
            ordering = (WorkspaceTurnActivity.sequence.asc(), WorkspaceTurnActivity.id.asc())
        else:
            ordering = (
                WorkspaceTurnActivity.created_at.asc(),
                WorkspaceTurnActivity.sequence.asc(),
                WorkspaceTurnActivity.id.asc(),
            )
        return query.order_by(*ordering).limit(safe_limit).all()

    def list_turns(
        self,
        workspace_id: str,
        *,
        turn_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[WorkspaceTurn]:
        safe_limit = max(1, min(int(limit), 1_000))
        query = self.db.query(WorkspaceTurn).filter_by(workspace_id=workspace_id)
        if turn_id:
            query = query.filter_by(id=turn_id)
        if conversation_id:
            query = query.filter_by(conversation_id=conversation_id)
        return query.order_by(WorkspaceTurn.started_at.asc(), WorkspaceTurn.id.asc()).limit(safe_limit).all()


def serialize_activity(row: WorkspaceTurnActivity) -> dict[str, Any]:
    try:
        metadata = json.loads(row.metadata_json or "{}")
    except (TypeError, json.JSONDecodeError):
        metadata = {}
    metadata = _safe_activity_metadata(metadata)
    event_type = (
        row.event_type
        if isinstance(row.event_type, str) and row.event_type in _SAFE_ACTIVITY_EVENT_TYPES
        else "message"
    )
    status = _safe_identifier(row.status, limit=40) or "updated"
    if status == "awaiting_input":
        status = "waiting_for_input"
    step_id = f"step-{row.sequence}"
    summary = _safe_activity_summary(event_type, status, metadata, row.summary)
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "conversation_id": row.conversation_id,
        "turn_id": row.turn_id,
        "sequence": row.sequence,
        "step_id": step_id,
        "event_type": event_type,
        "type": event_type,
        "status": status,
        "summary": summary,
        "label": metadata.get("tool_name") or event_type,
        "detail": summary,
        "subagent_id": _safe_identifier(row.subagent_id, limit=_MAX_SUBAGENT_ID_LENGTH),
        "metadata": metadata,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_turn(turn: WorkspaceTurn) -> dict[str, Any]:
    outcome_status = (
        turn.outcome_status
        if isinstance(turn.outcome_status, str)
        and turn.outcome_status in {"running", "completed", "failed", "cancelled", "waiting_for_input", "awaiting_input"}
        else "failed"
    )
    if outcome_status == "awaiting_input":
        outcome_status = "waiting_for_input"
    payload = {
        "id": turn.id,
        "workspace_id": turn.workspace_id,
        "conversation_id": turn.conversation_id,
        "started_at": turn.started_at,
        "completed_at": turn.completed_at,
        "outcome_status": outcome_status,
    }
    if turn.checkpoint_id:
        payload["checkpoint_id"] = turn.checkpoint_id
        payload["checkpoint_question"] = turn.checkpoint_question
        try:
            payload["checkpoint_options"] = json.loads(turn.checkpoint_options_json or "[]")
        except:
            payload["checkpoint_options"] = []
    return payload
