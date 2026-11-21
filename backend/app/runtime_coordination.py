from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker


class CoordinationUnavailable(RuntimeError):
    """Cross-process coordination could not be consulted safely."""


class CoordinationLeaseLost(RuntimeError):
    """A fenced owner no longer owns the lease required to continue."""


@dataclass(frozen=True)
class HydrationControlSnapshot:
    requested_generation: int
    observed_generation: int
    priority_generation: int
    lifecycle: str
    session_id: Optional[str]
    active_workspace_id: Optional[str]
    focused_workspace_id: Optional[str]
    focused_candidate_id: Optional[int]
    executor_owner: Optional[str]
    executor_token: int
    executor_lease_active: bool


@dataclass(frozen=True)
class ForegroundPresence:
    coordinator: "PostgresRuntimeCoordination"
    presence_id: str

    def renew(self) -> None:
        self.coordinator.renew_foreground(self.presence_id)


@dataclass(frozen=True)
class ResourceClaim:
    coordinator: "PostgresRuntimeCoordination"
    claim_key: str
    owner_id: str
    fencing_token: int

    def renew(self) -> None:
        self.coordinator.renew_resource_claim(self)

    def release(self) -> None:
        self.coordinator.release_resource_claim(self)

    def assert_write_allowed(self, db: Session) -> None:
        self.coordinator.assert_resource_claim(db, self)


@dataclass(frozen=True)
class HydrationExecutorLease:
    coordinator: "PostgresRuntimeCoordination"
    owner_id: str
    fencing_token: int
    session_id: str

    def renew(self) -> None:
        self.coordinator.renew_hydration_executor(self)


def coordination_for_session_factory(
    session_factory,
    *,
    owner_id: Optional[str] = None,
) -> Optional["PostgresRuntimeCoordination"]:
    """Return PostgreSQL coordination, leaving SQLite/local tests on local primitives."""
    bind = getattr(session_factory, "kw", {}).get("bind")
    if bind is None:
        try:
            db = session_factory()
            try:
                bind = db.get_bind()
            finally:
                db.close()
        except Exception:
            return None
    if getattr(getattr(bind, "dialect", None), "name", None) != "postgresql":
        return None
    return PostgresRuntimeCoordination(session_factory, owner_id=owner_id)


class PostgresRuntimeCoordination:
    """Small PostgreSQL coordination surface shared by API and hydration runtimes."""

    _ADMISSION_LOCK_KEY = 0x50524F43  # "PROC"

    def __init__(
        self,
        session_factory,
        *,
        owner_id: Optional[str] = None,
        foreground_lease_seconds: float = 30.0,
        resource_lease_seconds: float = 300.0,
        executor_lease_seconds: float = 300.0,
        poll_interval: float = 0.1,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
        self.owner_id = owner_id or uuid.uuid4().hex
        self.foreground_lease_seconds = float(foreground_lease_seconds)
        self.resource_lease_seconds = float(resource_lease_seconds)
        self.executor_lease_seconds = float(executor_lease_seconds)
        self.poll_interval = max(0.01, float(poll_interval))
        self._sleep = sleeper

    @classmethod
    def from_session(
        cls,
        db: Session,
        *,
        owner_id: Optional[str] = None,
        **kwargs,
    ) -> "PostgresRuntimeCoordination":
        factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
        return cls(factory, owner_id=owner_id, **kwargs)

    @contextmanager
    def _db(self):
        db = self._session_factory()
        try:
            yield db
        finally:
            db.close()

    @staticmethod
    def _raise_unavailable(action: str, exc: Exception) -> CoordinationUnavailable:
        return CoordinationUnavailable(f"PostgreSQL coordination failed during {action}: {exc}")

    def _lock_admission(self, db: Session) -> None:
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": self._ADMISSION_LOCK_KEY},
        )

    # ------------------------------------------------------------------
    # Foreground/background admission
    # ------------------------------------------------------------------

    @contextmanager
    def foreground(self):
        presence = self.register_foreground()
        try:
            yield presence
        finally:
            try:
                self.release_foreground(presence.presence_id)
            except CoordinationUnavailable:
                # A lost database cannot be repaired in-process; the lease expires.
                pass

    def register_foreground(self) -> ForegroundPresence:
        presence_id = f"{self.owner_id}:{uuid.uuid4().hex}"
        try:
            with self._db() as db, db.begin():
                self._lock_admission(db)
                db.execute(
                    text(
                        "DELETE FROM procurement_foreground_presence "
                        "WHERE lease_until <= CURRENT_TIMESTAMP"
                    )
                )
                db.execute(
                    text(
                        "INSERT INTO procurement_foreground_presence "
                        "(presence_id, owner_id, lease_until, updated_at) "
                        "VALUES (:presence_id, :owner_id, "
                        "CURRENT_TIMESTAMP + (:lease_seconds * INTERVAL '1 second'), "
                        "CURRENT_TIMESTAMP)"
                    ),
                    {
                        "presence_id": presence_id,
                        "owner_id": self.owner_id,
                        "lease_seconds": self.foreground_lease_seconds,
                    },
                )
        except Exception as exc:
            raise self._raise_unavailable("foreground registration", exc) from exc
        return ForegroundPresence(self, presence_id)

    def renew_foreground(self, presence_id: str) -> None:
        try:
            with self._db() as db, db.begin():
                result = db.execute(
                    text(
                        "UPDATE procurement_foreground_presence "
                        "SET lease_until = CURRENT_TIMESTAMP + "
                        "(:lease_seconds * INTERVAL '1 second'), "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE presence_id = :presence_id "
                        "AND lease_until > CURRENT_TIMESTAMP"
                    ),
                    {
                        "presence_id": presence_id,
                        "lease_seconds": self.foreground_lease_seconds,
                    },
                )
                if result.rowcount != 1:
                    raise CoordinationLeaseLost("foreground presence lease expired")
        except CoordinationLeaseLost:
            raise
        except Exception as exc:
            raise self._raise_unavailable("foreground renewal", exc) from exc

    def release_foreground(self, presence_id: str) -> None:
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "DELETE FROM procurement_foreground_presence "
                        "WHERE presence_id = :presence_id"
                    ),
                    {"presence_id": presence_id},
                )
        except Exception as exc:
            raise self._raise_unavailable("foreground release", exc) from exc

    def wait_for_background_admission(self) -> None:
        """Serialize the admission point with foreground registration.

        A foreground registered before this transaction commits blocks the new
        background unit. Once admitted, background I/O may finish even if a
        foreground arrives immediately afterwards.
        """
        while True:
            try:
                with self._db() as db, db.begin():
                    self._lock_admission(db)
                    db.execute(
                        text(
                            "DELETE FROM procurement_foreground_presence "
                            "WHERE lease_until <= CURRENT_TIMESTAMP"
                        )
                    )
                    row = db.execute(
                        text(
                            "SELECT COUNT(*) AS active_count, "
                            "COALESCE(EXTRACT(EPOCH FROM "
                            "(MIN(lease_until) - CURRENT_TIMESTAMP)), 0) AS remaining "
                            "FROM procurement_foreground_presence "
                            "WHERE lease_until > CURRENT_TIMESTAMP"
                        )
                    ).mappings().one()
                    active_count = int(row["active_count"])
                    remaining = max(0.0, float(row["remaining"] or 0.0))
                if active_count == 0:
                    return
            except Exception as exc:
                raise self._raise_unavailable("background admission", exc) from exc
            self._sleep(min(self.poll_interval, max(0.01, remaining)))

    # ------------------------------------------------------------------
    # Resource claims / fencing
    # ------------------------------------------------------------------

    def try_claim_resource(self, claim_key: str) -> Optional[ResourceClaim]:
        try:
            with self._db() as db, db.begin():
                row = db.execute(
                    text(
                        "INSERT INTO procurement_resource_claims "
                        "(claim_key, owner_id, fencing_token, lease_until, updated_at) "
                        "VALUES (:claim_key, :owner_id, 1, "
                        "CURRENT_TIMESTAMP + (:lease_seconds * INTERVAL '1 second'), "
                        "CURRENT_TIMESTAMP) "
                        "ON CONFLICT (claim_key) DO UPDATE SET "
                        "owner_id = EXCLUDED.owner_id, "
                        "fencing_token = CASE "
                        "WHEN procurement_resource_claims.owner_id = EXCLUDED.owner_id "
                        "THEN procurement_resource_claims.fencing_token "
                        "ELSE procurement_resource_claims.fencing_token + 1 END, "
                        "lease_until = EXCLUDED.lease_until, "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE procurement_resource_claims.lease_until <= CURRENT_TIMESTAMP "
                        "OR procurement_resource_claims.owner_id = EXCLUDED.owner_id "
                        "RETURNING fencing_token"
                    ),
                    {
                        "claim_key": claim_key,
                        "owner_id": self.owner_id,
                        "lease_seconds": self.resource_lease_seconds,
                    },
                ).mappings().first()
        except Exception as exc:
            raise self._raise_unavailable("resource claim", exc) from exc
        if row is None:
            return None
        return ResourceClaim(
            coordinator=self,
            claim_key=claim_key,
            owner_id=self.owner_id,
            fencing_token=int(row["fencing_token"]),
        )

    def wait_for_resource_claim(self, claim_key: str, timeout: Optional[float]) -> bool:
        """Return True when the owner released/expired; False on caller timeout."""
        started = time.monotonic()
        while True:
            try:
                with self._db() as db:
                    row = db.execute(
                        text(
                            "SELECT EXTRACT(EPOCH FROM "
                            "(lease_until - CURRENT_TIMESTAMP)) AS remaining "
                            "FROM procurement_resource_claims "
                            "WHERE claim_key = :claim_key "
                            "AND lease_until > CURRENT_TIMESTAMP"
                        ),
                        {"claim_key": claim_key},
                    ).mappings().first()
            except Exception as exc:
                raise self._raise_unavailable("resource wait", exc) from exc
            if row is None:
                return True
            if timeout is not None:
                elapsed = time.monotonic() - started
                if elapsed >= timeout:
                    return False
                caller_remaining = timeout - elapsed
            else:
                caller_remaining = None
            lease_remaining = max(0.0, float(row["remaining"] or 0.0))
            delay = min(self.poll_interval, max(0.01, lease_remaining))
            if caller_remaining is not None:
                delay = min(delay, max(0.0, caller_remaining))
                if delay <= 0:
                    return False
            self._sleep(delay)

    def renew_resource_claim(self, claim: ResourceClaim) -> None:
        try:
            with self._db() as db, db.begin():
                result = db.execute(
                    text(
                        "UPDATE procurement_resource_claims "
                        "SET lease_until = CURRENT_TIMESTAMP + "
                        "(:lease_seconds * INTERVAL '1 second'), "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE claim_key = :claim_key AND owner_id = :owner_id "
                        "AND fencing_token = :token "
                        "AND lease_until > CURRENT_TIMESTAMP"
                    ),
                    {
                        "claim_key": claim.claim_key,
                        "owner_id": claim.owner_id,
                        "token": claim.fencing_token,
                        "lease_seconds": self.resource_lease_seconds,
                    },
                )
                if result.rowcount != 1:
                    raise CoordinationLeaseLost(
                        f"resource claim lost for {claim.claim_key}"
                    )
        except CoordinationLeaseLost:
            raise
        except Exception as exc:
            raise self._raise_unavailable("resource renewal", exc) from exc

    def release_resource_claim(self, claim: ResourceClaim) -> None:
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "DELETE FROM procurement_resource_claims "
                        "WHERE claim_key = :claim_key AND owner_id = :owner_id "
                        "AND fencing_token = :token"
                    ),
                    {
                        "claim_key": claim.claim_key,
                        "owner_id": claim.owner_id,
                        "token": claim.fencing_token,
                    },
                )
        except Exception as exc:
            raise self._raise_unavailable("resource release", exc) from exc

    def assert_resource_claim(self, db: Session, claim: ResourceClaim) -> None:
        try:
            row = db.execute(
                text(
                    "SELECT fencing_token FROM procurement_resource_claims "
                    "WHERE claim_key = :claim_key AND owner_id = :owner_id "
                    "AND fencing_token = :token "
                    "AND lease_until > CURRENT_TIMESTAMP "
                    "FOR SHARE"
                ),
                {
                    "claim_key": claim.claim_key,
                    "owner_id": claim.owner_id,
                    "token": claim.fencing_token,
                },
            ).first()
        except Exception as exc:
            raise self._raise_unavailable("write fencing", exc) from exc
        if row is None:
            raise CoordinationLeaseLost(
                f"write rejected after resource lease loss for {claim.claim_key}"
            )

    # ------------------------------------------------------------------
    # Shared provider cooldown
    # ------------------------------------------------------------------

    def extend_provider_cooldown(self, provider_key: str, seconds: float) -> None:
        seconds = max(0.0, float(seconds))
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "INSERT INTO procurement_provider_cooldowns "
                        "(provider_key, cooldown_until, updated_at) "
                        "VALUES (:provider_key, "
                        "CURRENT_TIMESTAMP + (:seconds * INTERVAL '1 second'), "
                        "CURRENT_TIMESTAMP) "
                        "ON CONFLICT (provider_key) DO UPDATE SET "
                        "cooldown_until = GREATEST("
                        "procurement_provider_cooldowns.cooldown_until, "
                        "EXCLUDED.cooldown_until), "
                        "updated_at = CURRENT_TIMESTAMP"
                    ),
                    {"provider_key": provider_key, "seconds": seconds},
                )
        except Exception as exc:
            raise self._raise_unavailable("provider cooldown update", exc) from exc

    def provider_cooldown_remaining(self, provider_key: str) -> float:
        try:
            with self._db() as db:
                value = db.execute(
                    text(
                        "SELECT COALESCE(GREATEST(0, EXTRACT(EPOCH FROM "
                        "(cooldown_until - CURRENT_TIMESTAMP))), 0) "
                        "FROM procurement_provider_cooldowns "
                        "WHERE provider_key = :provider_key"
                    ),
                    {"provider_key": provider_key},
                ).scalar_one_or_none()
        except Exception as exc:
            raise self._raise_unavailable("provider cooldown read", exc) from exc
        return max(0.0, float(value or 0.0))

    def wait_for_provider_cooldown(
        self,
        provider_key: str,
        sleeper: Callable[[float], None],
    ) -> float:
        waited = 0.0
        while True:
            remaining = self.provider_cooldown_remaining(provider_key)
            if remaining <= 0:
                return waited
            sleeper(remaining)
            waited += remaining

    # ------------------------------------------------------------------
    # Hydration control / executor lease
    # ------------------------------------------------------------------

    def record_hydration_wake(
        self,
        db: Session,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
        candidate_workspace_id: Optional[str] = None,
    ) -> HydrationControlSnapshot:
        """Record one wake in the caller's transaction without committing it."""
        signal_type = "candidate_committed" if reason == "candidate_committed" else "wake"
        signal_workspace = candidate_workspace_id or active_workspace_id
        signal_key = (
            f"candidate:{candidate_workspace_id}"
            if candidate_workspace_id is not None
            else f"wake:{reason}"
        )
        try:
            row = db.execute(
                text(
                    "UPDATE hydration_runtime_control SET "
                    "requested_generation = requested_generation + 1, "
                    "priority_generation = priority_generation + "
                    "CASE WHEN CAST(:active_workspace_id AS VARCHAR) IS NULL "
                    "THEN 0 ELSE 1 END, "
                    "active_workspace_id = COALESCE("
                    "CAST(:active_workspace_id AS VARCHAR), active_workspace_id), "
                    "updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = 1 "
                    "RETURNING requested_generation"
                ),
                {"active_workspace_id": active_workspace_id},
            ).mappings().one()
            generation = int(row["requested_generation"])
            db.execute(
                text(
                    "INSERT INTO hydration_pending_signals "
                    "(signal_key, signal_type, generation, workspace_id, candidate_id, updated_at) "
                    "VALUES (:signal_key, :signal_type, :generation, :workspace_id, NULL, CURRENT_TIMESTAMP) "
                    "ON CONFLICT (signal_key) DO UPDATE SET "
                    "signal_type = EXCLUDED.signal_type, generation = EXCLUDED.generation, "
                    "workspace_id = EXCLUDED.workspace_id, updated_at = CURRENT_TIMESTAMP"
                ),
                {
                    "signal_key": signal_key,
                    "signal_type": signal_type,
                    "generation": generation,
                    "workspace_id": signal_workspace,
                },
            )
            return self._snapshot_from_db(db)
        except Exception as exc:
            raise self._raise_unavailable("hydration wake", exc) from exc

    def request_hydration_wake(
        self,
        *,
        reason: str,
        active_workspace_id: Optional[str] = None,
        candidate_workspace_id: Optional[str] = None,
    ) -> HydrationControlSnapshot:
        try:
            with self._db() as db, db.begin():
                return self.record_hydration_wake(
                    db,
                    reason=reason,
                    active_workspace_id=active_workspace_id,
                    candidate_workspace_id=candidate_workspace_id,
                )
        except Exception as exc:
            if isinstance(exc, CoordinationUnavailable):
                raise
            raise self._raise_unavailable("hydration wake", exc) from exc

    def pending_candidate_generation(self, workspace_id: str) -> Optional[int]:
        try:
            with self._db() as db:
                row = db.execute(
                    text(
                        "SELECT generation FROM hydration_pending_signals "
                        "WHERE signal_key = :signal_key"
                    ),
                    {"signal_key": f"candidate:{workspace_id}"},
                ).mappings().one_or_none()
                return int(row["generation"]) if row is not None else None
        except Exception as exc:
            raise self._raise_unavailable("candidate hydration signal lookup", exc) from exc

    def set_hydration_active_workspace(
        self,
        workspace_id: Optional[str],
    ) -> HydrationControlSnapshot:
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "active_workspace_id = :workspace_id, "
                        "priority_generation = priority_generation + 1, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = 1"
                    ),
                    {"workspace_id": workspace_id},
                )
                return self._snapshot_from_db(db)
        except Exception as exc:
            raise self._raise_unavailable("hydration active workspace", exc) from exc

    def set_hydration_focus(
        self,
        workspace_id: str,
        candidate_id: int,
    ) -> HydrationControlSnapshot:
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "active_workspace_id = :workspace_id, "
                        "focused_workspace_id = :workspace_id, "
                        "focused_candidate_id = :candidate_id, "
                        "priority_generation = priority_generation + 1, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = 1"
                    ),
                    {"workspace_id": workspace_id, "candidate_id": int(candidate_id)},
                )
                return self._snapshot_from_db(db)
        except Exception as exc:
            raise self._raise_unavailable("hydration focus", exc) from exc

    def clear_hydration_focus(self, workspace_id: str, candidate_id: int) -> bool:
        try:
            with self._db() as db, db.begin():
                result = db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "focused_workspace_id = NULL, focused_candidate_id = NULL, "
                        "priority_generation = priority_generation + 1, "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = 1 AND focused_workspace_id = :workspace_id "
                        "AND focused_candidate_id = :candidate_id"
                    ),
                    {"workspace_id": workspace_id, "candidate_id": int(candidate_id)},
                )
                return result.rowcount == 1
        except Exception as exc:
            raise self._raise_unavailable("hydration focus clear", exc) from exc

    def hydration_snapshot(self) -> HydrationControlSnapshot:
        try:
            with self._db() as db:
                return self._snapshot_from_db(db)
        except Exception as exc:
            raise self._raise_unavailable("hydration status", exc) from exc

    def _snapshot_from_db(self, db: Session) -> HydrationControlSnapshot:
        row = db.execute(
            text(
                "SELECT requested_generation, observed_generation, priority_generation, "
                "CASE WHEN lifecycle = 'draining' "
                "AND (executor_lease_until IS NULL OR executor_lease_until <= CURRENT_TIMESTAMP) "
                "THEN 'idle_deferred' ELSE lifecycle END AS effective_lifecycle, "
                "session_id, active_workspace_id, focused_workspace_id, "
                "focused_candidate_id, executor_owner, executor_token, "
                "CASE WHEN executor_lease_until > CURRENT_TIMESTAMP THEN TRUE ELSE FALSE END "
                "AS executor_lease_active "
                "FROM hydration_runtime_control WHERE id = 1"
            )
        ).mappings().one()
        return HydrationControlSnapshot(
            requested_generation=int(row["requested_generation"]),
            observed_generation=int(row["observed_generation"]),
            priority_generation=int(row["priority_generation"]),
            lifecycle=str(row["effective_lifecycle"]),
            session_id=row["session_id"],
            active_workspace_id=row["active_workspace_id"],
            focused_workspace_id=row["focused_workspace_id"],
            focused_candidate_id=row["focused_candidate_id"],
            executor_owner=row["executor_owner"],
            executor_token=int(row["executor_token"]),
            executor_lease_active=bool(row["executor_lease_active"]),
        )

    def claim_hydration_executor(
        self,
        *,
        session_id: str,
    ) -> Optional[HydrationExecutorLease]:
        try:
            with self._db() as db, db.begin():
                row = db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "executor_token = executor_token + 1, "
                        "executor_owner = :owner_id, "
                        "executor_lease_until = CURRENT_TIMESTAMP + "
                        "(:lease_seconds * INTERVAL '1 second'), "
                        "session_id = :session_id, lifecycle = 'draining', "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = 1 AND (executor_owner IS NULL "
                        "OR executor_lease_until <= CURRENT_TIMESTAMP) "
                        "RETURNING executor_token"
                    ),
                    {
                        "owner_id": self.owner_id,
                        "lease_seconds": self.executor_lease_seconds,
                        "session_id": session_id,
                    },
                ).mappings().first()
        except Exception as exc:
            raise self._raise_unavailable("hydration executor claim", exc) from exc
        if row is None:
            return None
        return HydrationExecutorLease(
            coordinator=self,
            owner_id=self.owner_id,
            fencing_token=int(row["executor_token"]),
            session_id=session_id,
        )

    def renew_hydration_executor(self, lease: HydrationExecutorLease) -> None:
        try:
            with self._db() as db, db.begin():
                result = db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "executor_lease_until = CURRENT_TIMESTAMP + "
                        "(:lease_seconds * INTERVAL '1 second'), "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = 1 AND executor_owner = :owner_id "
                        "AND executor_token = :token "
                        "AND executor_lease_until > CURRENT_TIMESTAMP"
                    ),
                    {
                        "owner_id": lease.owner_id,
                        "token": lease.fencing_token,
                        "lease_seconds": self.executor_lease_seconds,
                    },
                )
                if result.rowcount != 1:
                    raise CoordinationLeaseLost("hydration executor lease expired")
        except CoordinationLeaseLost:
            raise
        except Exception as exc:
            raise self._raise_unavailable("hydration executor renewal", exc) from exc

    def observe_hydration_control(
        self,
        lease: HydrationExecutorLease,
    ) -> HydrationControlSnapshot:
        lease.renew()
        return self.hydration_snapshot()

    def try_finish_hydration(
        self,
        lease: HydrationExecutorLease,
        *,
        observed_generation: int,
        lifecycle: str,
    ) -> bool:
        """Finish only if no wake arrived after the executor's empty check."""
        try:
            with self._db() as db, db.begin():
                row = db.execute(
                    text(
                        "SELECT requested_generation, executor_owner, executor_token, "
                        "executor_lease_until > CURRENT_TIMESTAMP AS lease_active "
                        "FROM hydration_runtime_control WHERE id = 1 FOR UPDATE"
                    )
                ).mappings().one()
                if (
                    row["executor_owner"] != lease.owner_id
                    or int(row["executor_token"]) != lease.fencing_token
                    or not bool(row["lease_active"])
                ):
                    raise CoordinationLeaseLost("hydration executor lost before idle transition")
                if int(row["requested_generation"]) != int(observed_generation):
                    return False
                db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET "
                        "observed_generation = :generation, lifecycle = :lifecycle, "
                        "executor_owner = NULL, executor_lease_until = NULL, "
                        "updated_at = CURRENT_TIMESTAMP WHERE id = 1"
                    ),
                    {"generation": int(observed_generation), "lifecycle": lifecycle},
                )
                db.execute(
                    text(
                        "DELETE FROM hydration_pending_signals "
                        "WHERE generation <= :generation"
                    ),
                    {"generation": int(observed_generation)},
                )
                return True
        except CoordinationLeaseLost:
            raise
        except Exception as exc:
            raise self._raise_unavailable("hydration idle transition", exc) from exc

    def abandon_hydration_executor(
        self,
        lease: HydrationExecutorLease,
        *,
        lifecycle: str = "idle_deferred",
    ) -> None:
        try:
            with self._db() as db, db.begin():
                db.execute(
                    text(
                        "UPDATE hydration_runtime_control SET lifecycle = :lifecycle, "
                        "executor_owner = NULL, executor_lease_until = NULL, "
                        "updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = 1 AND executor_owner = :owner_id "
                        "AND executor_token = :token"
                    ),
                    {
                        "lifecycle": lifecycle,
                        "owner_id": lease.owner_id,
                        "token": lease.fencing_token,
                    },
                )
        except Exception as exc:
            raise self._raise_unavailable("hydration executor release", exc) from exc

