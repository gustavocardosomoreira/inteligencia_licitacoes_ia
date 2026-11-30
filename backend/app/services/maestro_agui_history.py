"""Completed AG-UI history projected directly from AGY conversation history."""

from __future__ import annotations


class HistoryMismatch(ValueError):
    """The completed history cannot be reconstructed without guessing."""


def project_completed_history(conversation, conversation_id: str) -> dict:
    """Project the public text/reasoning transcript owned by AGY.

    Tool-result cards are live protocol state and are intentionally not
    reconstructed from a second persistence mechanism after reload.
    """
    if getattr(conversation, "is_idle", True) is False:
        raise HistoryMismatch("Conversation is not idle.")
    messages = []
    for ordinal, step in enumerate(conversation.history):
        raw = step.model_dump(mode="json", exclude_defaults=True)
        if raw.get("parent_trajectory_id"):
            continue
        kind, source = raw.get("type"), raw.get("source")
        step_id = raw.get("id") or f"history-{ordinal}"
        if kind == "TEXT_RESPONSE" and (
            source == "USER" or (source == "MODEL" and raw.get("target") == "TARGET_USER")
        ):
            messages.append({
                "id": step_id, "role": "user" if source == "USER" else "assistant",
                "content": raw.get("content", ""),
            })
        elif kind == "THINKING":
            content = raw.get("thinking") or raw.get("thinking_delta") or raw.get("content")
            if content:
                messages.append({
                    "id": step_id, "role": "reasoning", "content": content,
                })
    if len({message["id"] for message in messages}) != len(messages):
        raise HistoryMismatch("Duplicate message identities in completed history.")
    return {"threadId": conversation_id, "messages": messages, "running": False}


def completed_final_answer(conversation, user_message_id: str | None = None) -> str | None:
    """Read the last complete root response within the selected native user turn.

    AGY user-step IDs are durable; legacy application turn IDs and AG-UI run
    IDs have no guaranteed mapping to them.
    """
    if not conversation.is_idle:
        raise HistoryMismatch("Conversation is not idle.")
    root = {}
    for ordinal, step in enumerate(conversation.history):
        if not step.parent_trajectory_id:
            root[step.id or f"history-{ordinal}"] = step
    selected = user_message_id is None
    found = False
    answer = None
    for identity, step in root.items():
        if step.type == "TEXT_RESPONSE" and step.source == "USER":
            if user_message_id is not None and found:
                break
            selected = user_message_id is None or identity == user_message_id
            found = found or selected
            answer = None
        elif (selected and found and step.type == "TEXT_RESPONSE"
              and step.source == "MODEL" and step.target == "TARGET_USER"
              and step.is_complete_response and step.content.strip()):
            answer = step.content
    if user_message_id is not None and not found:
        raise HistoryMismatch("Requested turn has no authoritative AGY user-message identity.")
    return answer
