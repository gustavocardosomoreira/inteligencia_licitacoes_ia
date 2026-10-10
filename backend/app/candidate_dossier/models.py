"""Typed internal and caller-facing Candidate Dossier projections."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import math
import re
from typing import Any, Mapping, Optional


class SectionState(str, Enum):
    FRESH = "fresh"
    PARTIAL = "partial"
    STALE = "stale"
    EMPTY = "empty"
    FAILED = "failed"
    DEFERRED = "deferred"
    NOT_AVAILABLE = "not_available"


@dataclass(frozen=True)
class DossierSection:
    state: SectionState
    value: Any
    freshness: Any = None
    provenance: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    total_count: Optional[int] = None
    omitted_count: int = 0
    truncated: bool = False

    def status(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"state": self.state.value}
        if self.freshness is not None:
            payload["freshness"] = _safe(self.freshness)
        if self.provenance:
            payload["provenance"] = _safe(dict(self.provenance))
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        if self.errors:
            payload["errors"] = list(self.errors)
        if self.total_count is not None:
            payload["total_count"] = self.total_count
        if self.omitted_count:
            payload["omitted_count"] = self.omitted_count
        if self.truncated:
            payload["truncated"] = True
        return payload


@dataclass(frozen=True)
class CandidateDossier:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    active_capability: str
    active_referential_revision: Optional[str]
    assembled_at: str
    overall_state: str
    candidate: DossierSection
    metadata: DossierSection
    items: DossierSection
    discovery: DossierSection
    atas: DossierSection
    contratos: DossierSection
    files: DossierSection
    archives: DossierSection
    referential: DossierSection
    decisions: DossierSection
    extractions: DossierSection
    evidence: DossierSection
    analyses: DossierSection
    findings: DossierSection
    memory: DossierSection

    @property
    def sections(self) -> dict[str, DossierSection]:
        return {
            "candidate": self.candidate,
            "metadata": self.metadata,
            "items": self.items,
            "discovery": self.discovery,
            "atas": self.atas,
            "contratos": self.contratos,
            "files": self.files,
            "archives": self.archives,
            "referential": self.referential,
            "decisions": self.decisions,
            "extractions": self.extractions,
            "evidence": self.evidence,
            "analyses": self.analyses,
            "findings": self.findings,
            "memory": self.memory,
        }


@dataclass(frozen=True)
class ArchiveManifestQuery:
    archive_id: Optional[str] = None
    path: Optional[str] = None
    name: Optional[str] = None
    detected_type: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None
    limit: int = 50
    cursor: Optional[str] = None

    def __post_init__(self) -> None:
        if self.limit < 1 or self.limit > 100:
            raise ValueError("archive manifest limit must be between 1 and 100")
        if self.cursor is not None:
            try:
                if int(self.cursor) < 0:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValueError("archive manifest cursor must be a non-negative offset") from exc


@dataclass(frozen=True)
class ArchiveManifestPage:
    members: list[dict[str, Any]]
    total_count: int
    matched_count: int
    included_count: int
    omitted_count: int
    page: int
    next_cursor: Optional[str]
    status: str
    truncated: bool
    summaries: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "members": self.members,
            "total_count": self.total_count,
            "matched_count": self.matched_count,
            "included_count": self.included_count,
            "omitted_count": self.omitted_count,
            "page": self.page,
            "next_cursor": self.next_cursor,
            "status": self.status,
            "truncated": self.truncated,
            "summaries": self.summaries,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class FocusPacket:
    candidate: Mapping[str, Any]
    metadata: Mapping[str, Any] = field(default_factory=dict)
    items: list[Any] = field(default_factory=list)
    discovery: list[Any] = field(default_factory=list)
    atas: list[Any] = field(default_factory=list)
    contratos: list[Any] = field(default_factory=list)
    files: list[Any] = field(default_factory=list)
    archive_manifest: Mapping[str, Any] = field(default_factory=dict)
    active_referential_revision: Optional[str] = None
    extractions: list[Any] = field(default_factory=list)
    evidence: list[Any] = field(default_factory=list)
    analyses: list[Any] = field(default_factory=list)
    findings: list[Any] = field(default_factory=list)
    freshness: Mapping[str, Any] = field(default_factory=dict)
    memory: list[Any] = field(default_factory=list)
    active_capability: Optional[str] = None
    referential: Mapping[str, Any] = field(default_factory=dict)
    decisions: Mapping[str, Any] = field(default_factory=dict)
    sections: Mapping[str, Any] = field(default_factory=dict)
    overall_state: str = "fresh"
    omissions: Mapping[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": dict(self.candidate),
            "metadata": dict(self.metadata),
            "items": list(self.items),
            "discovery": list(self.discovery),
            "atas": list(self.atas),
            "contratos": list(self.contratos),
            "files": list(self.files),
            "archive_manifest": dict(self.archive_manifest),
            "active_referential_revision": self.active_referential_revision,
            "extractions": list(self.extractions),
            "evidence": list(self.evidence),
            "analyses": list(self.analyses),
            "findings": list(self.findings),
            "freshness": dict(self.freshness),
            "memory": list(self.memory),
            "active_capability": self.active_capability,
            "referential": dict(self.referential),
            "decisions": dict(self.decisions),
            "sections": dict(self.sections),
            "overall_state": self.overall_state,
            "omissions": dict(self.omissions),
        }

    def to_prompt(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"), default=str)

    @property
    def prompt_size_bytes(self) -> int:
        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        return math.ceil(self.prompt_size_bytes / 4)


def normalize_focus_packet(value: Any) -> Optional[dict[str, Any]]:
    """Return one canonical Focus Packet payload from supported projections."""
    if value is None:
        return None
    packet = getattr(value, "focus_packet", None)
    if packet is None and isinstance(value, Mapping):
        packet = value.get("focus_packet")
        if packet is None and "candidate" in value:
            packet = value
    if packet is None and isinstance(value, FocusPacket):
        packet = value
    if packet is not None and hasattr(packet, "to_dict"):
        packet = packet.to_dict()
    return dict(packet) if isinstance(packet, Mapping) else None


def focus_packet_candidate_id(value: Any) -> Optional[int]:
    payload = normalize_focus_packet(value)
    candidate = payload.get("candidate") if payload is not None else None
    if not isinstance(candidate, Mapping) or candidate.get("id") is None:
        return None
    try:
        return int(candidate["id"])
    except (TypeError, ValueError):
        return None


def focus_packet_evidence_refs(
    value: Any,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Project canonical source and admitted-evidence identities from a packet."""
    payload = normalize_focus_packet(value) or {}
    evidence = payload.get("evidence", [])
    source_refs = tuple(
        dict.fromkeys(
            str(item.get("source_identity"))
            for item in evidence
            if isinstance(item, Mapping) and item.get("source_identity")
        )
    )
    admitted_refs = tuple(
        dict.fromkeys(
            str(
                item.get("observation_id")
                or item.get("finding_id")
                or item.get("id")
            )
            for item in evidence
            if isinstance(item, Mapping)
            and (
                item.get("observation_id")
                or item.get("finding_id")
                or item.get("id")
            )
        )
    )
    return source_refs, admitted_refs


@dataclass(frozen=True)
class CandidateDetailProjection:
    candidate: Mapping[str, Any]
    metadata: Mapping[str, Any]
    items: list[Any]
    discovery: list[Any]
    atas: list[Any]
    contratos: list[Any]
    arquivos: list[dict[str, Any]]
    active_referential_revision: Optional[str]
    active_capability: str
    referential: Mapping[str, Any]
    decisions: Mapping[str, Any]
    extractions: list[Any]
    evidence: list[dict[str, Any]]
    analyses: list[Any]
    findings: list[dict[str, Any]]
    memory: list[dict[str, Any]]
    archive_manifest: Mapping[str, Any]
    freshness: Mapping[str, Any]
    sections: Mapping[str, Any]
    overall_state: str
    omissions: Mapping[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": dict(self.candidate),
            "metadata": dict(self.metadata),
            "items": list(self.items),
            "discovery": list(self.discovery),
            "atas": list(self.atas),
            "contratos": list(self.contratos),
            "arquivos": list(self.arquivos),
            "active_referential_revision": self.active_referential_revision,
            "active_capability": self.active_capability,
            "referential": dict(self.referential),
            "decisions": dict(self.decisions),
            "extractions": list(self.extractions),
            "evidence": list(self.evidence),
            "analyses": list(self.analyses),
            "findings": list(self.findings),
            "memory": list(self.memory),
            "archive_manifest": dict(self.archive_manifest),
            "freshness": dict(self.freshness),
            "sections": dict(self.sections),
            "overall_state": self.overall_state,
            "omissions": dict(self.omissions),
        }


_DROP = object()
_SENSITIVE_PARTS = (
    "api_key",
    "access_token",
    "authorization",
    "cookie",
    "credential",
    "password",
    "secret",
    "provider_payload",
    "raw_tool",
    "tool_argument",
    "tool_result",
    "chain_of_thought",
    "hidden_reasoning",
    "raciocinio",
    "document_text",
    "pdf_text",
    "raw_document",
    "raw_metadata",
    "hitl",
    "learning_proposal",
    "duvidas_pendentes",
)
_SENSITIVE_EXACT = {"content", "text", "texto", "raw"}
_KEY_SEPARATOR = re.compile(r"[^a-z0-9]+")


def _key(value: Any) -> str:
    return _KEY_SEPARATOR.sub("_", str(value).lower()).strip("_")


def _safe(value: Any, field_name: Optional[str] = None, *, depth: int = 0) -> Any:
    """Bound arbitrary persisted/provider values before a projection crosses the seam."""
    if depth > 8:
        return _DROP
    if field_name is not None:
        normalized = _key(field_name)
        if normalized in _SENSITIVE_EXACT or any(part in normalized for part in _SENSITIVE_PARTS):
            return _DROP
    if isinstance(value, Mapping):
        projected: dict[str, Any] = {}
        for index, (raw_name, raw_value) in enumerate(value.items()):
            if index >= 256:
                break
            name = str(raw_name)
            safe_value = _safe(raw_value, name, depth=depth + 1)
            if safe_value is not _DROP:
                projected[name] = safe_value
        return projected
    if isinstance(value, (list, tuple)):
        projected = []
        for item in value[:512]:
            safe_value = _safe(item, depth=depth + 1)
            if safe_value is not _DROP:
                projected.append(safe_value)
        return projected
    if isinstance(value, str):
        return value[:8_000]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    return str(value)[:8_000]


def safe_mapping(value: Any) -> dict[str, Any]:
    projected = _safe(value)
    return projected if isinstance(projected, dict) else {}


def safe_list(value: Any) -> list[Any]:
    projected = _safe(value)
    if isinstance(projected, list):
        return projected
    if projected is _DROP or projected is None:
        return []
    return [projected]
