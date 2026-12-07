"""Dependency-free selection policy for global PNCP hydration.

This module deliberately knows nothing about SQLAlchemy, HTTP, FastAPI or the
Procurement implementation.  It is the deterministic policy seam shared by the
embedded coordinator and the minimal-runtime experiments.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable, Mapping, Sequence


TRACK_RESOURCES: dict[str, tuple[str, ...]] = {
    "metadata": ("metadata", "items", "contratacao_files"),
    "atas": ("ata_entities",),
    "contratos": ("contrato_entities",),
}
TRACK_WEIGHTS = {"metadata": 70, "atas": 15, "contratos": 15}
TRACK_TIE_ORDER = {"metadata": 0, "atas": 1, "contratos": 2}
SATISFIED_STATES = {"fresh", "empty"}
PENDING_STATES = {"unattempted", "stale", "failed"}


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    state: str
    attempted: bool = False


@dataclass(frozen=True, slots=True)
class CandidateSnapshot:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    position: int
    edital_search_summary_complete: bool
    resources: Mapping[str, ResourceSnapshot]


@dataclass(frozen=True, slots=True)
class SelectionDecision:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    track: str
    resources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkspaceSelection:
    decision: SelectionDecision | None
    clear_deferred: frozenset[tuple[str, int, str]]


def choose_weighted_track(
    coverage: Mapping[str, int],
    eligible_tracks: Iterable[str],
) -> str:
    """Choose the largest 70/15/15 deficit with deterministic tie ordering."""
    eligible_set = set(eligible_tracks)
    eligible = [track for track in TRACK_RESOURCES if track in eligible_set]
    if not eligible:
        raise ValueError("at least one hydration track must be eligible")
    total_coverage = sum(int(coverage.get(track, 0)) for track in TRACK_RESOURCES)

    def priority(track: str):
        target_after_next = Fraction(
            TRACK_WEIGHTS[track] * (total_coverage + 1),
            100,
        )
        deficit = target_after_next - int(coverage.get(track, 0))
        return (-deficit, TRACK_TIE_ORDER[track])

    return min(eligible, key=priority)


def select_workspace(
    candidates: Sequence[CandidateSnapshot],
    *,
    deferred: frozenset[tuple[str, int, str]] = frozenset(),
    completed: frozenset[tuple[str, int, str]] = frozenset(),
) -> WorkspaceSelection:
    """Select one work unit while preserving the scheduler's current policy."""
    if not candidates:
        return WorkspaceSelection(None, frozenset())

    clear_deferred: set[tuple[str, int, str]] = set()

    def satisfied(candidate: CandidateSnapshot, resource: str) -> bool:
        snapshot = candidate.resources[resource]
        key = (candidate.workspace_id, candidate.candidate_id, resource)
        rich_edital_metadata = (
            resource == "metadata"
            and candidate.edital_search_summary_complete
            and snapshot.state == "unattempted"
        )
        done = rich_edital_metadata or snapshot.state in SATISFIED_STATES or key in completed
        if done:
            clear_deferred.add(key)
        return done

    metadata_pending: list[tuple[bool, int, int, CandidateSnapshot]] = []
    for candidate in candidates:
        resource = "metadata"
        snapshot = candidate.resources[resource]
        key = (candidate.workspace_id, candidate.candidate_id, resource)
        if satisfied(candidate, resource) or key in deferred:
            continue
        if snapshot.state in PENDING_STATES:
            metadata_pending.append(
                (snapshot.attempted, candidate.position, candidate.candidate_id, candidate)
            )

    if metadata_pending:
        candidate = min(metadata_pending, key=lambda entry: entry[:3])[3]
        return WorkspaceSelection(
            SelectionDecision(
                candidate.workspace_id,
                candidate.candidate_id,
                candidate.numero_controle_pncp,
                "metadata",
                ("metadata",),
            ),
            frozenset(clear_deferred),
        )

    coverage = {track: 0 for track in TRACK_RESOURCES}
    pending: list[
        tuple[str, int, int, CandidateSnapshot, tuple[str, ...], bool]
    ] = []
    for candidate in candidates:
        for track, track_resources in TRACK_RESOURCES.items():
            if all(satisfied(candidate, resource) for resource in track_resources):
                coverage[track] += 1
                continue

            eligible: list[str] = []
            for resource in track_resources:
                snapshot = candidate.resources[resource]
                key = (candidate.workspace_id, candidate.candidate_id, resource)
                if satisfied(candidate, resource) or key in deferred:
                    continue
                if snapshot.state in PENDING_STATES:
                    eligible.append(resource)
            if not eligible:
                continue
            previously_attempted = all(
                candidate.resources[resource].attempted for resource in eligible
            )
            pending.append(
                (
                    track,
                    candidate.position,
                    candidate.candidate_id,
                    candidate,
                    tuple(eligible),
                    previously_attempted,
                )
            )

    if not pending:
        return WorkspaceSelection(None, frozenset(clear_deferred))

    selected_track = choose_weighted_track(
        coverage,
        {entry[0] for entry in pending},
    )
    track, _position, _candidate_id, candidate, resources, _attempted = min(
        (entry for entry in pending if entry[0] == selected_track),
        key=lambda entry: (int(entry[5]), entry[1], entry[2]),
    )
    return WorkspaceSelection(
        SelectionDecision(
            candidate.workspace_id,
            candidate.candidate_id,
            candidate.numero_controle_pncp,
            track,
            resources,
        ),
        frozenset(clear_deferred),
    )
