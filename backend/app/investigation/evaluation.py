"""Offline product-eval guardrails for Investigation synthesis outputs.

The evaluator consumes only application-owned Research Artifact projections and
explicit source references emitted by a Maestro synthesis. Provider-private
transcripts are deliberately outside this contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

from app.domain.evidence_support import semantic_support_error
from app.domain.research_capability import is_benchmarking


class InvestigationEvalFailure(AssertionError):
    """A product-eval invariant failed and the run must be scored as failed."""


@dataclass(frozen=True)
class SynthesisClaim:
    """One established claim plus the admitted sources the Maestro cites for it."""

    text: str
    source_references: tuple[str, ...]
    candidate_id: Optional[int] = None


@dataclass(frozen=True)
class CanonicalNarrativeTrace:
    """Measured offline facts for one canonical Investigation product narrative."""

    name: str
    route: Optional[str] = None
    document_count: int = 0
    child_count: int = 0
    reused_prior_work: bool = False
    checkpoint_successor: bool = False
    conversation_deleted: bool = False
    steering_received: int = 0
    steering_applied: int = 0
    independent_trajectory_count: int = 0
    population_count: int = 0
    batch_coverage_count: int = 0
    selective_deepening_count: int = 0
    old_scope_count: int = 0
    new_scope_count: int = 0
    new_candidates_evaluated_first: int = 0
    old_candidates_reanalyzed: int = 0


_CANONICAL_NARRATIVE_NAMES = (
    "direct_read",
    "deep_multi_document",
    "long_later_follow_up",
    "deletion_restart",
    "steering",
    "independent_verification",
    "batch_before_selective_fan_out",
    "workspace_growth",
)


def evaluate_canonical_narratives(
    traces: Iterable[CanonicalNarrativeTrace],
) -> dict[str, Any]:
    """Score the complete canonical offline narrative gate from measured behavior."""

    by_name: dict[str, CanonicalNarrativeTrace] = {}
    for trace in traces:
        if trace.name in by_name:
            raise InvestigationEvalFailure(f"Duplicate canonical narrative trace: {trace.name}")
        by_name[trace.name] = trace
    missing = [name for name in _CANONICAL_NARRATIVE_NAMES if name not in by_name]
    if missing:
        raise InvestigationEvalFailure(f"Missing canonical narrative trace(s): {missing!r}")

    checks: Mapping[str, tuple[bool, str]] = {
        "direct_read": (
            by_name["direct_read"].route == "direct_read"
            and by_name["direct_read"].document_count >= 1
            and by_name["direct_read"].child_count == 0,
            "direct read must answer a bounded document question without an unnecessary child",
        ),
        "deep_multi_document": (
            by_name["deep_multi_document"].document_count >= 2
            and by_name["deep_multi_document"].child_count >= 1,
            "deep multi-document work must preserve depth through a focused child when needed",
        ),
        "long_later_follow_up": (
            by_name["long_later_follow_up"].reused_prior_work
            or by_name["long_later_follow_up"].checkpoint_successor,
            "long-later follow-up must resume prior work or use an explicit checkpoint successor",
        ),
        "deletion_restart": (
            by_name["deletion_restart"].conversation_deleted
            and by_name["deletion_restart"].checkpoint_successor,
            "conversation deletion/restart must preserve a checkpoint-seeded continuation",
        ),
        "steering": (
            by_name["steering"].steering_received >= 1
            and by_name["steering"].steering_applied >= 1,
            "active-turn steering must be durably received and applied",
        ),
        "independent_verification": (
            by_name["independent_verification"].independent_trajectory_count >= 2,
            "independent verification requires distinguishable trajectories",
        ),
        "batch_before_selective_fan_out": (
            by_name["batch_before_selective_fan_out"].population_count >= 190
            and by_name["batch_before_selective_fan_out"].batch_coverage_count
            == by_name["batch_before_selective_fan_out"].population_count
            and 0 < by_name["batch_before_selective_fan_out"].selective_deepening_count
            < by_name["batch_before_selective_fan_out"].population_count,
            "wide investigation must cover the batch before selectively deepening a bounded subset",
        ),
        "workspace_growth": (
            by_name["workspace_growth"].new_scope_count
            > by_name["workspace_growth"].old_scope_count
            and by_name["workspace_growth"].new_candidates_evaluated_first
            == by_name["workspace_growth"].new_scope_count
            - by_name["workspace_growth"].old_scope_count
            and by_name["workspace_growth"].old_candidates_reanalyzed == 0,
            "Workspace growth must preserve historical scope and assess new candidates first",
        ),
    }
    failed = {name: message for name, (passed, message) in checks.items() if not passed}
    if failed:
        detail = "; ".join(f"{name}: {message}" for name, message in failed.items())
        raise InvestigationEvalFailure(f"Canonical narrative eval failed: {detail}")
    return {
        "scenario_count": len(checks),
        "passed": len(checks),
        "score": 1.0,
        "scenarios": {name: True for name in _CANONICAL_NARRATIVE_NAMES},
    }


def _require_semantic_support(
    claim: SynthesisClaim,
    text: str,
    refs: tuple[str, ...],
    evidence_by_source: dict[str, dict[str, Any]],
) -> None:
    quotes: list[str] = []
    for ref in refs:
        evidence = evidence_by_source[ref]
        verification_state = str(evidence.get("verification_state") or "").strip().lower()
        if verification_state != "verified":
            raise InvestigationEvalFailure(
                f"Admitted evidence {ref!r} must be verified before supporting an established claim"
            )
        quote = str(evidence.get("quote") or evidence.get("evidence_quote") or "").strip()
        if not quote:
            raise InvestigationEvalFailure(
                f"Admitted evidence {ref!r} needs a verified quote before supporting an established claim"
            )
        quotes.append(quote)
    error = semantic_support_error(text, quotes, candidate_id=claim.candidate_id)
    if error:
        raise InvestigationEvalFailure(error)


def _evidence_identity(item: dict[str, Any], ordinal: int) -> str:
    """Prefer an immutable observation/fragment identity over presentation text."""

    for field in ("observation_id", "id", "fragment_id", "record_id"):
        value = str(item.get(field) or "").strip()
        if value:
            return value
    source = str(item.get("source_reference") or "").strip()
    return f"source:{source}:{ordinal}"


def evaluate_maestro_synthesis(
    artifact: dict[str, Any],
    claims: Iterable[SynthesisClaim],
    *,
    require_all_admitted_sources: bool = False,
) -> dict[str, Any]:
    """Validate provenance and return one normalized Maestro-owned eval result.

    Unsupported citations, candidate/source misattribution and fictional
    pre-#100 Benchmarking evidence are hard failures.  This function is
    deterministic and offline so the same artifact can be re-evaluated later.
    """

    admitted = artifact.get("admitted_evidence") or []
    if not isinstance(admitted, list):
        raise InvestigationEvalFailure("Research Artifact admitted_evidence must be a list")

    if is_benchmarking(artifact.get("primary_capability")) and admitted:
        raise InvestigationEvalFailure(
            "Pre-#100 Benchmarking cannot expose canonical admitted evidence or Findings"
        )

    evidence_by_identity: dict[str, dict[str, Any]] = {}
    identities_by_source: dict[str, list[str]] = {}
    for ordinal, item in enumerate(admitted, start=1):
        if not isinstance(item, dict):
            raise InvestigationEvalFailure("Admitted evidence must be normalized objects")
        source = str(item.get("source_reference") or "").strip()
        if not source:
            raise InvestigationEvalFailure("Every admitted evidence record needs a source_reference")
        identity = _evidence_identity(item, ordinal)
        if identity in evidence_by_identity:
            raise InvestigationEvalFailure(f"Duplicate admitted evidence identity: {identity}")
        evidence_by_identity[identity] = item
        identities_by_source.setdefault(source, []).append(identity)

    def resolve_reference(reference: str) -> tuple[str, dict[str, Any]]:
        if reference in evidence_by_identity:
            return reference, evidence_by_identity[reference]
        matches = identities_by_source.get(reference, [])
        if len(matches) != 1:
            if len(matches) > 1:
                raise InvestigationEvalFailure(
                    f"Ambiguous admitted source_reference; use immutable evidence id: {reference}"
                )
            raise InvestigationEvalFailure(
                f"Unsupported or misattributed source reference: {reference}"
            )
        identity = matches[0]
        return identity, evidence_by_identity[identity]

    normalized_claims: list[dict[str, Any]] = []
    cited_sources: set[str] = set()
    cited_identities: set[str] = set()
    for claim in claims:
        text = str(claim.text or "").strip()
        if not text:
            raise InvestigationEvalFailure("Established synthesis claims cannot be empty")
        refs = tuple(dict.fromkeys(str(ref).strip() for ref in claim.source_references if str(ref).strip()))
        if not refs:
            raise InvestigationEvalFailure(f"Unsupported claim without an admitted source: {text}")
        resolved = [resolve_reference(ref) for ref in refs]
        evidence_by_claim_ref = {
            identity: item for identity, item in resolved
        }
        if claim.candidate_id is not None:
            mismatched = [
                identity
                for identity, item in resolved
                if item.get("candidate_id") != claim.candidate_id
            ]
            if mismatched:
                raise InvestigationEvalFailure(
                    f"Candidate/source attribution mismatch {mismatched!r} for candidate "
                    f"{claim.candidate_id}"
                )
        identities = tuple(identity for identity, _item in resolved)
        _require_semantic_support(claim, text, identities, evidence_by_claim_ref)
        cited_identities.update(identities)
        cited_sources.update(
            str(item.get("source_reference") or "").strip()
            for _identity, item in resolved
        )
        normalized_claims.append(
            {
                "text": text,
                "candidate_id": claim.candidate_id,
                "source_references": [
                    str(item.get("source_reference") or "").strip()
                    for _identity, item in resolved
                ],
                "evidence_ids": list(identities),
            }
        )

    admitted_identities = set(evidence_by_identity)
    if require_all_admitted_sources and cited_identities != admitted_identities:
        uncited = sorted(admitted_identities - cited_identities)
        extra = sorted(cited_identities - admitted_identities)
        raise InvestigationEvalFailure(
            f"Synthetic conclusion provenance is incomplete (uncited={uncited}, extra={extra})"
        )

    return {
        "synthesis_owner": "maestro",
        "investigation_id": artifact.get("investigation_id"),
        "scope_snapshot_id": artifact.get("selected_scope_id"),
        "referential_revision": artifact.get("referential_revision"),
        "claims": normalized_claims,
        "source_references": sorted(cited_sources),
        "limitations": list(artifact.get("limitations") or []),
        "open_questions": list(artifact.get("open_questions") or []),
    }


__all__ = [
    "CanonicalNarrativeTrace",
    "InvestigationEvalFailure",
    "SynthesisClaim",
    "evaluate_canonical_narratives",
    "evaluate_maestro_synthesis",
]
