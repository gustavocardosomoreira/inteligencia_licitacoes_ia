from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

from app.db.connectivity import connection_budget, transient_database_error
from app.hydration_selection import CandidateSnapshot, ResourceSnapshot, select_workspace
from app.minimal_hydrator.db import (
    CacheRecord,
    ControlSnapshot,
    DirectHydrationStore,
    ExecutorLease,
    LeaseLost,
)
from app.minimal_hydrator.pncp_http import MinimalPNCPClient


logger = logging.getLogger(__name__)

ALL_RESOURCES = (
    "metadata",
    "items",
    "contratacao_files",
    "ata_entities",
    "contrato_entities",
)
SATISFIED_STATES = {"fresh", "empty"}
USABLE_STATES = {"fresh", "empty", "stale"}


@dataclass(frozen=True, slots=True)
class ResourceResult:
    kind: str
    state: str
    data: Any = None
    fetched_at: Optional[datetime] = None
    attempted_at: Optional[datetime] = None
    error: Optional[str] = None


@dataclass(frozen=True, slots=True)
class WorkItem:
    workspace_id: str
    candidate_id: int
    numero_controle_pncp: str
    track: str
    resources: tuple[str, ...]
    focused_priority: bool = False


@dataclass(slots=True)
class WorkspaceIndex:
    candidates: list[CandidateSnapshot]
    refresh_at: Optional[datetime]


@dataclass(frozen=True, slots=True)
class WakeAcknowledgement:
    acknowledgement: str
    lifecycle_state: str
    drain_session_id: Optional[str]


class MinimalHydrationRuntime:
    """Single lightweight executor that drains reconstructible global work."""

    def __init__(
        self,
        store: DirectHydrationStore,
        client: Optional[MinimalPNCPClient] = None,
        *,
        sleep_fn=time.sleep,
    ) -> None:
        self.store = store
        self.client = client or MinimalPNCPClient(store)
        self._sleep = sleep_fn
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None
        self._lease: Optional[ExecutorLease] = None
        self._prefetched_work: Optional[WorkItem] = None
        self._pending_projection: Optional[tuple[WorkItem, dict[str, ResourceResult]]] = None
        self._workspace_order: list[str] = []
        self._workspace_index: dict[str, WorkspaceIndex] = {}
        self._exhausted_workspaces: set[str] = set()
        self._deferred_resources: set[tuple[str, int, str]] = set()
        self._completed_resources: set[tuple[str, int, str]] = set()
        self._yielded_focused_candidates: set[tuple[str, int]] = set()
        self._excluded_candidates: set[tuple[str, int]] = set()
        self._indexed_generation = -1
        self._priority_generation = -1

        self.DELAY_STAGE1 = 0.3
        self.DELAY_STAGE2 = 5.0
        self.DELAY_STAGE3 = 10.0
        self.FAST_N = 5
        self.SLOW_N = 30
        self.CACHE_TTL = timedelta(days=90)
        self.EMPTY_TTL = timedelta(minutes=5)
        self.INFRA_RECOVERY_SECONDS = 30.0
        self.INFRA_RECOVERY_DELAY = 0.5

    def reconcile_startup(self) -> Optional[WakeAcknowledgement]:
        snapshot = self.store.snapshot()
        if (
            snapshot.requested_generation > snapshot.observed_generation
            or self.store.pending_signal_count() > 0
        ):
            return self.accept_wake()
        return None

    def accept_wake(self) -> WakeAcknowledgement:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                snapshot = self.store.snapshot()
                return WakeAcknowledgement(
                    "already_running",
                    snapshot.lifecycle,
                    snapshot.session_id,
                )

            session_id = uuid.uuid4().hex
            lease = self.store.claim_executor(session_id)
            if lease is None:
                snapshot = self.store.snapshot()
                return WakeAcknowledgement(
                    "already_running",
                    snapshot.lifecycle,
                    snapshot.session_id,
                )
            self._lease = lease
            self._reset_session_state()

        snapshot = self.store.observe_executor(lease)
        work = self._next_work(snapshot)
        if work is None:
            lifecycle = "idle_deferred" if self._deferred_resources else "idle_complete"
            if self.store.try_finish(
                lease,
                observed_generation=snapshot.requested_generation,
                lifecycle=lifecycle,
            ):
                with self._lock:
                    self._lease = None
                return WakeAcknowledgement("idle", lifecycle, session_id)
            snapshot = self.store.observe_executor(lease)
            work = self._next_work(snapshot)

        with self._lock:
            self._prefetched_work = work
            worker = threading.Thread(
                target=self._drain_loop,
                daemon=True,
                name="minimal-pncp-hydrator",
            )
            self._worker = worker
            worker.start()
        return WakeAcknowledgement("started", "draining", session_id)

    def snapshot(self) -> ControlSnapshot:
        return self.store.snapshot()

    def _reset_session_state(self) -> None:
        self._prefetched_work = None
        self._pending_projection = None
        self._workspace_order = []
        self._workspace_index.clear()
        self._exhausted_workspaces.clear()
        self._deferred_resources.clear()
        self._completed_resources.clear()
        self._yielded_focused_candidates.clear()
        self._excluded_candidates.clear()
        self._indexed_generation = -1
        self._priority_generation = -1

    def _invalidate_for_control(self, snapshot: ControlSnapshot) -> None:
        if snapshot.requested_generation != self._indexed_generation:
            self._workspace_order = []
            self._workspace_index.clear()
            self._exhausted_workspaces.clear()
            self._indexed_generation = snapshot.requested_generation
        if snapshot.priority_generation != self._priority_generation:
            self._workspace_order = []
            self._yielded_focused_candidates.clear()
            if snapshot.active_workspace_id:
                self._exhausted_workspaces.discard(snapshot.active_workspace_id)
                self._workspace_index.pop(snapshot.active_workspace_id, None)
            if snapshot.focused_workspace_id:
                self._exhausted_workspaces.discard(snapshot.focused_workspace_id)
                self._workspace_index.pop(snapshot.focused_workspace_id, None)
            self._priority_generation = snapshot.priority_generation

    def _ensure_workspace_order(self, snapshot: ControlSnapshot) -> list[str]:
        self._invalidate_for_control(snapshot)
        if not self._workspace_order:
            self._workspace_order = self.store.workspace_order(snapshot.active_workspace_id)
        return self._workspace_order

    def _classify_record(
        self,
        record: Optional[CacheRecord],
        *,
        now: datetime,
    ) -> tuple[str, Optional[datetime]]:
        if record is None:
            return "unattempted", None
        if record.state == "failed":
            return "failed", None
        if record.fetched_at is None:
            return record.state if record.state in {"stale", "failed"} else "fresh", None
        fetched_at = record.fetched_at.astimezone(timezone.utc)
        empty = bool(record.is_empty)
        ttl = self.EMPTY_TTL if empty else self.CACHE_TTL
        refresh_at = fetched_at + ttl
        if now > refresh_at:
            return "stale", refresh_at
        if record.state == "stale":
            return "stale", refresh_at
        return ("empty" if empty else "fresh"), refresh_at

    def _load_workspace_index(self, workspace_id: str) -> WorkspaceIndex:
        rows = self.store.list_candidates(workspace_id)
        if not rows:
            return WorkspaceIndex([], None)
        states = self.store.read_state_batch(
            (row["numero_controle_pncp"] for row in rows),
            ALL_RESOURCES,
        )
        now = datetime.now(timezone.utc)
        refresh_at: Optional[datetime] = None
        candidates: list[CandidateSnapshot] = []
        for position, row in enumerate(rows):
            resources: dict[str, ResourceSnapshot] = {}
            for resource in ALL_RESOURCES:
                record = states.get((row["numero_controle_pncp"], resource))
                state, deadline = self._classify_record(record, now=now)
                resources[resource] = ResourceSnapshot(
                    state=state,
                    attempted=record is not None and record.attempted_at is not None,
                )
                if deadline is not None and deadline > now and (
                    refresh_at is None or deadline < refresh_at
                ):
                    refresh_at = deadline
            candidates.append(
                CandidateSnapshot(
                    workspace_id=workspace_id,
                    candidate_id=int(row["id"]),
                    numero_controle_pncp=str(row["numero_controle_pncp"]),
                    position=position,
                    edital_search_summary_complete=bool(
                        row["edital_search_summary_complete"]
                    ),
                    resources=resources,
                )
            )
        return WorkspaceIndex(candidates, refresh_at)

    def _workspace_candidates(self, workspace_id: str) -> list[CandidateSnapshot]:
        index = self._workspace_index.get(workspace_id)
        now = datetime.now(timezone.utc)
        if index is None or (index.refresh_at is not None and now >= index.refresh_at):
            index = self._load_workspace_index(workspace_id)
            self._workspace_index[workspace_id] = index
        return index.candidates

    def _select_from_candidates(
        self,
        candidates: list[CandidateSnapshot],
        *,
        focused_priority: bool = False,
    ) -> Optional[WorkItem]:
        candidates = [
            candidate
            for candidate in candidates
            if (candidate.workspace_id, candidate.candidate_id)
            not in self._excluded_candidates
        ]
        if not candidates:
            return None
        selection = select_workspace(
            candidates,
            deferred=frozenset(self._deferred_resources),
            completed=frozenset(self._completed_resources),
        )
        for key in selection.clear_deferred:
            self._deferred_resources.discard(key)
        if selection.decision is None:
            return None
        decision = selection.decision
        return WorkItem(
            decision.workspace_id,
            decision.candidate_id,
            decision.numero_controle_pncp,
            decision.track,
            tuple(decision.resources),
            focused_priority,
        )

    def _next_work(self, snapshot: ControlSnapshot) -> Optional[WorkItem]:
        order = self._ensure_workspace_order(snapshot)
        active_id = snapshot.active_workspace_id
        focused = (
            (snapshot.focused_workspace_id, int(snapshot.focused_candidate_id))
            if snapshot.focused_workspace_id is not None
            and snapshot.focused_candidate_id is not None
            else None
        )
        for workspace_id in order:
            if workspace_id in self._exhausted_workspaces:
                continue
            candidates = self._workspace_candidates(workspace_id)
            if (
                workspace_id == active_id
                and focused is not None
                and focused[0] == workspace_id
                and focused not in self._yielded_focused_candidates
            ):
                focused_candidates = [
                    candidate
                    for candidate in candidates
                    if candidate.candidate_id == focused[1]
                ]
                work = self._select_from_candidates(
                    focused_candidates, focused_priority=True
                )
                if work is not None:
                    return work
            work = self._select_from_candidates(candidates)
            if work is not None:
                return work
            self._exhausted_workspaces.add(workspace_id)
            self._workspace_index.pop(workspace_id, None)
        return None

    def _record_to_result(self, kind: str, record: CacheRecord) -> ResourceResult:
        state, _deadline = self._classify_record(
            record,
            now=datetime.now(timezone.utc),
        )
        return ResourceResult(
            kind,
            state,
            record.data,
            record.fetched_at,
            record.attempted_at,
            record.error,
        )

    def _hydrate_one(
        self,
        numero_controle_pncp: str,
        kind: str,
        execution_class: str,
    ) -> ResourceResult:
        prior = self.store.read_cache(numero_controle_pncp, kind)
        if prior is not None:
            cached = self._record_to_result(kind, prior)
            if cached.state in SATISFIED_STATES:
                return cached

        key_parts = (
            (numero_controle_pncp, kind)
            if kind == "metadata"
            else (numero_controle_pncp, kind, execution_class)
        )
        claim_key = "\x1f".join(key_parts)
        claim = None
        wait_started = time.monotonic()
        while claim is None:
            claim = self.store.try_claim_resource(claim_key)
            if claim is not None:
                break
            timeout = 27.0 if kind == "metadata" else None
            if timeout is not None:
                elapsed = time.monotonic() - wait_started
                remaining = max(0.0, timeout - elapsed)
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for shared {kind} acquisition")
            else:
                remaining = None
            if not self.store.wait_for_resource_claim(claim_key, remaining):
                raise TimeoutError(f"Timed out waiting for shared {kind} acquisition")
            refreshed = self.store.read_cache(numero_controle_pncp, kind)
            if refreshed is not None:
                return self._record_to_result(kind, refreshed)

        attempted_at = datetime.now(timezone.utc)
        try:
            self.store.renew_resource_claim(claim)
            data = self.client.fetch(numero_controle_pncp, kind)
            fetched_at = datetime.now(timezone.utc)
            persistence_deadline = time.monotonic() + self.INFRA_RECOVERY_SECONDS
            with connection_budget(self.INFRA_RECOVERY_SECONDS):
                while True:
                    try:
                        self.store.renew_resource_claim(claim)
                        record = self.store.write_success(
                            numero_controle_pncp,
                            kind,
                            data,
                            attempted_at=attempted_at,
                            fetched_at=fetched_at,
                            claim=claim,
                        )
                        break
                    except Exception as exc:
                        if not transient_database_error(exc):
                            raise
                        if time.monotonic() >= persistence_deadline:
                            raise
                        self._sleep(self.INFRA_RECOVERY_DELAY)
            return self._record_to_result(kind, record)
        except LeaseLost:
            raise
        except Exception as exc:
            if transient_database_error(exc):
                raise
            persistence_deadline = time.monotonic() + self.INFRA_RECOVERY_SECONDS
            with connection_budget(self.INFRA_RECOVERY_SECONDS):
                while True:
                    try:
                        self.store.renew_resource_claim(claim)
                        record = self.store.write_failure(
                            numero_controle_pncp,
                            kind,
                            attempted_at=attempted_at,
                            error=str(exc),
                            prior=prior,
                            claim=claim,
                        )
                        break
                    except Exception as persist_exc:
                        if not transient_database_error(persist_exc):
                            raise
                        if time.monotonic() >= persistence_deadline:
                            raise
                        self._sleep(self.INFRA_RECOVERY_DELAY)
            return self._record_to_result(kind, record)
        finally:
            try:
                self.store.release_resource_claim(claim)
            except Exception:
                logger.exception("failed releasing hydration resource claim")

    def _execute_work(self, work: WorkItem, snapshot: ControlSnapshot) -> None:
        execution_class = (
            "active_background"
            if work.workspace_id == snapshot.active_workspace_id
            else "background"
        )
        pending = self._pending_projection
        hydration = pending[1] if pending is not None and pending[0] == work else {}
        # Retain only the admitted unit. A DB outage must retry its projection
        # before selection can skip cached/completed resources or consume wakes.
        self._pending_projection = (work, hydration)
        focused_failed = False
        try:
            for resource in work.resources:
                if resource not in hydration:
                    self.store.wait_for_background_admission()
                    hydration[resource] = self._hydrate_one(
                        work.numero_controle_pncp,
                        resource,
                        execution_class,
                    )
                result = hydration[resource]
                key = (work.workspace_id, work.candidate_id, resource)
                if result.state in SATISFIED_STATES:
                    self._completed_resources.add(key)
                    self._deferred_resources.discard(key)
                elif result.state == "failed" or (
                    result.state == "stale" and result.error
                ):
                    self._deferred_resources.add(key)
                    focused_failed = True

            applied = self.store.apply_projection(
                work.workspace_id,
                work.candidate_id,
                hydration,
            )
            self._pending_projection = None
            if not applied:
                self._excluded_candidates.add((work.workspace_id, work.candidate_id))
                return
            index = self._workspace_index.get(work.workspace_id)
            if index is not None:
                for candidate in index.candidates:
                    if candidate.candidate_id != work.candidate_id:
                        continue
                    for resource, result in hydration.items():
                        if isinstance(candidate.resources, dict):
                            candidate.resources[resource] = ResourceSnapshot(
                                state=result.state,
                                attempted=result.attempted_at is not None,
                            )
                    break
            if work.focused_priority and focused_failed:
                self._yielded_focused_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )
        except Exception as exc:
            if transient_database_error(exc):
                raise
            self._pending_projection = None
            logger.exception(
                "minimal hydrator failed for %s (%s)",
                work.numero_controle_pncp,
                work.track,
            )
            for resource in work.resources:
                self._deferred_resources.add(
                    (work.workspace_id, work.candidate_id, resource)
                )
            if work.focused_priority:
                self._yielded_focused_candidates.add(
                    (work.workspace_id, work.candidate_id)
                )

    def _delay_after_unit(self, index: int) -> None:
        if index < self.FAST_N:
            delay = self.DELAY_STAGE1
        elif index < self.SLOW_N:
            delay = self.DELAY_STAGE2
        else:
            delay = self.DELAY_STAGE3
        self._sleep(delay)

    def _drain_loop(self) -> None:
        with self._lock:
            lease = self._lease
            prefetched = self._prefetched_work
            self._prefetched_work = None
        if lease is None:
            return
        completed_units = 0
        recovery_deadline: Optional[float] = None
        try:
            while True:
                try:
                    snapshot = self.store.observe_executor(lease)
                    work = prefetched
                    prefetched = None
                    if work is None:
                        work = self._next_work(snapshot)
                    if work is not None:
                        prefetched = work
                        self._execute_work(work, snapshot)
                        prefetched = None
                        self._delay_after_unit(completed_units)
                        completed_units += 1
                        recovery_deadline = None
                        continue

                    lifecycle = (
                        "idle_deferred" if self._deferred_resources else "idle_complete"
                    )
                    if not self.store.try_finish(
                        lease,
                        observed_generation=snapshot.requested_generation,
                        lifecycle=lifecycle,
                    ):
                        continue
                    return
                except LeaseLost:
                    raise
                except Exception as exc:
                    if not transient_database_error(exc):
                        raise
                    now = time.monotonic()
                    if recovery_deadline is None:
                        recovery_deadline = now + self.INFRA_RECOVERY_SECONDS
                    if now >= recovery_deadline:
                        raise
                    logger.warning(
                        "minimal hydrator database temporarily unavailable; "
                        "preserving admitted drain for bounded recovery"
                    )
                    self._sleep(self.INFRA_RECOVERY_DELAY)
                    continue
        except LeaseLost:
            logger.warning("minimal hydrator executor lease lost")
        except Exception:
            logger.exception("minimal hydration drain failed")
            try:
                self.store.abandon_executor(lease, lifecycle="idle_deferred")
            except Exception:
                logger.exception("failed to release minimal hydration executor")
        finally:
            with self._lock:
                if self._lease == lease:
                    self._lease = None
                self._worker = None
                self._prefetched_work = None
                self._pending_projection = None
                self._workspace_order = []
                self._workspace_index.clear()
                self._exhausted_workspaces.clear()
                self._deferred_resources.clear()
                self._completed_resources.clear()
                self._yielded_focused_candidates.clear()
                self._excluded_candidates.clear()
