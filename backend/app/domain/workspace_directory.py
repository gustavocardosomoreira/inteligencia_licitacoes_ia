"""Compact, model-safe Workspace Directory projections.

The directory is deliberately a projection over scalar candidate-card fields.
It does not deserialize ORM JSON columns or call a detail/enrichment service.
Those operations belong behind the explicit Focus Packet seam.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import re
from typing import Any, Iterable, Mapping, Optional


_MISSING = object()
_WHITESPACE = re.compile(r"\s+")
_TRIAGE_STATUSES = ("PENDENTE", "MATCH", "COMPLETO", "PARCIAL", "DISCARD")


def _value(record: Any, *names: str, default: Any = None) -> Any:
    """Read one of *names* without touching known raw/lazy detail fields."""

    for name in names:
        if isinstance(record, Mapping):
            result = record.get(name, _MISSING)
        else:
            try:
                result = getattr(record, name, _MISSING)
            except Exception:
                # A SQLAlchemy deferred/lazy property should not make a
                # compact projection load detail or fail the whole directory.
                result = _MISSING
        if result is not _MISSING and result is not None:
            return result
    return default


def _text(value: Any, *, limit: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    result = _WHITESPACE.sub(" ", str(value)).strip()
    if not result:
        return None
    if limit is not None and len(result) > limit:
        return result[: limit - 1].rstrip() + "…"
    return result


def _json_value(value: Any) -> Any:
    """Convert dates and scalar-like values into JSON-safe values."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    return _text(value, limit=120)


def _integer(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _candidate_id(record: Any) -> str:
    value = _value(record, "candidate_id", "id")
    pncp_id = _text(_value(record, "pncp_id", "numero_controle_pncp"), limit=180)
    if value is not None:
        return str(value)
    if pncp_id:
        # A PNCP identity is stable when the persistence layer has not yet
        # assigned an integer id. Keep the reference syntax unambiguous.
        return f"pncp:{pncp_id}"
    raise ValueError("a directory candidate requires candidate_id or pncp_id")


def _user_disposition(value: Any) -> Optional[str]:
    normalized = _text(value)
    if normalized is None:
        return None
    return {
        "applicable": "prioritized",
        "prioritized": "prioritized",
        "priority": "prioritized",
        "unapplicable": "excluded",
        "excluded": "excluded",
        "neutral": "neutral",
    }.get(normalized.lower(), normalized)


@dataclass(frozen=True)
class DirectoryCard:
    """The scalar, decision-useful representation of one candidate."""

    candidate_id: str
    reference: str
    pncp_id: Optional[str] = None
    title: Optional[str] = None
    object_summary: Optional[str] = None
    organization: Optional[str] = None
    uf: Optional[str] = None
    modality: Optional[str] = None
    publication_date: Optional[Any] = None
    closing_date: Optional[Any] = None
    estimated_value: Optional[float] = None
    homologated_value: Optional[float] = None
    status: Optional[str] = None
    quick_viability: Optional[str] = None
    semantic_triage: Optional[str] = None
    evidence_status: Optional[str] = None
    user_disposition: Optional[str] = None
    analysis_status: Optional[str] = None
    natural_rank: Optional[int] = None
    item_count: Optional[int] = None
    evidence_count: Optional[int] = None
    file_count: Optional[int] = None
    file_size_bytes: Optional[int] = None
    freshness: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a compact JSON-ready card, omitting unavailable fields."""

        payload = asdict(self)
        payload = {key: _json_value(value) for key, value in payload.items()}
        payload["freshness"] = {
            str(key): _json_value(value)
            for key, value in self.freshness.items()
            if value is not None
        }
        return {
            key: value
            for key, value in payload.items()
            if value is not None and value != {} and value != []
        }


@dataclass(frozen=True)
class WorkspaceDirectory:
    """Complete compact candidate awareness supplied to a Maestro turn."""

    candidates: tuple[DirectoryCard, ...]
    statistics: Mapping[str, Any]

    @property
    def total_candidates(self) -> int:
        supplied = self.statistics.get("total_candidates")
        if isinstance(supplied, int) and not isinstance(supplied, bool) and supplied >= 0:
            return supplied
        return len(self.candidates)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "statistics": {
                str(key): _json_value(value) for key, value in self.statistics.items()
            },
        }

    def to_prompt(self) -> str:
        """Serialize the compact projection for model context injection."""

        return json.dumps(self.to_prompt_dict(), ensure_ascii=False, separators=(",", ":"))

    def to_prompt_dict(self) -> dict[str, Any]:
        """Preserve every card while declaring repeated JSON field names once.

        The API/domain projection stays named. Only model context uses rows,
        whose positions are explicitly defined by candidate_columns. Missing
        fields become null; zero and independent decision signals stay intact.
        """
        payload = self.to_dict()
        cards = payload["candidates"]
        columns = list(dict.fromkeys(key for card in cards for key in card))
        return {
            "candidate_columns": columns,
            "candidates": [[card.get(key) for key in columns] for card in cards],
            "statistics": payload["statistics"],
        }

    @property
    def prompt_size_bytes(self) -> int:
        """UTF-8 size of the exact prompt representation supplied to Maestro."""

        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        """Rough capacity signal; not a tokenizer or a harness budget guarantee."""

        return math.ceil(self.prompt_size_bytes / 4)


class WorkspaceDirectoryBuilder:
    """Build a directory without eager metadata, item, or document access."""

    def build(
        self,
        candidates: Iterable[Any],
        statistics: Optional[Mapping[str, Any]] = None,
    ) -> WorkspaceDirectory:
        cards = tuple(self._card(candidate) for candidate in candidates)
        identifiers = [card.candidate_id for card in cards]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("workspace directory candidates require unique stable identifiers")
        # Preserve PNCP's natural rank while making records with no rank stable
        # and deterministic. Python's sort is stable for equal keys.
        cards = tuple(
            sorted(
                cards,
                key=lambda card: (
                    card.natural_rank is None,
                    card.natural_rank if card.natural_rank is not None else 0,
                    card.candidate_id,
                ),
            )
        )
        return WorkspaceDirectory(
            candidates=cards,
            statistics=self._statistics(cards, statistics),
        )

    def _card(self, record: Any) -> DirectoryCard:
        candidate_id = _candidate_id(record)
        triage = _text(_value(record, "semantic_triage"))
        status = _text(_value(record, "status", "situacao"))
        freshness = {
            "metadata": _value(record, "metadata_fetched_at"),
            "files": _value(record, "files_fetched_at", "arquivos_fetched_at"),
            "updated": _value(record, "updated_at"),
        }
        return DirectoryCard(
            candidate_id=candidate_id,
            reference=f"@candidate-{candidate_id}",
            pncp_id=_text(_value(record, "pncp_id", "numero_controle_pncp"), limit=180),
            title=_text(_value(record, "title", "titulo"), limit=180),
            object_summary=_text(
                _value(record, "object_summary", "summary", "description", "descricao"),
                limit=320,
            ),
            organization=_text(
                _value(record, "organization", "orgao_nome", "organization_name"),
                limit=160,
            ),
            uf=_text(_value(record, "uf", "state"), limit=20),
            modality=_text(
                _value(
                    record,
                    "modality",
                    "modalidade",
                    "modalidade_nome",
                    "tipo_instrumento_nome",
                ),
                limit=100,
            ),
            publication_date=_json_value(
                _value(record, "publication_date", "data_publicacao")
            ),
            closing_date=_json_value(
                _value(record, "closing_date", "data_encerramento_proposta")
            ),
            estimated_value=_value(
                record, "estimated_value", "valor_estimado", "valorTotalEstimado"
            ),
            homologated_value=_value(
                record, "homologated_value", "valor_homologado", "valorTotalHomologado"
            ),
            status=status,
            quick_viability=_text(
                _value(record, "quick_viability", "quick_viability_status")
            ),
            semantic_triage=triage,
            evidence_status=_text(
                _value(record, "evidence_status", "evidence_state", "report_eligibility"),
                limit=80,
            ),
            user_disposition=_user_disposition(
                _value(record, "user_disposition")
            ),
            analysis_status=_text(
                _value(record, "analysis_status", "analise_profunda_status"), limit=60
            ),
            natural_rank=_integer(_value(record, "natural_rank", "es_rank")),
            item_count=_integer(
                _value(record, "item_count", "items_count", "itens_count")
            ),
            evidence_count=_integer(
                _value(
                    record,
                    "evidence_count",
                    "evidences_count",
                    "price_observation_count",
                )
            ),
            file_count=_integer(
                _value(record, "file_count", "files_count", "arquivo_count")
            ),
            file_size_bytes=_integer(
                _value(
                    record,
                    "file_size_bytes",
                    "files_size_bytes",
                    "total_file_size_bytes",
                    "arquivos_size_bytes",
                )
            ),
            freshness=freshness,
        )

    @staticmethod
    def _statistics(
        cards: tuple[DirectoryCard, ...], supplied: Optional[Mapping[str, Any]]
    ) -> dict[str, Any]:
        triage_counts = {status: 0 for status in _TRIAGE_STATUSES}
        for card in cards:
            status = card.semantic_triage or "PENDENTE"
            triage_counts[status] = triage_counts.get(status, 0) + 1
        compact = {
            "total_candidates": len(cards),
            "triage_counts": triage_counts,
            "total_items": sum(card.item_count or 0 for card in cards),
            "total_evidence": sum(card.evidence_count or 0 for card in cards),
            "total_files": sum(card.file_count or 0 for card in cards),
            "total_file_size_bytes": sum(card.file_size_bytes or 0 for card in cards),
        }
        if supplied:
            # Statistics supplied by a repository may include counts not
            # derivable from cards; retain only scalar/compact values and never
            # merge candidate payloads into the directory.
            for key, value in supplied.items():
                if key in {"candidates", "items", "metadata", "raw", "documents"}:
                    continue
                if isinstance(value, (str, int, float, bool)) or (
                    isinstance(value, Mapping)
                    and all(isinstance(k, str) and isinstance(v, (str, int, float, bool)) for k, v in value.items())
                ):
                    compact[str(key)] = value
        return compact
