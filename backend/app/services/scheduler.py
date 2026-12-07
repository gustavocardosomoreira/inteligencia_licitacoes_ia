"""Event-driven PNCP hydration coordinator (ADR-003 / issue #170)."""

import logging
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from types import SimpleNamespace
from typing import Iterable, List, Mapping, Optional, Sequence

from sqlalchemy.orm import Session

from app.hydration_contract import (
    HydrationLifecycle,
    HydrationSnapshot,
    HydrationWakeAcknowledgement,
    HydrationWakeStatus,
)
from app.hydration_selection import (
    CandidateSnapshot,
    ResourceSnapshot,
    choose_weighted_track,
    select_workspace,
)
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


@dataclass(frozen=True)
class _WorkItem:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    track: str
    resources: tuple[ResourceKind, ...]
    focused_priority: bool = False


@dataclass(frozen=True)
class _SelectionIndex:
    groups: Mapping[str, tuple[CandidateSnapshot, ...]]
    workspace_order: tuple[str, ...]
    candidate_generation: int
    workspace_generations: Mapping[str, int]
    refresh_at: Optional[datetime]


_TRACK_RESOURCES: dict[str, tuple[ResourceKind, ...]] = {
    "metadata": (
        ResourceKind.METADATA,
        ResourceKind.ITEMS,
        ResourceKind.CONTRATACAO_FILES,
    ),
    "atas": (ResourceKind.ATA_ENTITIES,),
    "contratos": (ResourceKind.CONTRATO_ENTITIES,),
}
_SATISFIED_STATES = {ResourceState.FRESH, ResourceState.EMPTY}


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
        self._candidate_generation = 0
        self._workspace_candidate_generations: dict[str, int] = {}
        self._idle_event = threading.Event()
        self._idle_event.set()
        self._stop_event = threading.Event()
        self._deferred_resources: set[tuple[str, int, ResourceKind]] = set()
        self._completed_resources: set[tuple[str, int, ResourceKind]] = set()
        self._yielded_focused_candidates: set[tuple[str, int]] = set()
        self._excluded_candidates: set[tuple[str, int]] = set()
        self._active_selection_index: Optional[_SelectionIndex] = None
        self._active_selection_workspace_id: Optional[str] = None
        self._global_selection_index: Optional[_SelectionIndex] = None
        self._procurement = procurement_acquisition or get_procurement_acquisition()
        self._sleep = sleep_fn
        self._session_factory = session_factory
        from app.runtime_coordination import coordination_for_session_factory

        self._shared_coordination = coordination_for_session_factory(session_factory)
        self._executor_lease = None
        self._shared_priority_generation = 0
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

    def _apply_shared_snapshot_locked(self, snapshot) -> None:
        if snapshot.requested_generation != self._wake_generation:
            self._wake_generation = snapshot.requested_generation
            self._active_selection_index = None
            self._global_selection_index = None
        if snapshot.priority_generation != self._shared_priority_generation:
            self._shared_priority_generation = snapshot.priority_generation
            self._yielded_focused_candidates.clear()
        self._active_workspace_id = snapshot.active_workspace_id
        if (
            snapshot.focused_workspace_id is not None
            and snapshot.focused_candidate_id is not None
        ):
            self._focused_candidate = (
                snapshot.focused_workspace_id,
                int(snapshot.focused_candidate_id),
            )
        else:
            self._focused_candidate = None

    def set_active_workspace_id(self, workspace_id: Optional[str]):
        """Thread-safe setter for the active workspace."""
        shared_snapshot = None
        if self._shared_coordination is not None:
            shared_snapshot = self._shared_coordination.set_hydration_active_workspace(
                workspace_id
            )
        with self._lock:
            if shared_snapshot is not None:
                self._apply_shared_snapshot_locked(shared_snapshot)
            else:
                self._active_workspace_id = workspace_id

    def get_active_workspace_id(self) -> Optional[str]:
        """Thread-safe getter for the active workspace."""
        shared_snapshot = None
        if self._shared_coordination is not None:
            shared_snapshot = self._shared_coordination.hydration_snapshot()
        with self._lock:
            if shared_snapshot is not None:
                self._apply_shared_snapshot_locked(shared_snapshot)
            return self._active_workspace_id

    def focus_candidate(self, workspace_id: str, candidate_id: int) -> None:
        """Prefer one visible candidate without starting a new drain session."""
        shared_snapshot = None
        if self._shared_coordination is not None:
            shared_snapshot = self._shared_coordination.set_hydration_focus(
                workspace_id,
                int(candidate_id),
            )
        with self._lock:
            if shared_snapshot is not None:
                self._apply_shared_snapshot_locked(shared_snapshot)
            else:
                self._active_workspace_id = workspace_id
                self._focused_candidate = (workspace_id, int(candidate_id))
                self._wake_generation += 1

    def clear_candidate_focus(self, workspace_id: str, candidate_id: int) -> bool:
        """Clear focus only when the closing card still owns it."""
        if self._shared_coordination is not None:
            updated = self._shared_coordination.clear_hydration_focus(
                workspace_id,
                int(candidate_id),
            )
            if updated:
                snapshot = self._shared_coordination.hydration_snapshot()
                with self._lock:
                    self._apply_shared_snapshot_locked(snapshot)
            return updated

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
        if self._shared_coordination is not None:
            shared = self._shared_coordination.hydration_snapshot()
            with self._lock:
                self._apply_shared_snapshot_locked(shared)
                try:
                    lifecycle = HydrationLifecycle(shared.lifecycle)
                except ValueError:
                    lifecycle = HydrationLifecycle.IDLE_DEFERRED
                self._state = lifecycle
                self._session_id = shared.session_id
                return HydrationSnapshot(lifecycle, shared.session_id)
        with self._lock:
            return HydrationSnapshot(self._state, self._session_id)

    def _release_session_state_locked(self) -> None:
        """Drop reconstructible per-drain state once the executor becomes idle."""
        self._deferred_resources.clear()
        self._completed_resources.clear()
        self._yielded_focused_candidates.clear()
        self._excluded_candidates.clear()
        self._active_selection_index = None
        self._active_selection_workspace_id = None
        self._global_selection_index = None

    def wake(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
        candidate_workspace_id: Optional[str] = None,
    ) -> HydrationWakeAcknowledgement:
        """Wake one reconstructible drain session, reusing an active worker."""
        if self._shared_coordination is not None:
            return self._wake_shared(
                reason=reason,
                active_workspace_id=active_workspace_id,
                candidate_workspace_id=candidate_workspace_id,
            )

        with self._lock:
            if reason == "candidate_committed":
                self._candidate_generation += 1
                if candidate_workspace_id is not None:
                    self._workspace_candidate_generations[candidate_workspace_id] = (
                        self._candidate_generation
                    )
                else:
                    self._active_selection_index = None
                    self._global_selection_index = None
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
            self._release_session_state_locked()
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
                self._release_session_state_locked()
                self._idle_event.set()
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.IDLE,
                    self._state,
                    self._session_id,
                )

    def _wake_shared(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str],
        candidate_workspace_id: Optional[str],
    ) -> HydrationWakeAcknowledgement:
        shared = self._shared_coordination
        snapshot = shared.request_hydration_wake(
            reason=reason,
            active_workspace_id=active_workspace_id,
            candidate_workspace_id=candidate_workspace_id,
        )
        with self._lock:
            if reason == "candidate_committed":
                self._candidate_generation += 1
                if candidate_workspace_id is not None:
                    self._workspace_candidate_generations[candidate_workspace_id] = (
                        self._candidate_generation
                    )
                else:
                    self._active_selection_index = None
                    self._global_selection_index = None
            self._apply_shared_snapshot_locked(snapshot)
            if (
                self._state is HydrationLifecycle.DRAINING
                and self._executor_lease is not None
            ):
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.ALREADY_RUNNING,
                    self._state,
                    self._session_id,
                )

            session_id = uuid.uuid4().hex
            lease = shared.claim_hydration_executor(session_id=session_id)
            if lease is None:
                current = shared.hydration_snapshot()
                self._apply_shared_snapshot_locked(current)
                try:
                    lifecycle = HydrationLifecycle(current.lifecycle)
                except ValueError:
                    lifecycle = HydrationLifecycle.IDLE_DEFERRED
                self._state = lifecycle
                self._session_id = current.session_id
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.ALREADY_RUNNING,
                    lifecycle,
                    current.session_id,
                )

            self._executor_lease = lease
            self._state = HydrationLifecycle.DRAINING
            self._session_id = session_id
            self._release_session_state_locked()
            self._idle_event.clear()
            self._stop_event.clear()

        while True:
            current = shared.observe_hydration_control(lease)
            with self._lock:
                self._apply_shared_snapshot_locked(current)
                observed_generation = current.requested_generation

            try:
                has_work = self._has_immediately_eligible_work()
            except Exception:
                logger.exception("Failed to inspect hydration backlog before wake")
                has_work = True

            if has_work:
                try:
                    worker = threading.Thread(
                        target=self._drain_loop,
                        daemon=True,
                        name="metadata-hydration-drain",
                    )
                    with self._lock:
                        self._thread = worker
                    worker.start()
                except Exception:
                    try:
                        shared.abandon_hydration_executor(lease)
                    finally:
                        with self._lock:
                            self._executor_lease = None
                            self._thread = None
                            self._state = HydrationLifecycle.IDLE_DEFERRED
                            self._idle_event.set()
                    logger.exception("Failed to start hydration drain worker")
                    raise
                return HydrationWakeAcknowledgement(
                    HydrationWakeStatus.STARTED,
                    HydrationLifecycle.DRAINING,
                    session_id,
                )

            if not shared.try_finish_hydration(
                lease,
                observed_generation=observed_generation,
                lifecycle=HydrationLifecycle.IDLE_COMPLETE.value,
            ):
                continue
            with self._lock:
                self._executor_lease = None
                self._state = HydrationLifecycle.IDLE_COMPLETE
                self._thread = None
                self._release_session_state_locked()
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
        if self._shared_coordination is not None:
            self._drain_loop_shared()
            return
        self._drain_loop_local()

    def _drain_loop_local(self) -> None:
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
                    self._release_session_state_locked()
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
                    self._release_session_state_locked()
                    self._idle_event.set()

    def _drain_loop_shared(self) -> None:
        shared = self._shared_coordination
        completed_units = 0
        current_worker = threading.current_thread()
        lease = self._executor_lease
        if lease is None:
            return

        finished = False
        try:
            while not self._stop_event.is_set():
                snapshot = shared.observe_hydration_control(lease)
                with self._lock:
                    self._apply_shared_snapshot_locked(snapshot)
                    observed_generation = snapshot.requested_generation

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
                    lifecycle = (
                        HydrationLifecycle.IDLE_DEFERRED
                        if self._deferred_resources
                        else HydrationLifecycle.IDLE_COMPLETE
                    )
                if not shared.try_finish_hydration(
                    lease,
                    observed_generation=observed_generation,
                    lifecycle=lifecycle.value,
                ):
                    continue

                finished = True
                with self._lock:
                    self._executor_lease = None
                    self._state = lifecycle
                    self._thread = None
                    self._release_session_state_locked()
                    self._idle_event.set()
                return
        except Exception:
            logger.exception("Hydration drain worker failed")
        finally:
            if not finished:
                try:
                    shared.abandon_hydration_executor(
                        lease,
                        lifecycle=HydrationLifecycle.IDLE_DEFERRED.value,
                    )
                except Exception:
                    logger.exception("Failed to release hydration executor lease")
            with self._lock:
                if self._thread is current_worker:
                    if self._state is HydrationLifecycle.DRAINING:
                        self._state = HydrationLifecycle.IDLE_DEFERRED
                    self._executor_lease = None
                    self._thread = None
                    self._release_session_state_locked()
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
        """Choose from one bounded per-session snapshot, rebuilding only when invalid."""
        active_id, focused_candidate = self._active_scope()
        if active_id is not None:
            active_index = self._ensure_active_selection_index(db, active_id)
            active_candidates = active_index.groups.get(active_id, ())
            if (
                focused_candidate is not None
                and focused_candidate[0] == active_id
                and focused_candidate not in self._yielded_focused_candidates
            ):
                focused_id = focused_candidate[1]
                focused_rows = [
                    candidate
                    for candidate in active_candidates
                    if candidate.candidate_id == focused_id
                ]
                selected = self._select_snapshots(focused_rows)
                if selected is not None:
                    return replace(selected, focused_priority=True)
            selected = self._select_snapshots(active_candidates)
            if selected is not None:
                return selected

        global_index = self._ensure_global_selection_index(db)
        for workspace_id in global_index.workspace_order:
            if workspace_id == active_id:
                continue
            selected = self._select_snapshots(
                global_index.groups.get(workspace_id, ())
            )
            if selected is not None:
                return selected
        return None

    def _candidate_generation_snapshot(self) -> int:
        with self._lock:
            return self._candidate_generation

    def _candidate_generation_state(self) -> tuple[int, dict[str, int]]:
        with self._lock:
            return self._candidate_generation, dict(self._workspace_candidate_generations)

    def _selection_index_valid(self, index: Optional[_SelectionIndex]) -> bool:
        if index is None:
            return False
        return (
            index.refresh_at is None
            or self._procurement.selection_now() < index.refresh_at
        )

    def _ensure_active_selection_index(
        self,
        db: Session,
        workspace_id: str,
    ) -> _SelectionIndex:
        if (
            self._active_selection_workspace_id == workspace_id
            and self._selection_index_valid(self._active_selection_index)
        ):
            current_generation = self._workspace_generation_snapshot(workspace_id)
            if (
                self._active_selection_index.workspace_generations.get(workspace_id, 0)
                == current_generation
            ):
                return self._active_selection_index
        generation, workspace_generations = self._candidate_generation_state()
        index = self._build_selection_index_batches(
            db,
            self._candidate_batches(db, workspace_id),
            generation,
            workspace_generations,
        )
        self._active_selection_workspace_id = workspace_id
        self._active_selection_index = index
        return index

    def _ensure_global_selection_index(self, db: Session) -> _SelectionIndex:
        if self._selection_index_valid(self._global_selection_index):
            index = self._refresh_changed_global_workspaces(
                db, self._global_selection_index
            )
            self._global_selection_index = index
            return index
        generation, workspace_generations = self._candidate_generation_state()
        index = self._build_selection_index_batches(
            db,
            self._candidate_batches(db, None),
            generation,
            workspace_generations,
        )
        self._global_selection_index = index
        return index

    def _workspace_generation_snapshot(self, workspace_id: str) -> int:
        with self._lock:
            return self._workspace_candidate_generations.get(workspace_id, 0)

    def _refresh_changed_global_workspaces(
        self,
        db: Session,
        index: _SelectionIndex,
    ) -> _SelectionIndex:
        generation, workspace_generations = self._candidate_generation_state()
        if generation == index.candidate_generation:
            return index
        changed = [
            workspace_id
            for workspace_id, workspace_generation in workspace_generations.items()
            if index.workspace_generations.get(workspace_id, 0) != workspace_generation
        ]
        if not changed:
            return replace(index, candidate_generation=generation)

        groups = dict(index.groups)
        indexed_generations = dict(index.workspace_generations)
        refresh_at = index.refresh_at
        for workspace_id in changed:
            local = self._build_selection_index_batches(
                db,
                self._candidate_batches(db, workspace_id),
                generation,
                workspace_generations,
            )
            rows = local.groups.get(workspace_id)
            if rows:
                groups[workspace_id] = rows
            else:
                groups.pop(workspace_id, None)
            indexed_generations[workspace_id] = workspace_generations[workspace_id]
            if local.refresh_at is not None and (
                refresh_at is None or local.refresh_at < refresh_at
            ):
                refresh_at = local.refresh_at

        context = ExecutionContext.system(
            None,
            subject="metadata-scheduler",
            origin=ExecutionOrigin.SCHEDULER,
        )
        workspace_order = tuple(
            workspace_id
            for workspace_id in self._background_cases.workspace_order(db, context)
            if workspace_id in groups
        )
        return _SelectionIndex(
            groups=groups,
            workspace_order=workspace_order,
            candidate_generation=generation,
            workspace_generations=indexed_generations,
            refresh_at=refresh_at,
        )

    def _build_selection_index(
        self,
        db: Session,
        candidates: Sequence[SimpleNamespace],
        candidate_generation: int,
    ) -> _SelectionIndex:
        return self._build_selection_index_batches(
            db,
            (candidates,),
            candidate_generation,
            self._candidate_generation_state()[1],
        )

    def _build_selection_index_batches(
        self,
        db: Session,
        candidate_batches: Iterable[Sequence[SimpleNamespace]],
        candidate_generation: int,
        workspace_generations: Mapping[str, int],
    ) -> _SelectionIndex:
        groups: dict[str, list[CandidateSnapshot]] = {}
        workspace_order: list[str] = []
        refresh_at: Optional[datetime] = None
        positions: dict[str, int] = {}
        all_resources = tuple(
            resource
            for track_resources in _TRACK_RESOURCES.values()
            for resource in track_resources
        )
        had_candidates = False
        for candidates in candidate_batches:
            if not candidates:
                continue
            had_candidates = True
            batch = self._procurement.read_state_batch(
                db,
                (candidate.numero_controle_pncp for candidate in candidates),
                all_resources,
            )
            for candidate in candidates:
                workspace_id = candidate.workspace_id
                if workspace_id not in groups:
                    groups[workspace_id] = []
                    workspace_order.append(workspace_id)
                    positions[workspace_id] = 0
                local = batch[candidate.numero_controle_pncp]
                resources: dict[str, ResourceSnapshot] = {}
                for resource in all_resources:
                    result = local.get(resource)
                    resources[resource.value] = ResourceSnapshot(
                        state=result.state.value,
                        attempted=result.attempted_at is not None,
                    )
                    deadline = self._procurement.selection_refresh_at(result)
                    if deadline is not None and (
                        refresh_at is None or deadline < refresh_at
                    ):
                        refresh_at = deadline
                groups[workspace_id].append(
                    CandidateSnapshot(
                        workspace_id=workspace_id,
                        candidate_id=candidate.id,
                        numero_controle_pncp=candidate.numero_controle_pncp,
                        position=positions[workspace_id],
                        edital_search_summary_complete=bool(
                            getattr(candidate, "edital_search_summary_complete", False)
                        ),
                        resources=resources,
                    )
                )
                positions[workspace_id] += 1
        if not had_candidates:
            return _SelectionIndex({}, (), candidate_generation, {}, None)
        return _SelectionIndex(
            groups={
                workspace_id: tuple(rows)
                for workspace_id, rows in groups.items()
            },
            workspace_order=tuple(workspace_order),
            candidate_generation=candidate_generation,
            workspace_generations={
                workspace_id: workspace_generations.get(workspace_id, 0)
                for workspace_id in groups
            },
            refresh_at=refresh_at,
        )

    def _candidate_batches(
        self,
        db: Session,
        workspace_id: Optional[str],
    ) -> Iterable[list[SimpleNamespace]]:
        context = ExecutionContext.system(
            workspace_id,
            subject="metadata-scheduler",
            origin=ExecutionOrigin.SCHEDULER,
        )
        for rows in self._background_cases.iter_candidate_batches(
            db,
            context,
            workspace_id,
            batch_size=256,
        ):
            yield [SimpleNamespace(**row) for row in rows]

    def _select_for_workspace(
        self,
        db: Session,
        candidates: Sequence[SimpleNamespace],
    ) -> Optional[_WorkItem]:
        """Compatibility seam for tests/legacy callers; normal drains use the index."""
        if not candidates:
            return None
        generation = self._candidate_generation_snapshot()
        index = self._build_selection_index(db, candidates, generation)
        workspace_id = candidates[0].workspace_id
        return self._select_snapshots(index.groups.get(workspace_id, ()))

    def _select_snapshots(
        self,
        snapshots: Sequence[CandidateSnapshot],
    ) -> Optional[_WorkItem]:
        snapshots = [
            candidate
            for candidate in snapshots
            if (candidate.workspace_id, candidate.candidate_id)
            not in self._excluded_candidates
        ]
        if not snapshots:
            return None
        selection = select_workspace(
            snapshots,
            deferred=frozenset(
                (workspace_id, candidate_id, resource.value)
                for workspace_id, candidate_id, resource in self._deferred_resources
            ),
            completed=frozenset(
                (workspace_id, candidate_id, resource.value)
                for workspace_id, candidate_id, resource in self._completed_resources
            ),
        )
        for workspace_id, candidate_id, resource_name in selection.clear_deferred:
            self._deferred_resources.discard(
                (workspace_id, candidate_id, ResourceKind(resource_name))
            )
        if selection.decision is None:
            return None
        decision = selection.decision
        return _WorkItem(
            workspace_id=decision.workspace_id,
            candidate_id=decision.candidate_id,
            numero_controle_pncp=decision.numero_controle_pncp,
            track=decision.track,
            resources=tuple(ResourceKind(resource) for resource in decision.resources),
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
                self._excluded_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )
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
            applied = self._background_cases.apply_hydration(
                db,
                context,
                work.workspace_id,
                work.candidate_id,
                hydration,
            )
            if not applied:
                self._excluded_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )
                return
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


def wake_after_candidate_commit(workspace_id: str) -> None:
    """Application composition hook invoked only after eligible candidate commit."""
    scheduler.wake(
        reason="candidate_committed",
        candidate_workspace_id=workspace_id,
    )
