"""Lazy Focus Packet assembly for one Workspace Directory candidate."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import math
from typing import Any, Callable, Mapping, Optional, Sequence

from app.domain.workspace_directory import DirectoryCard, WorkspaceDirectory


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
    "reasoning",
    "document_text",
    "pdf_text",
    "raw_document",
    "raw_metadata",
)
_SENSITIVE_EXACT = {"content", "text", "texto", "raciocinio", "raw"}
_KEY_SEPARATOR = re.compile(r"[^a-z0-9]+")


def _key(value: Any) -> str:
    return _KEY_SEPARATOR.sub("_", str(value).lower()).strip("_")


def _safe(value: Any, field_name: Optional[str] = None) -> Any:
    """Recursively project detail while excluding raw docs and credentials."""

    if field_name is not None:
        normalized = _key(field_name)
        if normalized in _SENSITIVE_EXACT or any(
            part in normalized for part in _SENSITIVE_PARTS
        ):
            return _DROP
    if not isinstance(value, Mapping):
        to_dict = getattr(value, "to_dict", None)
        if callable(to_dict):
            try:
                return _safe(to_dict(), field_name)
            except Exception:
                return _DROP
    if isinstance(value, Mapping):
        result = {}
        for raw_name, raw_value in value.items():
            name = str(raw_name)
            sanitized = _safe(raw_value, name)
            if sanitized is not _DROP:
                result[name] = sanitized
        return result
    if isinstance(value, (list, tuple)):
        result = []
        for item in value:
            sanitized = _safe(item)
            if sanitized is not _DROP:
                result.append(sanitized)
        return result
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    return str(value)


def _safe_section(value: Any) -> Any:
    result = _safe(value)
    return {} if result is _DROP else result


@dataclass(frozen=True)
class FocusPacket:
    """Complete useful detail for one explicitly focused candidate."""

    candidate: Mapping[str, Any]
    metadata: Mapping[str, Any] = field(default_factory=dict)
    items: list[Any] = field(default_factory=list)
    files: list[Any] = field(default_factory=list)
    archive_manifest: Mapping[str, Any] = field(default_factory=dict)
    active_referential_revision: Optional[str] = None
    extractions: list[Any] = field(default_factory=list)
    evidence: list[Any] = field(default_factory=list)
    analyses: list[Any] = field(default_factory=list)
    findings: list[Any] = field(default_factory=list)
    freshness: Mapping[str, Any] = field(default_factory=dict)
    memory: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": dict(self.candidate),
            "metadata": dict(self.metadata),
            "items": list(self.items),
            "files": list(self.files),
            "archive_manifest": dict(self.archive_manifest),
            "active_referential_revision": self.active_referential_revision,
            "extractions": list(self.extractions),
            "evidence": list(self.evidence),
            "analyses": list(self.analyses),
            "findings": list(self.findings),
            "freshness": dict(self.freshness),
            "memory": list(self.memory),
        }

    def to_prompt(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @property
    def prompt_size_bytes(self) -> int:
        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        return math.ceil(self.prompt_size_bytes / 4)


DetailLoader = Callable[[str], Mapping[str, Any]]
ArchiveManifestLoader = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]


class FocusPacketService:
    """Assemble detail only after the caller selects a directory candidate.

    ``detail_loader`` is intentionally injected. The service therefore does
    not know whether detail comes from SQLAlchemy, a cache, or a future API,
    and a directory build cannot accidentally trigger it.
    """

    def __init__(
        self,
        archive_manifest_loader: Optional[ArchiveManifestLoader] = None,
        *,
        cache_enabled: bool = True,
    ) -> None:
        self._archive_manifest_loader = archive_manifest_loader
        self._cache_enabled = cache_enabled
        self._cache: dict[str, FocusPacket] = {}

    @staticmethod
    def resolve_reference(directory: WorkspaceDirectory, reference: str) -> DirectoryCard:
        """Resolve ``@candidate-id`` (and its API-safe equivalent) in a directory."""

        if not isinstance(reference, str):
            raise ValueError("candidate reference must be a string")
        normalized = reference.strip()
        if normalized.startswith("@"):
            normalized = normalized[1:]
        if normalized.startswith("candidate-"):
            normalized = normalized[len("candidate-") :]
        for candidate in directory.candidates:
            if candidate.candidate_id == normalized:
                return candidate
        raise KeyError(f"candidate reference not found: {reference}")

    def resolve(
        self,
        directory: WorkspaceDirectory,
        detail_loader: DetailLoader,
        *,
        at_reference: Optional[str] = None,
        selected_candidate_id: Optional[str] = None,
        autonomous_candidate_id: Optional[str] = None,
    ) -> FocusPacket:
        """Use one packet contract for explicit, UI, and autonomous focus.

        Explicit ``@`` intent is authoritative; selected UI context and then
        autonomous choice are fallback routes when no explicit reference was
        supplied.
        """

        if at_reference is not None:
            candidate = self.resolve_reference(directory, at_reference)
        else:
            selected = selected_candidate_id or autonomous_candidate_id
            if selected is None:
                raise ValueError("focus requires @ reference, UI selection, or autonomous choice")
            candidate = self.resolve_reference(directory, str(selected))
        return self.build(candidate, detail_loader)

    def resolve_at_reference(
        self, directory: WorkspaceDirectory, reference: str, detail_loader: DetailLoader
    ) -> FocusPacket:
        return self.resolve(directory, detail_loader, at_reference=reference)

    def resolve_ui_focus(
        self, directory: WorkspaceDirectory, candidate_id: str, detail_loader: DetailLoader
    ) -> FocusPacket:
        return self.resolve(directory, detail_loader, selected_candidate_id=candidate_id)

    def resolve_autonomous_focus(
        self, directory: WorkspaceDirectory, candidate_id: str, detail_loader: DetailLoader
    ) -> FocusPacket:
        return self.resolve(directory, detail_loader, autonomous_candidate_id=candidate_id)

    def invalidate(self, candidate_id: Optional[str] = None) -> None:
        if candidate_id is None:
            self._cache.clear()
        else:
            self._cache.pop(str(candidate_id), None)

    def build(
        self,
        candidate: DirectoryCard,
        detail_loader: DetailLoader,
    ) -> FocusPacket:
        candidate_id = str(candidate.candidate_id)
        if self._cache_enabled and candidate_id in self._cache:
            return self._cache[candidate_id]
        loaded = detail_loader(candidate_id)
        if not isinstance(loaded, Mapping):
            raise ValueError("focus detail loader must return a mapping")

        detail_candidate = loaded.get("candidate")
        if not isinstance(detail_candidate, Mapping):
            detail_candidate = {}
        detail_id = loaded.get(
            "candidate_id",
            detail_candidate.get("candidate_id", detail_candidate.get("id")),
        )
        if detail_id is not None and str(detail_id) != candidate_id:
            raise ValueError(
                f"focus detail belongs to candidate {detail_id}, expected {candidate_id}"
            )

        candidate_payload = dict(candidate.to_dict())
        candidate_payload.update(detail_candidate)
        archive_manifest = loaded.get("archive_manifest", loaded.get("archive_members", {}))
        if not archive_manifest and self._archive_manifest_loader is not None:
            archive_manifest = self._archive_manifest_loader(candidate_id, loaded)

        active_revision = _active_revision(loaded)
        evidence = _stale_evidence(
            _as_list(loaded.get("evidence", loaded.get("evidencias", []))),
            active_revision,
        )

        # Focus detail is rich enough to include items and cached structured
        # extraction, but still must not replay raw document text or secrets.
        packet = FocusPacket(
            candidate=_safe_section(candidate_payload),
            metadata=_as_mapping(loaded.get("metadata", {})),
            items=_as_list(loaded.get("items", loaded.get("itens", []))),
            files=_file_manifests(
                _as_list(loaded.get("files", loaded.get("arquivos", [])))
            ),
            archive_manifest=_as_mapping(archive_manifest),
            active_referential_revision=active_revision,
            extractions=_as_list(
                loaded.get(
                    "extractions",
                    loaded.get("cached_extractions", loaded.get("extracoes", [])),
                )
            ),
            evidence=evidence,
            analyses=_as_list(loaded.get("analyses", loaded.get("analises", []))),
            findings=_as_list(
                loaded.get(
                    "focused_findings",
                    loaded.get("child_findings", loaded.get("findings", [])),
                )
            ),
            freshness=_as_mapping(loaded.get("freshness", loaded.get("atualizado_em", {}))),
            memory=_as_list(loaded.get("memory", loaded.get("memoria", []))),
        )
        if self._cache_enabled:
            self._cache[candidate_id] = packet
        return packet


def _as_list(value: Any) -> list[Any]:
    sanitized = _safe_section(value)
    if sanitized is None:
        return []
    if isinstance(sanitized, list):
        return sanitized
    return [sanitized]


def _as_mapping(value: Any) -> Mapping[str, Any]:
    sanitized = _safe_section(value)
    return sanitized if isinstance(sanitized, Mapping) else {}


def _active_revision(loaded: Mapping[str, Any]) -> Optional[str]:
    value = loaded.get(
        "active_referential_revision", loaded.get("referential_revision")
    )
    if value is None:
        referential = loaded.get("referential")
        if isinstance(referential, Mapping):
            value = referential.get("revision_id", referential.get("id"))
    if value is None:
        return None
    return str(value)


def _stale_evidence(items: Sequence[Any], active_revision: Optional[str]) -> list[Any]:
    """Mark evidence from a previous referential revision as stale."""

    def mark_item(item: Any) -> Any:
        if not isinstance(item, Mapping):
            return item
        projected = dict(item)
        evidence_revision = projected.get(
            "referential_revision", projected.get("revision_id")
        )
        if (
            active_revision is not None
            and evidence_revision is not None
            and str(evidence_revision) != active_revision
        ):
            projected["freshness"] = "stale"
            projected["stale"] = True

        # Observations carry their revisioned comparability assessments as a
        # nested list. Apply the same freshness contract at both levels so a
        # current observation cannot make an old assessment look current.
        for key in ("assessments", "avaliacoes", "comparability_assessments"):
            if key in projected and isinstance(projected[key], (list, tuple)):
                projected[key] = [mark_item(assessment) for assessment in projected[key]]
        return projected

    result = []
    for item in items:
        result.append(mark_item(item))
    return result


def _file_manifests(items: Sequence[Any]) -> list[Any]:
    """Expose one canonical file-manifest vocabulary while retaining extras."""

    projected: list[Any] = []
    for item in items:
        if not isinstance(item, Mapping):
            projected.append(item)
            continue
        value = dict(item)
        aliases = {
            "name": ("name", "filename", "nome", "nome_arquivo", "titulo"),
            "type": ("type", "file_type", "detected_type", "tipo"),
            "original_size": ("original_size", "size_bytes", "file_size", "tamanho_original"),
            "compressed_size": ("compressed_size", "compressed_bytes", "tamanho_comprimido"),
            "expanded_size": ("expanded_size", "expanded_bytes", "tamanho_expandido"),
            "page_count": ("page_count", "pages", "paginas", "paginas_processadas"),
            "hash": ("hash", "sha256", "checksum"),
            "source": ("source", "origem"),
            "cache_state": ("cache_state", "cache", "estado_cache"),
        }
        for canonical, names in aliases.items():
            if canonical in value and value[canonical] is not None:
                continue
            for name in names:
                if name in value and value[name] is not None:
                    value[canonical] = value[name]
                    break
        projected.append(_safe_section(value))
    return projected
