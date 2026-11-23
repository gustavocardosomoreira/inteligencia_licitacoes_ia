"""Dependency-free Procurement cache codec shared by both runtimes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional


CACHE_VERSION = 1
CACHE_MARKER = "_procurement_cache_version"


def versioned_source_type(kind: str, entity_id: Optional[str] = None) -> str:
    base = f"procurement:v{CACHE_VERSION}:{kind}"
    return f"{base}:{entity_id}" if entity_id else base


def legacy_source_type(kind: str, entity_id: Optional[str] = None) -> Optional[str]:
    if entity_id:
        return None
    return {
        "metadata": "metadata",
        "items": "metadata",
        "contratacao_files": "arquivos",
        "ata_entities": "atas",
        "contrato_entities": "contratos",
    }.get(kind)


def is_empty(data: Any) -> bool:
    return data is None or data == [] or data == {}


def looks_like_files(payload: list[Any]) -> bool:
    keys = {
        "sequencialDocumento",
        "id_documento",
        "id",
        "titulo",
        "url",
        "uri",
        "nomeArquivo",
    }
    return all(isinstance(item, dict) for item in payload) and any(
        keys.intersection(item) for item in payload
    )


def looks_like_entities(payload: list[Any], entity: str) -> bool:
    if not all(isinstance(item, dict) for item in payload):
        return False
    if looks_like_files(payload):
        file_only_keys = {"sequencialDocumento", "id_documento", "nomeArquivo"}
        if any(file_only_keys.intersection(item) for item in payload):
            return False
    keys = (
        {"numeroAtaRegistroPreco", "numeroControlePNCPAta", "sequencialAta", "objeto"}
        if entity == "ata"
        else {"numeroContrato", "numeroControlePNCP", "sequencialContrato", "objeto"}
    )
    return any(keys.intersection(item) for item in payload)


def project_legacy(kind: str, payload: Any) -> Any:
    if kind == "metadata":
        if not isinstance(payload, dict):
            return None
        projected = {k: v for k, v in payload.items() if k not in {"itens", "items"}}
        return projected or None
    if kind == "items":
        if not isinstance(payload, dict):
            return None
        value = payload.get("itens", payload.get("items"))
        return value if isinstance(value, list) and value else None
    if not isinstance(payload, list) or not payload:
        return None
    if kind == "contratacao_files":
        return payload if looks_like_files(payload) else None
    if kind == "ata_entities":
        return payload if looks_like_entities(payload, "ata") else None
    if kind == "contrato_entities":
        return payload if looks_like_entities(payload, "contrato") else None
    return None


def iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def parse_datetime(value: Any) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def encode_payload(
    *,
    state: str,
    data: Any,
    fetched_at: Optional[datetime],
    attempted_at: Optional[datetime],
    error: Optional[str],
) -> str:
    return json.dumps(
        {
            CACHE_MARKER: CACHE_VERSION,
            "state": state,
            "data": data,
            "fetched_at": iso_utc(fetched_at),
            "attempted_at": iso_utc(attempted_at),
            "error": error,
        },
        ensure_ascii=False,
    )


def decode_payload(raw: Any) -> Optional[dict[str, Any]]:
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get(CACHE_MARKER) != CACHE_VERSION:
        return None
    if payload.get("state") not in {"success", "stale", "failed"}:
        return None
    return {
        "state": payload["state"],
        "data": payload.get("data"),
        "fetched_at": parse_datetime(payload.get("fetched_at")),
        "attempted_at": parse_datetime(payload.get("attempted_at")),
        "error": payload.get("error"),
    }
