from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.integrations.pncp_observability import (
    PNCPEvent,
    PNCPEventSink,
    bind_pncp_observation,
    emit_pncp_event,
    get_default_pncp_event_sink,
)
from app.procurement.cache_store import CacheRecord, CacheState, SQLAlchemyProcurementCacheStore


class ExecutionClass(str, Enum):
    FOREGROUND = "foreground"
    ACTIVE_BACKGROUND = "active_background"
    BACKGROUND = "background"


class ResourceKind(str, Enum):
    METADATA = "metadata"
    ITEMS = "items"
    ITEM_RESULTS = "item_results"
    CONTRATACAO_FILES = "contratacao_files"
    ATA_ENTITIES = "ata_entities"
    CONTRATO_ENTITIES = "contrato_entities"
    ATA_FILES = "ata_files"
    CONTRATO_FILES = "contrato_files"
    ATA_PARTIES = "ata_parties"
    ATA_CONTRACTS = "ata_contracts"
    ARCHIVE_MANIFEST = "archive_manifest"


class ResourceState(str, Enum):
    FRESH = "fresh"
    EMPTY = "empty"
    STALE = "stale"
    FAILED = "failed"
    UNATTEMPTED = "unattempted"


class SharedAcquisitionTimeout(TimeoutError):
    """A caller stopped waiting for a shared acquisition that is still owned elsewhere."""


@dataclass(frozen=True)
class ResourceRef:
    kind: ResourceKind
    entity_id: Optional[str] = None

    @property
    def key(self) -> str:
        if self.entity_id:
            return f"{self.kind.value}:{self.entity_id}"
        return self.kind.value


@dataclass(frozen=True)
class ResourceResult:
    ref: ResourceRef
    state: ResourceState
    data: Any = None
    fetched_at: Optional[datetime] = None
    attempted_at: Optional[datetime] = None
    error: Optional[str] = None
    from_cache: bool = False
    legacy_projection: bool = False

    @property
    def usable(self) -> bool:
        return self.state in {ResourceState.FRESH, ResourceState.EMPTY, ResourceState.STALE}


@dataclass(frozen=True)
class HydrationResult:
    numero_controle_pncp: str
    resources: Mapping[str, ResourceResult]

    def get(self, ref_or_kind: ResourceRef | ResourceKind) -> ResourceResult:
        ref = ref_or_kind if isinstance(ref_or_kind, ResourceRef) else ResourceRef(ref_or_kind)
        return self.resources.get(
            ref.key,
            ResourceResult(ref=ref, state=ResourceState.UNATTEMPTED),
        )


class ProcurementTransport(Protocol):
    def fetch(self, numero_controle_pncp: str, ref: ResourceRef) -> Any: ...


class _AcquisitionAdmission:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._foreground_count = 0

    @contextmanager
    def foreground(self):
        with self._condition:
            self._foreground_count += 1
        try:
            yield
        finally:
            with self._condition:
                self._foreground_count -= 1
                if self._foreground_count == 0:
                    self._condition.notify_all()

    @contextmanager
    def background(self):
        with self._condition:
            while self._foreground_count:
                self._condition.wait()
        yield


class ProcurementAcquisition:
    """Deep metadata interface hiding cache-aside coordination from callers."""

    def __init__(
        self,
        transport: ProcurementTransport,
        *,
        ttl: timedelta = timedelta(days=90),
        empty_ttl: timedelta = timedelta(minutes=5),
        clock: Callable[[], datetime] | None = None,
        store_factory: Callable[[Session], SQLAlchemyProcurementCacheStore] | None = None,
        event_sink: PNCPEventSink | None = None,
        elapsed_clock: Callable[[], float] | None = None,
        correlation_id_factory: Callable[[], str] | None = None,
        metadata_wait_timeout: float | None = 27.0,
    ):
        if metadata_wait_timeout is not None and metadata_wait_timeout <= 0:
            raise ValueError("metadata_wait_timeout must be positive or None")
        self._transport = transport
        self._ttl = ttl
        self._empty_ttl = min(empty_ttl, ttl)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._store_factory = store_factory or SQLAlchemyProcurementCacheStore.from_session
        self._event_sink = event_sink or get_default_pncp_event_sink()
        self._elapsed_clock = elapsed_clock or time.monotonic
        self._correlation_id_factory = correlation_id_factory or (lambda: uuid.uuid4().hex)
        self._metadata_wait_timeout = metadata_wait_timeout
        self._inflight_lock = threading.Lock()
        self._inflight: dict[tuple[str, ...], threading.Event] = {}
        self._admission = _AcquisitionAdmission()
        self._shared_coordination = None
        self._shared_coordination_bind = None

    def _coordination_for(self, db: Session):
        bind = db.get_bind()
        if getattr(getattr(bind, "dialect", None), "name", None) != "postgresql":
            return None
        if self._shared_coordination is None or self._shared_coordination_bind is not bind:
            from app.runtime_coordination import PostgresRuntimeCoordination

            self._shared_coordination = PostgresRuntimeCoordination(
                sessionmaker(bind=bind, expire_on_commit=False)
            )
            self._shared_coordination_bind = bind
        return self._shared_coordination

    def background_operation(self):
        """Admit one background I/O using the shared foreground priority gate."""
        return self._admission.background()

    def selection_now(self) -> datetime:
        """Return the cache clock used by scheduler selection snapshots."""
        return self._clock()

    def selection_refresh_at(self, result: ResourceResult) -> Optional[datetime]:
        """Return when a currently satisfied local result needs revalidation."""
        if result.fetched_at is None:
            return None
        if result.state not in {ResourceState.EMPTY, ResourceState.FRESH}:
            return None
        ttl = self._resource_ttl(result.ref, is_empty=result.state is ResourceState.EMPTY)
        return result.fetched_at.astimezone(timezone.utc) + ttl

    def _resource_ttl(self, ref: ResourceRef, *, is_empty: bool) -> timedelta:
        # Published outcomes can be corrected or cancelled after an item is homologated.
        if is_empty or ref.kind is ResourceKind.ITEM_RESULTS:
            return self._empty_ttl
        return self._ttl

    def hydrate(
        self,
        db: Session,
        numero_controle_pncp: str,
        resources: Iterable[ResourceRef | ResourceKind],
        *,
        execution_class: ExecutionClass = ExecutionClass.FOREGROUND,
    ) -> HydrationResult:
        refs = [r if isinstance(r, ResourceRef) else ResourceRef(r) for r in resources]
        store = self._store_factory(db)
        results: dict[str, ResourceResult] = {}
        coordination = self._coordination_for(db)

        if coordination is None:
            if execution_class is ExecutionClass.FOREGROUND:
                with self._admission.foreground():
                    for ref in refs:
                        results[ref.key] = self._hydrate_one(
                            store,
                            numero_controle_pncp,
                            ref,
                            execution_class,
                        )
            else:
                for ref in refs:
                    with self.background_operation():
                        results[ref.key] = self._hydrate_one(
                            store,
                            numero_controle_pncp,
                            ref,
                            execution_class,
                        )
        elif execution_class is ExecutionClass.FOREGROUND:
            with coordination.foreground() as presence:
                for ref in refs:
                    presence.renew()
                    results[ref.key] = self._hydrate_one(
                        store,
                        numero_controle_pncp,
                        ref,
                        execution_class,
                        coordination=coordination,
                    )
        else:
            for ref in refs:
                coordination.wait_for_background_admission()
                results[ref.key] = self._hydrate_one(
                    store,
                    numero_controle_pncp,
                    ref,
                    execution_class,
                    coordination=coordination,
                )

        return HydrationResult(numero_controle_pncp=numero_controle_pncp, resources=results)

    def read_cached_batch(
        self,
        db: Session,
        numeros_controle_pncp: Iterable[str],
        resources: Iterable[ResourceRef | ResourceKind],
    ) -> Mapping[str, HydrationResult]:
        """Read local Procurement snapshots for many contratações without remote I/O."""
        refs = [r if isinstance(r, ResourceRef) else ResourceRef(r) for r in resources]
        store = self._store_factory(db)
        now = self._clock()
        ncps = list(dict.fromkeys(numeros_controle_pncp))
        cached_records = store.read_many(ncps, refs)
        snapshots: dict[str, HydrationResult] = {}
        for numero_controle_pncp in ncps:
            results: dict[str, ResourceResult] = {}
            for ref in refs:
                cached = cached_records.get((numero_controle_pncp, ref.key))
                results[ref.key] = self._cached_result(ref, cached, now) or ResourceResult(
                    ref=ref,
                    state=ResourceState.UNATTEMPTED,
                    from_cache=True,
                )
            snapshots[numero_controle_pncp] = HydrationResult(
                numero_controle_pncp=numero_controle_pncp,
                resources=results,
            )
        return snapshots

    def read_state_batch(
        self,
        db: Session,
        numeros_controle_pncp: Iterable[str],
        resources: Iterable[ResourceRef | ResourceKind],
    ) -> Mapping[str, HydrationResult]:
        """Read lightweight cache state for scheduler selection only."""
        refs = [r if isinstance(r, ResourceRef) else ResourceRef(r) for r in resources]
        store = self._store_factory(db)
        now = self._clock()
        ncps = list(dict.fromkeys(numeros_controle_pncp))
        cached_records = store.read_state_many(ncps, refs)
        snapshots: dict[str, HydrationResult] = {}
        for numero_controle_pncp in ncps:
            results: dict[str, ResourceResult] = {}
            for ref in refs:
                cached = cached_records.get((numero_controle_pncp, ref.key))
                results[ref.key] = self._cached_result(ref, cached, now) or ResourceResult(
                    ref=ref,
                    state=ResourceState.UNATTEMPTED,
                    from_cache=True,
                )
            snapshots[numero_controle_pncp] = HydrationResult(
                numero_controle_pncp=numero_controle_pncp,
                resources=results,
            )
        return snapshots

    def local_state(
        self,
        db: Session,
        numero_controle_pncp: str,
        resources: Iterable[ResourceRef | ResourceKind],
    ) -> HydrationResult:
        """Project cache/resource state without performing remote I/O."""
        refs = [r if isinstance(r, ResourceRef) else ResourceRef(r) for r in resources]
        store = self._store_factory(db)
        now = self._clock()
        results: dict[str, ResourceResult] = {}
        for ref in refs:
            cached = store.read(numero_controle_pncp, ref)
            results[ref.key] = self._cached_result(ref, cached, now) or ResourceResult(
                ref=ref,
                state=ResourceState.UNATTEMPTED,
            )
        return HydrationResult(
            numero_controle_pncp=numero_controle_pncp,
            resources=results,
        )

    def _hydrate_one(
        self,
        store: SQLAlchemyProcurementCacheStore,
        numero_controle_pncp: str,
        ref: ResourceRef,
        execution_class: ExecutionClass,
        *,
        coordination=None,
    ) -> ResourceResult:
        from app.runtime_coordination import CoordinationLeaseLost, CoordinationUnavailable

        correlation_id = self._correlation_id_factory()
        observation_started = self._elapsed_clock()
        now = self._clock()
        cached = store.read(numero_controle_pncp, ref)
        cached_result = self._cached_result(ref, cached, now)
        if cached_result and cached_result.state in {ResourceState.FRESH, ResourceState.EMPTY}:
            return self._observe_result(
                cached_result,
                execution_class=execution_class,
                cache_outcome="hit",
                correlation_id=correlation_id,
                started=observation_started,
            )

        cache_outcome = "miss"
        if cached_result is not None:
            cache_outcome = (
                "stale" if cached_result.state == ResourceState.STALE else "failed"
            )

        inflight_key = (
            (numero_controle_pncp, ref.key)
            if ref.kind is ResourceKind.METADATA
            else (numero_controle_pncp, ref.key, execution_class.value)
        )
        local_event = None
        claim = None

        if coordination is None:
            owner, local_event = self._claim_inflight(inflight_key)
            if not owner:
                wait_timeout = (
                    self._metadata_wait_timeout if ref.kind is ResourceKind.METADATA else None
                )
                if not local_event.wait(wait_timeout):
                    self._raise_shared_wait_timeout(
                        ref,
                        execution_class,
                        correlation_id,
                        observation_started,
                    )
                refreshed = store.read(numero_controle_pncp, ref)
                result = self._cached_result(ref, refreshed, self._clock())
                return self._observe_result(
                    result or ResourceResult(ref=ref, state=ResourceState.UNATTEMPTED),
                    execution_class=execution_class,
                    cache_outcome="coalesced",
                    correlation_id=correlation_id,
                    started=observation_started,
                )
        else:
            claim_key = "".join(inflight_key)
            wait_started = self._elapsed_clock()
            while claim is None:
                claim = coordination.try_claim_resource(claim_key)
                if claim is not None:
                    break
                wait_timeout = (
                    self._metadata_wait_timeout if ref.kind is ResourceKind.METADATA else None
                )
                if wait_timeout is not None:
                    elapsed = max(0.0, self._elapsed_clock() - wait_started)
                    remaining = max(0.0, wait_timeout - elapsed)
                    if remaining <= 0:
                        self._raise_shared_wait_timeout(
                            ref,
                            execution_class,
                            correlation_id,
                            observation_started,
                        )
                else:
                    remaining = None
                if not coordination.wait_for_resource_claim(claim_key, remaining):
                    self._raise_shared_wait_timeout(
                        ref,
                        execution_class,
                        correlation_id,
                        observation_started,
                    )
                refreshed = store.read(numero_controle_pncp, ref)
                result = self._cached_result(ref, refreshed, self._clock())
                if result is not None:
                    return self._observe_result(
                        result,
                        execution_class=execution_class,
                        cache_outcome="coalesced",
                        correlation_id=correlation_id,
                        started=observation_started,
                    )

        attempted_at = self._clock()
        try:
            # Another owner may have finished after our initial cache read
            # but before we acquired the claim.
            refreshed = store.read(numero_controle_pncp, ref)
            result = self._cached_result(ref, refreshed, self._clock())
            if result is not None and result.state in {ResourceState.FRESH, ResourceState.EMPTY}:
                return self._observe_result(
                    result,
                    execution_class=execution_class,
                    cache_outcome="coalesced",
                    correlation_id=correlation_id,
                    started=observation_started,
                )
            if claim is not None:
                claim.renew()
            with bind_pncp_observation(
                correlation_id=correlation_id,
                resource_kind=ref.kind.value,
                execution_class=execution_class.value,
            ):
                data = self._transport.fetch(numero_controle_pncp, ref)
            fetched_at = self._clock()
            if claim is not None:
                claim.renew()
            stored = store.write_success(
                numero_controle_pncp,
                ref,
                data,
                attempted_at=attempted_at,
                fetched_at=fetched_at,
                write_guard=claim.assert_write_allowed if claim is not None else None,
            )
            return self._observe_result(
                self._record_to_result(ref, stored, from_cache=False),
                execution_class=execution_class,
                cache_outcome=cache_outcome,
                correlation_id=correlation_id,
                started=observation_started,
            )
        except (CoordinationUnavailable, CoordinationLeaseLost):
            raise
        except Exception as exc:
            if claim is not None:
                claim.renew()
            stored = store.write_failure(
                numero_controle_pncp,
                ref,
                attempted_at=attempted_at,
                error=str(exc),
                prior=cached,
                write_guard=claim.assert_write_allowed if claim is not None else None,
            )
            return self._observe_result(
                self._record_to_result(ref, stored, from_cache=False),
                execution_class=execution_class,
                cache_outcome=cache_outcome,
                correlation_id=correlation_id,
                started=observation_started,
            )
        finally:
            if claim is not None:
                try:
                    claim.release()
                except CoordinationUnavailable:
                    pass
            elif local_event is not None:
                self._release_inflight(inflight_key, local_event)

    def _raise_shared_wait_timeout(
        self,
        ref: ResourceRef,
        execution_class: ExecutionClass,
        correlation_id: str,
        observation_started: float,
    ) -> None:
        latency_ms = max(
            0,
            int(round((self._elapsed_clock() - observation_started) * 1000)),
        )
        emit_pncp_event(
            self._event_sink,
            PNCPEvent(
                event="pncp.acquisition.completed",
                operation=ref.kind.value,
                resource_kind=ref.kind.value,
                execution_class=execution_class.value,
                cache_outcome="coalesced",
                outcome="timeout",
                error_category="shared_wait_timeout",
                retryable=True,
                latency_ms=latency_ms,
                resource_state=ResourceState.UNATTEMPTED.value,
                correlation_id=correlation_id,
            ),
        )
        raise SharedAcquisitionTimeout(
            f"Timed out waiting for shared {ref.key} acquisition"
        )

    def _observe_result(
        self,
        result: ResourceResult,
        *,
        execution_class: ExecutionClass,
        cache_outcome: str,
        correlation_id: str,
        started: float,
    ) -> ResourceResult:
        if result.state == ResourceState.FAILED:
            outcome = "failure"
        elif result.state == ResourceState.UNATTEMPTED:
            outcome = "unattempted"
        elif result.state == ResourceState.STALE and result.error:
            outcome = "stale_fallback"
        else:
            outcome = "success"
        latency_ms = max(0, int(round((self._elapsed_clock() - started) * 1000)))
        emit_pncp_event(
            self._event_sink,
            PNCPEvent(
                event="pncp.acquisition.completed",
                operation=result.ref.kind.value,
                resource_kind=result.ref.kind.value,
                execution_class=execution_class.value,
                cache_outcome=cache_outcome,
                outcome=outcome,
                latency_ms=latency_ms,
                resource_state=result.state.value,
                correlation_id=correlation_id,
            ),
        )
        return result

    def _cached_result(
        self,
        ref: ResourceRef,
        record: Optional[CacheRecord],
        now: datetime,
    ) -> Optional[ResourceResult]:
        if record is None:
            return None
        if record.state == CacheState.FAILED:
            return self._record_to_result(ref, record, from_cache=True)
        if record.fetched_at is None:
            return self._record_to_result(ref, record, from_cache=True)
        age = now - record.fetched_at.astimezone(timezone.utc)
        is_empty = (
            record.is_empty
            if record.is_empty is not None
            else record.data is None or record.data == [] or record.data == {}
        )
        ttl = self._resource_ttl(ref, is_empty=is_empty)
        if age > ttl:
            return ResourceResult(
                ref=ref,
                state=ResourceState.STALE,
                data=record.data,
                fetched_at=record.fetched_at,
                attempted_at=record.attempted_at,
                error=record.error,
                from_cache=True,
                legacy_projection=record.legacy_projection,
            )
        return self._record_to_result(ref, record, from_cache=True)

    @staticmethod
    def _record_to_result(
        ref: ResourceRef,
        record: CacheRecord,
        *,
        from_cache: bool,
    ) -> ResourceResult:
        if record.state == CacheState.FAILED:
            state = ResourceState.FAILED
        elif record.state == CacheState.STALE:
            state = ResourceState.STALE
        elif (
            record.is_empty
            if record.is_empty is not None
            else record.data is None or record.data == [] or record.data == {}
        ):
            state = ResourceState.EMPTY
        else:
            state = ResourceState.FRESH
        return ResourceResult(
            ref=ref,
            state=state,
            data=record.data,
            fetched_at=record.fetched_at,
            attempted_at=record.attempted_at,
            error=record.error,
            from_cache=from_cache,
            legacy_projection=record.legacy_projection,
        )

    def _claim_inflight(self, key: tuple[str, ...]) -> tuple[bool, threading.Event]:
        with self._inflight_lock:
            existing = self._inflight.get(key)
            if existing is not None:
                return False, existing
            event = threading.Event()
            self._inflight[key] = event
            return True, event

    def _release_inflight(self, key: tuple[str, ...], event: threading.Event) -> None:
        with self._inflight_lock:
            self._inflight.pop(key, None)
            event.set()


_default_acquisition: Optional[ProcurementAcquisition] = None
_default_lock = threading.Lock()


def get_procurement_acquisition() -> ProcurementAcquisition:
    global _default_acquisition
    with _default_lock:
        if _default_acquisition is None:
            from app.procurement.transport import PNCPMetadataTransport

            _default_acquisition = ProcurementAcquisition(PNCPMetadataTransport())
        return _default_acquisition
