"""Safety boundary for application-owned Investigation checkpoints.

Checkpoint state is resumability context, not a provider transcript.  Keep the
schema allow-listed and remove sensitive fields/values before persistence or a
public projection, including when reading legacy rows.
"""

from __future__ import annotations

import re
from dataclasses import asdict, is_dataclass
from typing import Any, Mapping, Optional


CHECKPOINT_FIELDS = (
    "current_scope_snapshot_id",
    "current_candidate_ids",
    "scope_changes",
    "progress",
    "decisions",
    "constraints",
    "attempted_paths",
    "open_hypotheses",
    "open_questions",
    "important_source_refs",
    "admitted_evidence_refs",
    "admitted_finding_refs",
    "synthesis_claims",
    "next_steps",
    "limitations",
)

_DROP = object()
_SENSITIVE_PARTS = (
    "api_key",
    "access_token",
    "refresh_token",
    "client_secret",
    "authorization",
    "cookie",
    "credential",
    "password",
    "secret",
    "signature",
    "provider_payload",
    "raw_provider",
    "raw_tool",
    "tool_argument",
    "tool_result",
    "chain_of_thought",
    "hidden_reasoning",
    "raciocinio",
)
_SENSITIVE_COMPACT_PARTS = {
    part.replace("_", "") for part in _SENSITIVE_PARTS if "_" in part
}
_ACRONYM_BOUNDARY = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")
_CAMEL_CASE_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_KEY_SEPARATOR = re.compile(r"[^a-z0-9]+")
_SENSITIVE_VALUE_MARKER = (
    r"(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|"
    r"authorization|password|cookie|credential|secret|signature)"
)
_SENSITIVE_OPAQUE_MARKER = (
    r"(?:provider[_ -]?payload|raw[_ -]?(?:provider|tool)(?:[_ -]?payload)?|"
    r"tool[_ -]?argument|tool[_ -]?result|"
    r"chain[_ -]?of[_ -]?thought|hidden[_ -]?reasoning|raciocinio)"
)
_SENSITIVE_TEXT = re.compile(
    rf"(?i)(?:bearer\s+\S+|"
    rf"(?<![a-z0-9_])['\"]?{_SENSITIVE_OPAQUE_MARKER}['\"]?\s*[:=]\s*"
    rf"(?:\"(?:\\.|[^\"\\\r\n])*\"|'(?:\\.|[^'\\\r\n])*'|"
    rf"\{{[^\r\n]*\}}|\[[^\r\n]*\]|[^;\r\n]+)|"
    rf"(?<![a-z0-9_])['\"]?{_SENSITIVE_VALUE_MARKER}['\"]?\s*[:=]\s*"
    rf"(?:\"(?:\\.|[^\"\\\r\n])*\"|'(?:\\.|[^'\\\r\n])*'|"
    rf"\{{[^\r\n]*\}}|\[[^\r\n]*\]|[^\s,;]+)"
    rf")"
)


def _key(value: Any) -> str:
    text = _ACRONYM_BOUNDARY.sub("_", str(value))
    text = _CAMEL_CASE_BOUNDARY.sub("_", text)
    return _KEY_SEPARATOR.sub("_", text.lower()).strip("_")


def _is_sensitive_field_name(value: Any) -> bool:
    normalized = _key(value)
    if not normalized:
        return False
    bounded = f"_{normalized}_"
    if any(f"_{part}_" in bounded for part in _SENSITIVE_PARTS):
        return True
    return any(token in _SENSITIVE_COMPACT_PARTS for token in normalized.split("_"))


def _safe(value: Any, field_name: Optional[str] = None, *, depth: int = 0) -> Any:
    if depth > 8:
        return _DROP
    if field_name is not None and _is_sensitive_field_name(field_name):
        return _DROP
    if isinstance(value, Mapping):
        projected: dict[str, Any] = {}
        for index, (raw_name, raw_value) in enumerate(value.items()):
            if index >= 256:
                break
            safe_value = _safe(raw_value, str(raw_name), depth=depth + 1)
            if safe_value is not _DROP:
                projected[str(raw_name)] = safe_value
        return projected
    if isinstance(value, (list, tuple)):
        projected = []
        for item in value[:512]:
            safe_value = _safe(item, depth=depth + 1)
            if safe_value is not _DROP:
                projected.append(safe_value)
        return projected
    if isinstance(value, str):
        if value.lstrip().startswith(("{", "[")) and _SENSITIVE_TEXT.search(value):
            return _DROP
        return _SENSITIVE_TEXT.sub("[redigido]", value)[:8_000]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    return str(value)[:8_000]


def safe_checkpoint_state_payload(state: Any) -> dict[str, Any]:
    """Return only bounded, non-sensitive, application-owned checkpoint state."""
    if is_dataclass(state):
        raw = asdict(state)
    elif isinstance(state, Mapping):
        raw = state
    else:
        raw = {}
    allow_listed = {field: raw.get(field) for field in CHECKPOINT_FIELDS}
    projected = _safe(allow_listed)
    return projected if isinstance(projected, dict) else {}


def safe_checkpoint_mission(value: Any) -> str:
    """Bound mission text without letting sensitive content cross the seam."""
    projected = _safe(value)
    return projected if isinstance(projected, str) else "Missão indisponível."
