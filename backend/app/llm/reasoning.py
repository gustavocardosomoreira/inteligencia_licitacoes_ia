"""Provider-neutral helpers for reasoning transport.

Structured provider payloads stay inside the inference layer.  Only text and
summary blocks explicitly marked as displayable are flattened for UI-facing
reasoning streams.
"""

from __future__ import annotations

from typing import Any


def read_field(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def displayable_reasoning_parts(value: Any) -> list[str]:
    """Return visible reasoning strings without exposing private detail blocks."""
    parts: list[str] = []

    for name in ("reasoning_content", "reasoning", "thinking"):
        text = read_field(value, name)
        if isinstance(text, str) and text.strip() and text not in parts:
            parts.append(text)

    details = read_field(value, "reasoning_details")
    if not isinstance(details, (list, tuple)):
        return parts

    for detail in details:
        detail_type = read_field(detail, "type", "")
        if detail_type == "reasoning.text":
            text = read_field(detail, "text")
        elif detail_type == "reasoning.summary":
            text = read_field(detail, "summary") or read_field(detail, "text")
        else:
            continue
        if isinstance(text, str) and text.strip() and text not in parts:
            parts.append(text)
    return parts
