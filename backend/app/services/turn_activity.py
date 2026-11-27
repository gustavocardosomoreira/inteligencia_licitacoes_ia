"""Persistence and projection of safe AGY turn activity.

AGY remains the source of truth for conversation history.  This module owns a
small application projection used by the UI and audit surfaces; it deliberately
does not serialize SDK event payloads.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.db.workspace_models import (
    Workspace,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.services.workspace_trajectory import (
    WorkspaceTrajectoryService,
    event_sdk_trajectory_id,
    event_trajectory_attribution,
)


_MAX_SUMMARY_LENGTH = 1_000
_MAX_TOOL_NAME_LENGTH = 120
_MAX_SUBAGENT_ID_LENGTH = 120
_SAFE_IDENTIFIER = re.compile(r"^[a-zA-Z0-9_.:-]+$")
_SAFE_TRAJECTORY_LABEL = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 .:_-]{0,119}$")
_SAFE_RUNTIME_ERROR_MESSAGES = frozenset({
    "Sessão AGY não encontrada.",
    "A conversa salva do agente é inválida e não pode ser retomada.",
})
_HISTORY_CURSOR_VERSION = 1
_HISTORY_CURSOR_MAX_LENGTH = 4_096
_SAFE_ACTIVITY_EVENT_TYPES = frozenset({
    "turn", "reasoning", "tool", "progress", "checkpoint", "artifact", "message", "error",
    "steering",
})


class TurnStateError(ValueError):
    """A persisted turn cannot safely perform the requested transition."""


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


def _safe_trajectory_label(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if _SAFE_TRAJECTORY_LABEL.fullmatch(value) else None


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
    checkpoint_id = _safe_identifier(metadata.get("checkpoint_id"), limit=200)
    if checkpoint_id:
        safe["checkpoint_id"] = checkpoint_id
    steering_id = _safe_identifier(metadata.get("steering_id"), limit=160)
    if steering_id:
        safe["steering_id"] = steering_id
    if isinstance(metadata.get("options"), list):
        options = _safe_checkpoint_options(metadata["options"])
        if options:
            safe["options"] = options
    for key in ("tool_name", "step", "status"):
        value = _safe_identifier(metadata.get(key), limit=120)
        if value:
            safe[key] = value
    attribution = _safe_identifier(metadata.get("trajectory_attribution"), limit=40)
    if attribution in {"verified", "unverified"}:
        safe["trajectory_attribution"] = attribution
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
    if event_type == "steering":
        if status == "applied":
            return "Orientação aplicada."
        if status == "successor":
            return "Orientação reservada para o próximo turno."
        return "Orientação recebida."
    return "Resposta atualizada."


def _safe_step_id(payload: dict[str, Any], fallback: str) -> str:
    """Use a stable application id without exposing provider call handles."""
    call_id = payload.get("call_id")
    if isinstance(call_id, str) and call_id:
        digest = hashlib.sha256(call_id.encode("utf-8")).hexdigest()[:16]
        return f"tool-call:{digest}"
    return _safe_identifier(payload.get("step_id"), limit=180) or fallback


def _checkpoint_step_id(payload: dict[str, Any]) -> str:
    """Give each application checkpoint a stable, non-provider activity key."""
    checkpoint_id = _safe_identifier(payload.get("checkpoint_id"), limit=200)
    if checkpoint_id:
        digest = hashlib.sha256(checkpoint_id.encode("utf-8")).hexdigest()[:16]
        return f"checkpoint:{digest}"
    return "checkpoint"


def _with_trajectory(payload: dict[str, Any], projection: dict[str, Any]) -> dict[str, Any]:
    """Attach only safe attribution state; never copy an SDK trajectory id."""
    attribution = event_trajectory_attribution(payload)
    if attribution:
        metadata = dict(projection.get("metadata") or {})
        metadata["trajectory_attribution"] = attribution
        projection["metadata"] = metadata
    return projection


def project_agent_event(event: AgentEvent) -> dict[str, Any]:
    """Convert one agent event into a safe, displayable activity projection.

    The return value is an allow-list, not a filtered copy of the original
    payload.  In particular, thought text, tool arguments/results, call IDs,
    provider payloads, and exception details are never copied.
    """
    payload = event.payload if isinstance(event.payload, dict) else {}
    kind = _event_type(event)

    if kind is AgentEventType.THOUGHT:
        return _with_trajectory(payload, {
            "event_type": "reasoning",
            "step_id": _safe_step_id(payload, "reasoning"),
            "status": "progress",
            "summary": "O agente atualizou o raciocínio.",
            "metadata": {},
        })

    if kind is AgentEventType.TOOL_CALL:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        metadata = {"tool_name": tool_name} if tool_name else {}
        label = tool_name or "ferramenta"
        return _with_trajectory(payload, {
            "event_type": "tool",
            "step_id": _safe_step_id(payload, f"tool:{label}"),
            "status": "started",
            "summary": f"Executando {label}.",
            "metadata": metadata,
        })

    if kind is AgentEventType.TOOL_RESULT:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        failed = payload.get("status") in {"error", "failed", "erro", "falhou"} or bool(payload.get("error"))
        metadata = {"tool_name": tool_name} if tool_name else {}
        label = tool_name or "Ferramenta"
        return _with_trajectory(payload, {
            "event_type": "tool",
            "step_id": _safe_step_id(payload, f"tool:{label}"),
            "status": "failed" if failed else "completed",
            "summary": f"{label} {'falhou' if failed else 'concluída'}.",
            "metadata": metadata,
        })

    if kind is AgentEventType.PIPELINE_STEP:
        metadata = _safe_progress_metadata(payload)
        step = metadata.get("step", "pipeline")
        status = metadata.get("status", "progress")
        return _with_trajectory(payload, {
            "event_type": "progress",
            "step_id": _safe_step_id(payload, f"pipeline:{step}"),
            "status": status,
            "summary": f"Etapa {step}: {status}.",
            "metadata": metadata,
        })

    if kind is AgentEventType.CHECKPOINT:
        # The question/options are user-facing HITL content, unlike tool
        # payloads. Keep only the bounded question in the durable projection.
        question = _bounded_text(
            payload.get("pergunta") or payload.get("mensagem"),
            fallback="O agente aguarda uma decisão.",
        )
        metadata: dict[str, Any] = {}
        checkpoint_id = _safe_identifier(payload.get("checkpoint_id"), limit=200)
        if checkpoint_id:
            metadata["checkpoint_id"] = checkpoint_id
        options = _safe_checkpoint_options(payload.get("opcoes"))
        if options:
            metadata["options"] = options
        return _with_trajectory(payload, {
            "event_type": "checkpoint",
            "step_id": _checkpoint_step_id(payload),
            "status": "awaiting_input",
            "summary": question,
            "metadata": metadata,
        })

    if kind is AgentEventType.ERROR:
        # Runtime/provider exception strings can contain request data or
        # credentials. The UI receives the live error separately; durable
        # activity records only a stable generic outcome.
        return _with_trajectory(payload, {
            "event_type": "error",
            "step_id": "error",
            "status": "failed",
            "summary": "A execução encontrou um erro.",
            "metadata": {},
        })

    if kind is AgentEventType.ARTIFACT:
        return _with_trajectory(payload, {
            "event_type": "artifact",
            "step_id": "artifact",
            "status": "available",
            "summary": "Um resultado estruturado está disponível.",
            "metadata": {},
        })

    return _with_trajectory(payload, {
        "event_type": "message",
        "step_id": "response",
        "status": "updated",
        "summary": "Resposta atualizada.",
        "metadata": {},
    })


def public_agent_event_payload(event: AgentEvent) -> dict[str, Any]:
    """Return the payload safe to send over the live application SSE stream.

    User-visible response text and supported checkpoint questions remain
    available. SDK thoughts and tool boundaries are reduced to status-only
    envelopes so clients cannot accidentally render private payloads. SDK
    Step IDs remain internal; clients correlate events through activity IDs.
    """
    payload = dict(event.payload) if isinstance(event.payload, dict) else {}
    attribution = event_trajectory_attribution(event)
    # SDK trajectory ids are only correlation inputs. API routes replace them
    # with the application-owned id from the persisted target turn after
    # recording the event; never emit the SDK value from this generic helper.
    payload.pop("trajectory_id", None)
    kind = _event_type(event)
    if kind is AgentEventType.THOUGHT:
        result = {"summary": "O agente atualizou o raciocínio."}
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.TOOL_CALL:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        result = {
            "status": "started",
        }
        if tool_name:
            result["tool_name"] = tool_name
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.TOOL_RESULT:
        tool_name = _safe_identifier(
            payload.get("tool_name") or payload.get("name") or payload.get("tool"),
            limit=_MAX_TOOL_NAME_LENGTH,
        )
        failed = payload.get("status") in {"error", "failed", "erro", "falhou"} or bool(payload.get("error"))
        result = {
            "status": "failed" if failed else "completed",
        }
        if tool_name:
            result["tool_name"] = tool_name
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.PIPELINE_STEP:
        result = _safe_progress_metadata(payload)
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.CHECKPOINT:
        result = {
            "pergunta": _bounded_text(
                payload.get("pergunta") or payload.get("mensagem"),
                fallback="O agente aguarda uma decisão.",
            ),
            "opcoes": _safe_checkpoint_options(payload.get("opcoes")),
        }
        checkpoint_id = _safe_identifier(payload.get("checkpoint_id"), limit=200)
        if checkpoint_id:
            # This is the application checkpoint handle needed to submit a
            # response. It is safe to expose; provider interaction objects
            # and their payloads remain excluded from the projection.
            result["checkpoint_id"] = checkpoint_id
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.ERROR:
        result = {"mensagem": "A execução encontrou um erro."}
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.MESSAGE:
        text = payload.get("text")
        if not isinstance(text, str):
            text = payload.get("content")
        result = {"text": text if isinstance(text, str) else ""}
        # Delta/snapshot semantics are public transport metadata, not provider
        # payload. Dropping this bit makes the browser concatenate cumulative
        # AGY snapshots and duplicates the visible/persisted answer.
        if isinstance(payload.get("delta"), bool):
            result["delta"] = payload["delta"]
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    if kind is AgentEventType.ARTIFACT:
        result = {"status": "available"}
        if attribution:
            result["trajectory_attribution"] = attribution
        return result
    result: dict[str, Any] = {}
    if attribution:
        result["trajectory_attribution"] = attribution
    return result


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
            # The activity foreign keys point to durable conversations, never
            # to the legacy SDK identity. Production routes pass an existing
            # durable conversation id; pre-conversation fixtures remain
            # unscoped by returning None rather than violating that FK.
        if workspace is None:
            return None
        conversation = self.db.query(WorkspaceConversation).filter_by(
            workspace_id=workspace_id
        ).order_by(WorkspaceConversation.created_at.asc(), WorkspaceConversation.id.asc()).first()
        return conversation.id if conversation is not None else None

    def _next_sequence(self, turn_id: str) -> int:
        current = self.db.query(func.max(WorkspaceTurnActivity.sequence)).filter_by(turn_id=turn_id).scalar()
        return (int(current) if current is not None else -1) + 1

    @staticmethod
    def _cursor_datetime(value: Any) -> datetime:
        if not isinstance(value, str) or not value:
            raise ValueError("Cursor de histórico inválido")
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Cursor de histórico inválido") from exc

    @classmethod
    def _decode_history_cursor(
        cls,
        token: str,
        *,
        workspace_id: str,
        conversation_id: Optional[str],
        turn_id: Optional[str],
    ) -> dict[str, Any]:
        if not isinstance(token, str) or not token or len(token) > _HISTORY_CURSOR_MAX_LENGTH:
            raise ValueError("Cursor de histórico inválido")
        try:
            padding = "=" * (-len(token) % 4)
            payload = json.loads(base64.urlsafe_b64decode(token + padding).decode("utf-8"))
        except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError("Cursor de histórico inválido") from exc
        if not isinstance(payload, dict) or (
            payload.get("v") != _HISTORY_CURSOR_VERSION
            or payload.get("workspace_id") != workspace_id
            or payload.get("conversation_id") != conversation_id
            or payload.get("turn_id") != turn_id
        ):
            raise ValueError("Cursor de histórico incompatível com a consulta")

        activity = payload.get("activity")
        if activity is not None:
            if not isinstance(activity, dict) or not isinstance(activity.get("id"), int):
                raise ValueError("Cursor de atividade inválido")
            if turn_id:
                if not isinstance(activity.get("sequence"), int):
                    raise ValueError("Cursor de atividade inválido")
            else:
                activity = {
                    **activity,
                    "created_at": cls._cursor_datetime(activity.get("created_at")),
                }
                if not isinstance(activity.get("sequence"), int):
                    raise ValueError("Cursor de atividade inválido")

        turn = payload.get("turn")
        if turn is not None:
            if not isinstance(turn, dict) or not isinstance(turn.get("id"), str):
                raise ValueError("Cursor de turno inválido")
            turn = {**turn, "started_at": cls._cursor_datetime(turn.get("started_at"))}

        return {"activity": activity, "turn": turn}

    @staticmethod
    def _encode_history_cursor(
        *,
        workspace_id: str,
        conversation_id: Optional[str],
        turn_id: Optional[str],
        activity: Optional[dict[str, Any]],
        turn: Optional[dict[str, Any]],
    ) -> str:
        activity_position = dict(activity) if activity is not None else None
        if isinstance(activity_position, dict) and isinstance(activity_position.get("created_at"), datetime):
            activity_position["created_at"] = activity_position["created_at"].isoformat()
        turn_position = dict(turn) if turn is not None else None
        if isinstance(turn_position, dict) and isinstance(turn_position.get("started_at"), datetime):
            turn_position["started_at"] = turn_position["started_at"].isoformat()
        payload = {
            "v": _HISTORY_CURSOR_VERSION,
            "workspace_id": workspace_id,
            "conversation_id": conversation_id,
            "turn_id": turn_id,
            "activity": activity_position,
            "turn": turn_position,
        }
        encoded = base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).decode("ascii")
        return encoded.rstrip("=")

    def list_history_page(
        self,
        workspace_id: str,
        *,
        conversation_id: Optional[str] = None,
        turn_id: Optional[str] = None,
        limit: int = 500,
        cursor: Optional[str] = None,
    ) -> dict[str, Any]:
        """Read one stable keyset page of durable turns and safe activity.

        The cursor is bound to its workspace and filters. Activity and turn
        positions advance independently because their durable timelines have
        different ordering keys.
        """
        safe_limit = max(1, min(int(limit), 1_000))
        position = self._decode_history_cursor(
            cursor,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
        ) if cursor else {"activity": None, "turn": None}

        activity_query = self.db.query(WorkspaceTurnActivity).outerjoin(
            WorkspaceTurn,
            WorkspaceTurn.id == WorkspaceTurnActivity.turn_id,
        ).filter(WorkspaceTurnActivity.workspace_id == workspace_id)
        if turn_id:
            activity_query = activity_query.filter(WorkspaceTurnActivity.turn_id == turn_id)
        if conversation_id:
            # Older activity rows may lack their direct conversation link;
            # the durable turn relation still provides an authoritative scope.
            activity_query = activity_query.filter(or_(
                WorkspaceTurnActivity.conversation_id == conversation_id,
                and_(
                    WorkspaceTurnActivity.conversation_id.is_(None),
                    WorkspaceTurn.conversation_id == conversation_id,
                ),
            ))

        activity_after = position["activity"]
        if activity_after:
            if turn_id:
                activity_query = activity_query.filter(or_(
                    WorkspaceTurnActivity.sequence > activity_after["sequence"],
                    and_(
                        WorkspaceTurnActivity.sequence == activity_after["sequence"],
                        WorkspaceTurnActivity.id > activity_after["id"],
                    ),
                ))
                activity_order = (
                    WorkspaceTurnActivity.sequence.asc(),
                    WorkspaceTurnActivity.id.asc(),
                )
            else:
                activity_query = activity_query.filter(or_(
                    WorkspaceTurnActivity.created_at > activity_after["created_at"],
                    and_(
                        WorkspaceTurnActivity.created_at == activity_after["created_at"],
                        WorkspaceTurnActivity.sequence > activity_after["sequence"],
                    ),
                    and_(
                        WorkspaceTurnActivity.created_at == activity_after["created_at"],
                        WorkspaceTurnActivity.sequence == activity_after["sequence"],
                        WorkspaceTurnActivity.id > activity_after["id"],
                    ),
                ))
                activity_order = (
                    WorkspaceTurnActivity.created_at.asc(),
                    WorkspaceTurnActivity.sequence.asc(),
                    WorkspaceTurnActivity.id.asc(),
                )
        elif turn_id:
            activity_order = (
                WorkspaceTurnActivity.sequence.asc(),
                WorkspaceTurnActivity.id.asc(),
            )
        else:
            activity_order = (
                WorkspaceTurnActivity.created_at.asc(),
                WorkspaceTurnActivity.sequence.asc(),
                WorkspaceTurnActivity.id.asc(),
            )

        turn_query = self.db.query(WorkspaceTurn).filter_by(workspace_id=workspace_id)
        if turn_id:
            turn_query = turn_query.filter_by(id=turn_id)
        if conversation_id:
            turn_query = turn_query.filter_by(conversation_id=conversation_id)
        turn_after = position["turn"]
        if turn_after:
            turn_query = turn_query.filter(or_(
                WorkspaceTurn.started_at > turn_after["started_at"],
                and_(
                    WorkspaceTurn.started_at == turn_after["started_at"],
                    WorkspaceTurn.id > turn_after["id"],
                ),
            ))

        activity_rows = activity_query.order_by(*activity_order).limit(safe_limit + 1).all()
        turn_rows = turn_query.order_by(
            WorkspaceTurn.started_at.asc(), WorkspaceTurn.id.asc()
        ).limit(safe_limit + 1).all()
        has_more = len(activity_rows) > safe_limit or len(turn_rows) > safe_limit
        activity_rows = activity_rows[:safe_limit]
        turn_rows = turn_rows[:safe_limit]

        if not has_more:
            next_cursor = None
        else:
            last_activity = activity_rows[-1] if activity_rows else None
            last_turn = turn_rows[-1] if turn_rows else None
            activity_position = (
                {
                    "sequence": last_activity.sequence,
                    "id": last_activity.id,
                }
                if last_activity and turn_id
                else {
                    "created_at": last_activity.created_at.isoformat(),
                    "sequence": last_activity.sequence,
                    "id": last_activity.id,
                }
                if last_activity
                else activity_after
            )
            turn_position = (
                {"started_at": last_turn.started_at.isoformat(), "id": last_turn.id}
                if last_turn else turn_after
            )
            next_cursor = self._encode_history_cursor(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                turn_id=turn_id,
                activity=activity_position,
                turn=turn_position,
            )

        return {
            "activity": activity_rows,
            "turns": turn_rows,
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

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
        if row is None:
            row = WorkspaceTurnActivity(
                workspace_id=workspace_id,
                conversation_id=self._conversation_id(workspace_id, conversation_id),
                turn_id=turn_id,
                sequence=self._next_sequence(turn_id),
                step_id=step_id,
                created_at=occurred_at or now,
            )
            self.db.add(row)
        else:
            row.conversation_id = self._conversation_id(workspace_id, conversation_id) or row.conversation_id
        row.event_type = projection["event_type"]
        row.status = projection["status"]
        row.summary = _bounded_text(projection.get("summary"), fallback="Atividade do agente.")
        row.subagent_id = _safe_identifier(subagent_id, limit=_MAX_SUBAGENT_ID_LENGTH)
        row.metadata_json = json.dumps(projection.get("metadata") or {}, ensure_ascii=False, sort_keys=True)
        row.updated_at = now
        self.db.commit()
        self.db.refresh(row)
        return row

    def start_turn(
        self,
        workspace_id: str,
        *,
        conversation_id: Optional[str] = None,
        turn_id: Optional[str] = None,
    ) -> str:
        resolved_conversation_id = self._conversation_id(workspace_id, conversation_id)
        active_query = self.db.query(WorkspaceTurn).filter(
            WorkspaceTurn.workspace_id == workspace_id,
            WorkspaceTurn.outcome_status.in_(("running", "awaiting_input", "waiting_for_input")),
        )
        if resolved_conversation_id is None:
            active_query = active_query.filter(WorkspaceTurn.conversation_id.is_(None))
        else:
            active_query = active_query.filter(
                WorkspaceTurn.conversation_id == resolved_conversation_id
            )
        active_turn = active_query.first()
        if active_turn is not None and turn_id is not None:
            replacement_owner = (
                self.db.query(WorkspaceConversationLease)
                .filter_by(
                    workspace_id=workspace_id,
                    conversation_id=resolved_conversation_id,
                    lease_token=turn_id,
                )
                .filter(WorkspaceConversationLease.expires_at > func.now())
                .with_for_update()
                .first()
            )
            if replacement_owner is not None:
                # A new owner can encounter a turn preserved during a quick
                # restart, before the old lease expired. Recover only this
                # conversation, and only after proving replacement ownership.
                self.reconcile_orphaned_turns(
                    workspace_id=workspace_id,
                    conversation_id=resolved_conversation_id,
                )
                active_turn = active_query.first()
        if active_turn is not None:
            raise ValueError("Esta conversa já possui um turno ativo.")
        resolved_turn_id = turn_id or uuid.uuid4().hex
        self.db.add(
            WorkspaceTurn(
                id=resolved_turn_id,
                workspace_id=workspace_id,
                conversation_id=resolved_conversation_id,
                trajectory_id=resolved_turn_id,
                trajectory_kind="main",
                started_at=datetime.now(timezone.utc),
                outcome_status="running",
            )
        )
        self.db.commit()
        return resolved_turn_id

    def reconcile_orphaned_turns(
        self,
        *,
        workspace_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> int:
        """Close ownerless turns, preserving a live lease in another process."""
        active_statuses = ("running", "awaiting_input", "waiting_for_input")
        live_owner = self.db.query(WorkspaceConversationLease.workspace_id).filter(
            WorkspaceConversationLease.workspace_id == WorkspaceTurn.workspace_id,
            WorkspaceConversationLease.conversation_id == WorkspaceTurn.conversation_id,
            WorkspaceConversationLease.lease_token == func.coalesce(
                WorkspaceTurn.parent_turn_id, WorkspaceTurn.id
            ),
            WorkspaceConversationLease.expires_at > func.now(),
        ).exists()
        query = self.db.query(WorkspaceTurn).filter(
            WorkspaceTurn.outcome_status.in_(active_statuses), ~live_owner
        )
        if workspace_id is not None:
            query = query.filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
        turns = query.with_for_update().all()
        if not turns:
            return 0

        completed_at = datetime.now(timezone.utc)
        turn_ids = [turn.id for turn in turns]
        for turn in turns:
            turn.outcome_status = "failed"
            turn.completed_at = completed_at

        self.db.query(WorkspaceConversationLease).filter(
            WorkspaceConversationLease.lease_token.in_(turn_ids)
        ).delete(synchronize_session=False)
        self.db.commit()
        return len(turns)

    def record_event(
        self,
        workspace_id: str,
        turn_id: str,
        event: AgentEvent,
        *,
        conversation_id: Optional[str] = None,
        subagent_id: Optional[str] = None,
    ) -> WorkspaceTurnActivity:
        target_turn_id = turn_id
        target_subagent_id = subagent_id
        trajectory_id = event_sdk_trajectory_id(event)
        attribution = event_trajectory_attribution(event)
        if trajectory_id is not None:
            trajectory_service = WorkspaceTrajectoryService(self.db)
            target_turn = trajectory_service.turn_for_event(
                workspace_id,
                turn_id,
                event,
                conversation_id=conversation_id,
            )
            target_turn_id = target_turn.id
            if target_turn.id != turn_id:
                target_subagent_id = target_turn.trajectory_id
            if (
                attribution != "verified"
                and target_turn.sdk_trajectory_id == trajectory_id
                and target_turn.trajectory_kind in {"main", "child"}
            ):
                # A repeated id is verified only after an earlier event
                # established the application-owned relation explicitly.
                attribution = "verified"
        projection = project_agent_event(event)
        if attribution:
            metadata = dict(projection.get("metadata") or {})
            metadata["trajectory_attribution"] = attribution
            projection["metadata"] = metadata
        return self._append(
            workspace_id,
            target_turn_id,
            projection,
            conversation_id=conversation_id,
            subagent_id=target_subagent_id,
            occurred_at=event.timestamp,
        )

    def record_steering(
        self,
        workspace_id: str,
        turn_id: str,
        steering_id: str,
        *,
        status: str,
        conversation_id: Optional[str] = None,
    ) -> WorkspaceTurnActivity:
        """Record only application-owned steering identity and delivery state."""
        safe_status = status if status in {"received", "applied", "successor"} else "received"
        safe_id = _safe_identifier(steering_id, limit=160)
        if safe_id is None:
            raise ValueError("steering_id inválido")
        return self._append(
            workspace_id,
            turn_id,
            {
                "step_id": f"steering:{safe_id}:{safe_status}",
                "event_type": "steering",
                "status": safe_status,
                "summary": (
                    "Orientação recebida."
                    if safe_status == "received"
                    else "Orientação aplicada."
                    if safe_status == "applied"
                    else "Orientação reservada para o próximo turno."
                ),
                "metadata": {"steering_id": safe_id},
            },
            conversation_id=conversation_id,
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
        safe_status = status if status in {
            "completed",
            "failed",
            "stopped",
            "cancelled",
            "awaiting_input",
            "waiting_for_input",
        } else "completed"
        # Keep the established persisted compatibility spelling for callers
        # that finish a checkpoint directly. Live controls use
        # mark_awaiting_input and retain the modern in-memory state.
        if safe_status == "awaiting_input" and checkpoint_id is not None:
            safe_status = "waiting_for_input"
        if safe_status in {"awaiting_input", "waiting_for_input"} and not _safe_identifier(
            checkpoint_id, limit=200
        ):
            raise ValueError("checkpoint_id is required for a waiting turn")
        turn = self.db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if turn is not None:
            # An input-required turn remains live until the answer or a
            # cancellation arrives.  Do not make a resumable-looking row
            # appear terminal merely because its current stream iteration
            # yielded a checkpoint.
            turn.completed_at = (
                None
                if safe_status in {"awaiting_input", "waiting_for_input"}
                else datetime.now(timezone.utc)
            )
            turn.outcome_status = safe_status
            if safe_status in {"awaiting_input", "waiting_for_input"}:
                turn.checkpoint_id = _safe_identifier(checkpoint_id, limit=200)
                turn.checkpoint_question = _bounded_text(
                    checkpoint_question,
                    fallback="O agente aguarda uma decisão.",
                )
                turn.checkpoint_options_json = json.dumps(
                    _safe_checkpoint_options(checkpoint_options),
                    ensure_ascii=False,
                )
            turn.conversation_id = self._conversation_id(workspace_id, conversation_id) or turn.conversation_id
            self.db.commit()
            if safe_status not in {"awaiting_input", "waiting_for_input"}:
                WorkspaceTrajectoryService(self.db).finish_children(
                    workspace_id,
                    turn.id,
                    status=safe_status,
                )
        return turn

    def resume_turn(self, workspace_id: str, checkpoint_id: str) -> WorkspaceTurn:
        """Legacy compatibility guard: only a live in-memory controller resumes turns."""
        turn = (
            self.db.query(WorkspaceTurn)
            .filter(
                WorkspaceTurn.workspace_id == workspace_id,
                WorkspaceTurn.outcome_status.in_(("awaiting_input", "waiting_for_input")),
            )
            .first()
        )
        if turn is None or not turn.checkpoint_id:
            raise TurnStateError("O turno não possui um identificador seguro para retomar.")
        raise TurnStateError("O turno não possui um identificador seguro para retomar.")

    def mark_awaiting_input(
        self,
        workspace_id: str,
        turn_id: str,
        *,
        conversation_id: Optional[str] = None,
    ) -> Optional[WorkspaceTurn]:
        """Persist a live checkpoint without closing the turn lifecycle."""
        turn = self.db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if turn is not None and turn.outcome_status == "running":
            turn.outcome_status = "awaiting_input"
            turn.conversation_id = (
                self._conversation_id(workspace_id, conversation_id)
                or turn.conversation_id
            )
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

    def latest_root_turn(
        self,
        workspace_id: str,
        conversation_id: str,
    ) -> Optional[WorkspaceTurn]:
        """Return the latest durable root turn for a conversation."""
        return (
            self.db.query(WorkspaceTurn)
            .filter_by(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                parent_turn_id=None,
            )
            .order_by(WorkspaceTurn.started_at.desc(), WorkspaceTurn.id.desc())
            .first()
        )


def serialize_activity(row: WorkspaceTurnActivity) -> dict[str, Any]:
    """Serialize safe activity with its application-owned row ID.

    The persisted step_id remains an internal correlation key and is not part
    of the public activity contract.
    """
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
    summary = _safe_activity_summary(event_type, status, metadata, row.summary)
    turn = row.turn
    parent_turn_id = _safe_identifier(
        getattr(turn, "parent_turn_id", None), limit=180
    )
    trajectory_kind = (
        getattr(turn, "trajectory_kind", None)
        if getattr(turn, "trajectory_kind", None) in {"main", "child"}
        else None
    )
    trajectory_label = _safe_trajectory_label(getattr(turn, "trajectory_label", None))
    trajectory_attribution = metadata.get("trajectory_attribution")
    if trajectory_attribution not in {"verified", "unverified"}:
        # Rows written before explicit relation signals were required must not
        # be rendered as verified child trajectories during hydration.
        trajectory_attribution = "unverified" if trajectory_kind == "child" else None
    result = {
        "id": row.id,
        "conversation_id": row.conversation_id or getattr(turn, "conversation_id", None),
        "turn_id": row.turn_id,
        "sequence": row.sequence,
        "event_type": event_type,
        "type": event_type,
        "status": status,
        "summary": summary,
        "label": metadata.get("tool_name") or event_type,
        "detail": summary,
        "subagent_id": _safe_identifier(row.subagent_id, limit=_MAX_SUBAGENT_ID_LENGTH),
        "parent_turn_id": parent_turn_id,
        "trajectory_kind": trajectory_kind,
        "trajectory_label": trajectory_label,
        "metadata": metadata,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
    if trajectory_attribution:
        result["trajectory_attribution"] = trajectory_attribution
    return result


def serialize_turn(turn: WorkspaceTurn) -> dict[str, Any]:
    outcome_status = (
        turn.outcome_status
        if isinstance(turn.outcome_status, str)
        and turn.outcome_status in {
            "running",
            "completed",
            "failed",
            "stopped",
            "cancelled",
            "awaiting_input",
            "waiting_for_input",
        }
        else "failed"
    )
    if outcome_status == "awaiting_input":
        outcome_status = "waiting_for_input"
    result = {
        "id": turn.id,
        "conversation_id": turn.conversation_id,
        "started_at": turn.started_at,
        "completed_at": turn.completed_at,
        "execution_ready_at": turn.execution_ready_at,
        "ready_for_next_run": turn.execution_ready_at is not None,
        "outcome_status": outcome_status,
        "parent_turn_id": _safe_identifier(turn.parent_turn_id, limit=180),
        "trajectory_kind": turn.trajectory_kind if turn.trajectory_kind in {"main", "child"} else None,
        "trajectory_label": _safe_trajectory_label(turn.trajectory_label),
    }
    if result["trajectory_kind"] == "child":
        subagent_id = _safe_identifier(turn.trajectory_id, limit=_MAX_SUBAGENT_ID_LENGTH)
        if subagent_id:
            result["subagent_id"] = subagent_id
    if outcome_status == "waiting_for_input":
        checkpoint_id = _safe_identifier(turn.checkpoint_id, limit=200)
        if checkpoint_id:
            result["checkpoint_id"] = checkpoint_id
        if isinstance(turn.checkpoint_question, str) and turn.checkpoint_question.strip():
            result["checkpoint_question"] = _bounded_text(
                turn.checkpoint_question,
                fallback="O agente aguarda uma decisão.",
            )
        try:
            result["checkpoint_options"] = _safe_checkpoint_options(
                json.loads(turn.checkpoint_options_json or "[]")
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            result["checkpoint_options"] = []
    return result
