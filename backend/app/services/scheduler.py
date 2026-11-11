"""Event-driven PNCP hydration coordinator (ADR-003 / issue #170)."""

import logging
import threading
import uuid
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from types import SimpleNamespace
from typing import Iterable, List, Mapping, Optional, Sequence

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ResourceKind,
    ResourceState,
    get_procurement_acquisition,
)
from app.workspace_core import (
    AuthorizationPolicy,
    BackgroundCases,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    WorkspaceCoreService,
)

logger = logging.getLogger(__name__)


class HydrationLifecycle(str, Enum):
    DRAINING = "draining"
    IDLE_COMPLETE = "idle_complete"
    IDLE_DEFERRED = "idle_deferred"


class HydrationWakeStatus(str, Enum):
    STARTED = "started"
    ALREADY_RUNNING = "already_running"
    IDLE = "idle"


@dataclass(frozen=True)
class HydrationSnapshot:
    state: HydrationLifecycle
    session_id: Optional[str]


@dataclass(frozen=True)
class HydrationWakeAcknowledgement:
    status: HydrationWakeStatus
    state: HydrationLifecycle
    session_id: Optional[str]


@dataclass(frozen=True)
class _WorkItem:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    track: str
    resources: tuple[ResourceKind, ...]
    focused_priority: bool = False


_TRACK_RESOURCES: dict[str, tuple[ResourceKind, ...]] = {
    "metadata": (
        ResourceKind.METADATA,
        ResourceKind.ITEMS,
        ResourceKind.CONTRATACAO_FILES,
    ),
    "atas": (ResourceKind.ATA_ENTITIES,),
    "contratos": (ResourceKind.CONTRATO_ENTITIES,),
}
_TRACK_WEIGHTS = {"metadata": 70, "atas": 15, "contratos": 15}
_TRACK_TIE_ORDER = {"metadata": 0, "atas": 1, "contratos": 2}
_SATISFIED_STATES = {ResourceState.FRESH, ResourceState.EMPTY}


def choose_weighted_track(
    coverage: Mapping[str, int],
    eligible_tracks: Iterable[str],
) -> str:
    """Choose the largest 70/15/15 deficit with a stable metadata/ata/contrato tie order."""
    eligible_set = set(eligible_tracks)
    eligible = [track for track in _TRACK_RESOURCES if track in eligible_set]
    if not eligible:
        raise ValueError("at least one hydration track must be eligible")
    total_coverage = sum(int(coverage.get(track, 0)) for track in _TRACK_RESOURCES)

    def priority(track: str):
        target_after_next = Fraction(
            _TRACK_WEIGHTS[track] * (total_coverage + 1),
            100,
        )
        deficit = target_after_next - int(coverage.get(track, 0))
        return (-deficit, _TRACK_TIE_ORDER[track])

    return min(eligible, key=priority)


class HydrationCoordinator:
    """Event-driven coordinator that drains reconstructible PNCP hydration work."""

    def __init__(
        self,
        procurement_acquisition: Optional[ProcurementAcquisition] = None,
        *,
        sleep_fn=None,
        session_factory=SessionLocal,
        authorization_policy: Optional[AuthorizationPolicy] = None,
    ):
        self._active_workspace_id: Optional[str] = None
        self._focused_candidate: Optional[tuple[str, int]] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._state = HydrationLifecycle.IDLE_COMPLETE
        self._session_id: Optional[str] = None
        self._wake_generation = 0
        self._idle_event = threading.Event()
        self._idle_event.set()
        self._stop_event = threading.Event()
        self._deferred_resources: set[tuple[str, int, ResourceKind]] = set()
        self._completed_resources: set[tuple[str, int, ResourceKind]] = set()
        self._yielded_focused_candidates: set[tuple[str, int]] = set()
        self._procurement = procurement_acquisition or get_procurement_acquisition()
        self._sleep = sleep_fn
        self._session_factory = session_factory
        self._authorization_policy = (
            authorization_policy or PermitAllAuthorizationPolicy()
        )
        self._background_cases = BackgroundCases(
            WorkspaceCoreService(), self._authorization_policy
        )

        # Rate limiting constants (3-stage delays)
        self.DELAY_STAGE1 = 0.3   # 300ms for top 5
        self.DELAY_STAGE2 = 5.0   # 5s for #6-30
        self.DELAY_STAGE3 = 10.0  # 10s for #31+
        self.FAST_N = 5
        self.SLOW_N = 30

    def set_active_workspace_id(self, workspace_id: Optional[str]):
        """Thread-safe setter for the active workspace."""
        with self._lock:
            self._active_workspace_id = workspace_id

    def get_active_workspace_id(self) -> Optional[str]:
        """Thread-safe getter for the active workspace."""
        with self._lock:
            return self._active_workspace_id

    def focus_candidate(self, workspace_id: str, candidate_id: int) -> None:
        """Prefer one visible candidate without starting a new drain session."""
        with self._lock:
            self._active_workspace_id = workspace_id
            self._focused_candidate = (workspace_id, int(candidate_id))
            self._wake_generation += 1

    def clear_candidate_focus(self, workspace_id: str, candidate_id: int) -> bool:
        """Clear focus only when the closing card still owns it."""
        with self._lock:
            expected = (workspace_id, int(candidate_id))
            if self._focused_candidate != expected:
                return False
            self._focused_candidate = None
            self._wake_generation += 1
            return True

    def _active_scope(self) -> tuple[Optional[str], Optional[tuple[str, int]]]:
        with self._lock:
            return self._active_workspace_id, self._focused_candidate

    def snapshot(self) -> HydrationSnapshot:
        with self._lock:
            return HydrationSnapshot(self._state, self._session_id)

    def wake(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
    ) -> HydrationWakeAcknowledgement:
        """Wake one reconstructible drain session, reusing an active worker."""
        del reason  # retained for the public seam/correlation added by #171
        with self._lock:
            if active_workspace_id is not None:
                self._active_workspace_id = active_workspace_id
            self._wake_generation += 1
            if self._state is HydrationLifecycle.DRAINING:
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.ALREADY_RUNNING,
                    self._state,
                    self._session_id,
                )

            self._state = HydrationLifecycle.DRAINING
            self._session_id = uuid.uuid4().hex
            self._deferred_resources.clear()
            self._completed_resources.clear()
            self._yielded_focused_candidates.clear()
            self._idle_event.clear()
            self._stop_event.clear()

        while True:
            with self._lock:
                observed_generation = self._wake_generation

            try:
                has_work = self._has_immediately_eligible_work()
            except Exception:
                logger.exception("Failed to inspect hydration backlog before wake")
                has_work = True

            with self._lock:
                if not has_work and observed_generation != self._wake_generation:
                    continue

                if has_work:
                    try:
                        worker = threading.Thread(
                            target=self._drain_loop,
                            daemon=True,
                            name="metadata-hydration-drain",
                        )
                        self._thread = worker
                        worker.start()
                    except Exception:
                        self._thread = None
                        self._state = HydrationLifecycle.IDLE_DEFERRED
                        self._idle_event.set()
                        logger.exception("Failed to start hydration drain worker")
                        raise
                    return HydrationWakeAcknowledgement(
                        HydrationWakeStatus.STARTED,
                        self._state,
                        self._session_id,
                    )

                self._state = HydrationLifecycle.IDLE_COMPLETE
                self._thread = None
                self._idle_event.set()
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.IDLE,
                    self._state,
                    self._session_id,
                )

    def wait_for_idle(self, timeout: Optional[float] = None) -> bool:
        """Wait on the lifecycle transition without polling or sleeping."""
        return self._idle_event.wait(timeout)

    def _drain_loop(self) -> None:
        """Drain reconstructible work until the current wake generation is empty."""
        completed_units = 0
        current_worker = threading.current_thread()
        try:
            while not self._stop_event.is_set():
                with self._lock:
                    observed_generation = self._wake_generation

                db = self._session_factory()
                try:
                    work = self._next_work_item(db)
                finally:
                    db.close()

                if work is not None:
                    self._execute_work_item(work)
                    self._wait_between_units(completed_units)
                    completed_units += 1
                    continue

                with self._lock:
                    if observed_generation != self._wake_generation:
                        continue
                    self._state = (
                        HydrationLifecycle.IDLE_DEFERRED
                        if self._deferred_resources
                        else HydrationLifecycle.IDLE_COMPLETE
                    )
                    self._thread = None
                    self._idle_event.set()
                    return
        except Exception:
            logger.exception("Hydration drain worker failed")
        finally:
            with self._lock:
                if self._thread is current_worker:
                    if self._state is HydrationLifecycle.DRAINING:
                        self._state = HydrationLifecycle.IDLE_DEFERRED
                    self._thread = None
                    self._idle_event.set()

    def _has_immediately_eligible_work(self) -> bool:
        db = self._session_factory()
        try:
            return self._next_work_item(db) is not None
        finally:
            db.close()

    def start(self):
        """Compatibility startup seam: one natural wake, never a polling daemon."""
        return self.wake(reason="startup")

    def stop(self):
        """Stop an active drain; idle coordinators own no background worker."""
        with self._lock:
            self._stop_event.set()
            worker = self._thread
        if worker:
            worker.join(timeout=5)
        logger.info("HydrationCoordinator stopped.")

    def _wait_between_units(self, index: int) -> None:
        delay = self._get_delay(index)
        if self._sleep is not None:
            self._sleep(delay)
            return
        self._stop_event.wait(delay)

    def _get_delay(self, index: int) -> float:
        """Return the delay for a given candidate index (3-stage)."""
        if index < self.FAST_N:
            return self.DELAY_STAGE1
        elif index < self.SLOW_N:
            return self.DELAY_STAGE2
        else:
            return self.DELAY_STAGE3

    def _next_work_item(self, db: Session) -> Optional[_WorkItem]:
        """Reconstruct and choose one unit from canonical candidate/cache state."""
        active_id, focused_candidate = self._active_scope()
        if active_id is not None:
            active_candidates = self._get_candidates_needing_enrichment(db, active_id)
            if (
                focused_candidate is not None
                and focused_candidate[0] == active_id
                and focused_candidate not in self._yielded_focused_candidates
            ):
                focused_id = focused_candidate[1]
                focused_rows = [
                    candidate
                    for candidate in active_candidates
                    if candidate.id == focused_id
                ]
                selected = self._select_for_workspace(db, focused_rows)
                if selected is not None:
                    return replace(selected, focused_priority=True)
            selected = self._select_for_workspace(db, active_candidates)
            if selected is not None:
                return selected

        global_candidates = self._get_global_candidates(db)
        if active_id is not None:
            global_candidates = [
                candidate
                for candidate in global_candidates
                if candidate.workspace_id != active_id
            ]

        current_workspace: Optional[str] = None
        group: list[SimpleNamespace] = []
        for candidate in global_candidates:
            if current_workspace is None:
                current_workspace = candidate.workspace_id
            if candidate.workspace_id != current_workspace:
                selected = self._select_for_workspace(db, group)
                if selected is not None:
                    return selected
                group = []
                current_workspace = candidate.workspace_id
            group.append(candidate)
        return self._select_for_workspace(db, group) if group else None

    def _satisfied_in_session(self, candidate, resource, result) -> bool:
        if (
            resource is ResourceKind.METADATA
            and getattr(candidate, "edital_search_summary_complete", False)
            and result.state is ResourceState.UNATTEMPTED
        ):
            # Current Editais search hits already establish the base summary
            # used by the browser/navigation path. Keep detail resources eager,
            # but avoid a redundant first metadata request for that candidate.
            return True
        return result.state in _SATISFIED_STATES or (
            candidate.workspace_id, candidate.id, resource
        ) in self._completed_resources

    def _select_for_workspace(
        self,
        db: Session,
        candidates: Sequence[SimpleNamespace],
    ) -> Optional[_WorkItem]:
        if not candidates:
            return None

        coverage = {track: 0 for track in _TRACK_RESOURCES}
        pending: list[tuple[str, int, SimpleNamespace, tuple[ResourceKind, ...], bool]] = []
        all_resources = tuple(
            resource
            for track_resources in _TRACK_RESOURCES.values()
            for resource in track_resources
        )
        snapshots: list[tuple[int, SimpleNamespace, object]] = []

        for position, candidate in enumerate(candidates):
            local = self._procurement.local_state(
                db,
                candidate.numero_controle_pncp,
                all_resources,
            )
            snapshots.append((position, candidate, local))

        metadata_pending: list[tuple[bool, int, SimpleNamespace]] = []
        for position, candidate, local in snapshots:
            result = local.get(ResourceKind.METADATA)
            deferred_key = (
                candidate.workspace_id,
                candidate.id,
                ResourceKind.METADATA,
            )
            if self._satisfied_in_session(candidate, ResourceKind.METADATA, result):
                self._deferred_resources.discard(deferred_key)
                continue
            if deferred_key in self._deferred_resources:
                continue
            if result.state in {
                ResourceState.UNATTEMPTED,
                ResourceState.STALE,
                ResourceState.FAILED,
            }:
                metadata_pending.append(
                    (result.attempted_at is not None, position, candidate)
                )

        if metadata_pending:
            _attempted, _position, candidate = min(
                metadata_pending,
                key=lambda entry: (int(entry[0]), entry[1], entry[2].id),
            )
            return _WorkItem(
                workspace_id=candidate.workspace_id,
                candidate_id=candidate.id,
                numero_controle_pncp=candidate.numero_controle_pncp,
                track="metadata",
                resources=(ResourceKind.METADATA,),
            )

        for position, candidate, local in snapshots:
            for track, track_resources in _TRACK_RESOURCES.items():
                results = [local.get(resource) for resource in track_resources]
                if all(self._satisfied_in_session(candidate, resource, result)
                       for resource, result in zip(track_resources, results)):
                    coverage[track] += 1
                    for resource in track_resources:
                        self._deferred_resources.discard(
                            (candidate.workspace_id, candidate.id, resource)
                        )
                    continue

                eligible: list[ResourceKind] = []
                for resource, result in zip(track_resources, results):
                    deferred_key = (candidate.workspace_id, candidate.id, resource)
                    if self._satisfied_in_session(candidate, resource, result):
                        self._deferred_resources.discard(deferred_key)
                        continue
                    if deferred_key in self._deferred_resources:
                        continue
                    if result.state in {
                        ResourceState.UNATTEMPTED,
                        ResourceState.STALE,
                        ResourceState.FAILED,
                    }:
                        eligible.append(resource)
                if not eligible:
                    continue

                previously_attempted = all(
                    local.get(resource).attempted_at is not None
                    for resource in eligible
                )
                pending.append(
                    (
                        track,
                        position,
                        candidate,
                        tuple(eligible),
                        previously_attempted,
                    )
                )

        if not pending:
            return None

        selected_track = choose_weighted_track(
            coverage,
            {entry[0] for entry in pending},
        )
        track, _position, candidate, resources, _attempted = min(
            (entry for entry in pending if entry[0] == selected_track),
            key=lambda entry: (int(entry[4]), entry[1], entry[2].id),
        )
        return _WorkItem(
            workspace_id=candidate.workspace_id,
            candidate_id=candidate.id,
            numero_controle_pncp=candidate.numero_controle_pncp,
            track=track,
            resources=resources,
        )

    def _get_global_candidates(self, db: Session) -> List[SimpleNamespace]:
        global_context = ExecutionContext.system(
            None,
            subject="metadata-scheduler",
            origin=ExecutionOrigin.SCHEDULER,
        )
        rows = self._background_cases.list_candidates(db, global_context, None)
        return [SimpleNamespace(**row) for row in rows]

    def _execute_work_item(self, work: _WorkItem) -> None:
        db = self._session_factory()
        try:
            context = ExecutionContext.system(
                work.workspace_id,
                subject="metadata-scheduler",
                origin=ExecutionOrigin.SCHEDULER,
            )
            scoped_candidate = self._background_cases.candidate(
                db,
                context,
                work.workspace_id,
                work.candidate_id,
            )
            if scoped_candidate is None:
                return
            execution_class = (
                ExecutionClass.ACTIVE_BACKGROUND
                if work.workspace_id == self.get_active_workspace_id()
                else ExecutionClass.BACKGROUND
            )

            db.rollback()
            hydration = self._procurement.hydrate(
                db,
                scoped_candidate["numero_controle_pncp"],
                work.resources,
                execution_class=execution_class,
            )
            self._background_cases.apply_hydration(
                db,
                context,
                work.workspace_id,
                work.candidate_id,
                hydration,
            )
            focused_failed = False
            for resource in work.resources:
                result = hydration.get(resource)
                if result.state in _SATISFIED_STATES:
                    self._completed_resources.add(
                        (work.workspace_id, work.candidate_id, resource)
                    )
                if result.state is ResourceState.FAILED or (
                    result.state is ResourceState.STALE and result.error
                ):
                    focused_failed = True
                    self._deferred_resources.add(
                        (work.workspace_id, work.candidate_id, resource)
                    )
            if work.focused_priority and focused_failed:
                self._yielded_focused_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )
        except Exception:
            logger.exception(
                "Error hydrating %s (%s)",
                work.numero_controle_pncp,
                work.track,
            )
            db.rollback()
            for resource in work.resources:
                self._deferred_resources.add(
                    (work.workspace_id, work.candidate_id, resource)
                )
            if work.focused_priority:
                self._yielded_focused_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )
        finally:
            db.close()

    def _get_candidates_needing_enrichment(
        self, db: Session, workspace_id: Optional[str] = None
    ) -> List[SimpleNamespace]:
        """
        Query candidates eligible for background enrichment.

        If workspace_id is given, returns only candidates from that workspace.
        Otherwise, returns candidates from all workspaces ordered by updated_at DESC.
        Procurement owns cache/freshness decisions, so legacy candidate projection
        columns never exclude a candidate from acquisition.
        """
        active_id = workspace_id if workspace_id is not None else self.get_active_workspace_id()
        if active_id is not None:
            context = ExecutionContext.system(
                active_id,
                subject="metadata-scheduler",
                origin=ExecutionOrigin.SCHEDULER,
            )
            rows = self._background_cases.list_candidates(db, context, active_id)
            if rows or workspace_id is not None:
                return [SimpleNamespace(**row) for row in rows]

        # `_poll_once()` may fall back from an empty active workspace to the
        # global queue, but that is a distinct cross-workspace read and must
        # receive its own authorization before any global query is executed.
        global_context = ExecutionContext.system(
            None,
            subject="metadata-scheduler",
            origin=ExecutionOrigin.SCHEDULER,
        )
        rows = self._background_cases.list_candidates(db, global_context, None)
        return [SimpleNamespace(**row) for row in rows]

    def _enrich_one_candidate(
        self, db: Session, candidate: SimpleNamespace, fetch_type: str
    ):
        """Hydrate one candidate through the shared Procurement interface."""
        try:
            resource_map = {
                "metadata": [
                    ResourceKind.METADATA,
                    ResourceKind.ITEMS,
                    ResourceKind.CONTRATACAO_FILES,
                ],
                "atas": [ResourceKind.ATA_ENTITIES],
                "contratos": [ResourceKind.CONTRATO_ENTITIES],
            }
            resources = resource_map.get(fetch_type)
            if not resources:
                return

            candidate_id = candidate.id
            workspace_id = candidate.workspace_id
            context = ExecutionContext.system(
                workspace_id,
                subject="metadata-scheduler",
                origin=ExecutionOrigin.SCHEDULER,
            )
            scoped_candidate = self._background_cases.candidate(
                db, context, workspace_id, candidate_id
            )
            if scoped_candidate is None:
                return
            numero_controle_pncp = scoped_candidate["numero_controle_pncp"]
            execution_class = (
                ExecutionClass.ACTIVE_BACKGROUND
                if workspace_id == self.get_active_workspace_id()
                else ExecutionClass.BACKGROUND
            )

            # Release the scheduler's candidate-selection transaction before
            # remote I/O. Procurement persists cache records in short local sessions.
            db.rollback()
            hydration = self._procurement.hydrate(
                db,
                numero_controle_pncp,
                resources,
                execution_class=execution_class,
            )
            self._background_cases.apply_hydration(
                db,
                context,
                workspace_id,
                candidate_id,
                hydration,
            )
        except Exception as e:
            logger.error(
                f"Error enriching {candidate.numero_controle_pncp} ({fetch_type}): {e}"
            )
            db.rollback()


# Module-level singleton
MetadataScheduler = HydrationCoordinator
scheduler = HydrationCoordinator()


def wake_after_candidate_commit(_workspace_id: str) -> None:
    """Application composition hook invoked only after eligible candidate commit."""
    scheduler.wake(reason="candidate_committed")
