from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Iterator, Mapping, Optional

import psycopg
from psycopg.rows import dict_row
from app.db.connectivity import connect_postgres

from app.procurement.cache_codec import (
    CACHE_VERSION,
    decode_payload,
    encode_payload,
    is_empty,
    legacy_source_type,
    project_legacy,
    versioned_source_type,
)


EDITAL_SEARCH_SUMMARY_KEYS = frozenset(
    {
        "local",
        "modalidade",
        "srp",
        "data_atualizacao",
        "valor_estimado",
        "valor_homologado",
        "sigiloso",
    }
)


def normalize_database_url(url: str) -> str:
    value = (url or "").strip()
    if value.startswith("postgresql+psycopg://"):
        return "postgresql://" + value[len("postgresql+psycopg://") :]
    if value.startswith("postgres://"):
        return "postgresql://" + value[len("postgres://") :]
    return value


def as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class CacheRecord:
    state: str
    data: Any
    fetched_at: Optional[datetime]
    attempted_at: Optional[datetime]
    error: Optional[str] = None
    is_empty: Optional[bool] = None
    legacy_projection: bool = False


@dataclass(frozen=True, slots=True)
class ControlSnapshot:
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


@dataclass(frozen=True, slots=True)
class ExecutorLease:
    owner_id: str
    fencing_token: int
    session_id: str


@dataclass(frozen=True, slots=True)
class ResourceClaim:
    claim_key: str
    owner_id: str
    fencing_token: int


class LeaseLost(RuntimeError):
    pass


class DirectHydrationStore:
    """Direct psycopg adapter for the standalone hydration process."""

    _ADMISSION_LOCK_KEY = 0x50524F43

    def __init__(
        self,
        database_url: str,
        *,
        owner_id: Optional[str] = None,
        resource_lease_seconds: float = 300.0,
        executor_lease_seconds: float = 300.0,
        poll_interval: float = 0.1,
    ) -> None:
        self.database_url = normalize_database_url(database_url)
        if not self.database_url.startswith("postgresql://"):
            raise ValueError("minimal hydrator requires PostgreSQL DATABASE_URL")
        self.owner_id = owner_id or uuid.uuid4().hex
        self.resource_lease_seconds = float(resource_lease_seconds)
        self.executor_lease_seconds = float(executor_lease_seconds)
        self.poll_interval = max(0.01, float(poll_interval))

    @contextmanager
    def connection(self):
        with connect_postgres(self.database_url, row_factory=dict_row) as conn:
            yield conn

    # ------------------------------------------------------------------
    # Hydration control / executor lease
    # ------------------------------------------------------------------

    def snapshot(self) -> ControlSnapshot:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT requested_generation, observed_generation, priority_generation,
                       CASE WHEN lifecycle = 'draining'
                                  AND (executor_lease_until IS NULL
                                       OR executor_lease_until <= CURRENT_TIMESTAMP)
                            THEN 'idle_deferred' ELSE lifecycle END AS effective_lifecycle,
                       session_id, active_workspace_id, focused_workspace_id,
                       focused_candidate_id, executor_owner, executor_token,
                       executor_lease_until > CURRENT_TIMESTAMP AS executor_lease_active
                FROM hydration_runtime_control WHERE id = 1
                """
            ).fetchone()
        if row is None:
            raise RuntimeError("hydration_runtime_control row is missing")
        return ControlSnapshot(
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

    def pending_signal_count(self) -> int:
        with self.connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM hydration_pending_signals").fetchone()
            return int(row["n"] if row else 0)

    def claim_executor(self, session_id: str) -> Optional[ExecutorLease]:
        with self.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                UPDATE hydration_runtime_control SET
                    executor_token = executor_token + 1,
                    executor_owner = %(owner_id)s,
                    executor_lease_until = CURRENT_TIMESTAMP
                        + (%(lease_seconds)s * INTERVAL '1 second'),
                    session_id = %(session_id)s,
                    lifecycle = 'draining',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1 AND (
                    executor_owner IS NULL OR executor_lease_until <= CURRENT_TIMESTAMP
                )
                RETURNING executor_token
                """,
                {
                    "owner_id": self.owner_id,
                    "lease_seconds": self.executor_lease_seconds,
                    "session_id": session_id,
                },
            ).fetchone()
        if row is None:
            return None
        return ExecutorLease(self.owner_id, int(row["executor_token"]), session_id)

    def renew_executor(self, lease: ExecutorLease) -> None:
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE hydration_runtime_control SET
                    executor_lease_until = CURRENT_TIMESTAMP
                        + (%(lease_seconds)s * INTERVAL '1 second'),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1 AND executor_owner = %(owner_id)s
                  AND executor_token = %(token)s
                  AND executor_lease_until > CURRENT_TIMESTAMP
                """,
                {
                    "owner_id": lease.owner_id,
                    "token": lease.fencing_token,
                    "lease_seconds": self.executor_lease_seconds,
                },
            )
            if result.rowcount != 1:
                raise LeaseLost("hydration executor lease expired")

    def observe_executor(self, lease: ExecutorLease) -> ControlSnapshot:
        self.renew_executor(lease)
        return self.snapshot()

    def try_finish(
        self,
        lease: ExecutorLease,
        *,
        observed_generation: int,
        lifecycle: str,
    ) -> bool:
        with self.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                SELECT requested_generation, executor_owner, executor_token,
                       executor_lease_until > CURRENT_TIMESTAMP AS lease_active
                FROM hydration_runtime_control WHERE id = 1 FOR UPDATE
                """
            ).fetchone()
            if (
                row is None
                or row["executor_owner"] != lease.owner_id
                or int(row["executor_token"]) != lease.fencing_token
                or not bool(row["lease_active"])
            ):
                raise LeaseLost("hydration executor lost before idle transition")
            if int(row["requested_generation"]) != int(observed_generation):
                return False
            conn.execute(
                """
                UPDATE hydration_runtime_control SET
                    observed_generation = %(generation)s,
                    lifecycle = %(lifecycle)s,
                    executor_owner = NULL,
                    executor_lease_until = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                {"generation": int(observed_generation), "lifecycle": lifecycle},
            )
            conn.execute(
                "DELETE FROM hydration_pending_signals WHERE generation <= %(generation)s",
                {"generation": int(observed_generation)},
            )
            return True

    def abandon_executor(
        self,
        lease: ExecutorLease,
        *,
        lifecycle: str = "idle_deferred",
    ) -> None:
        with self.connection() as conn, conn.transaction():
            conn.execute(
                """
                UPDATE hydration_runtime_control SET
                    lifecycle = %(lifecycle)s,
                    executor_owner = NULL,
                    executor_lease_until = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1 AND executor_owner = %(owner_id)s
                  AND executor_token = %(token)s
                """,
                {
                    "lifecycle": lifecycle,
                    "owner_id": lease.owner_id,
                    "token": lease.fencing_token,
                },
            )

    # ------------------------------------------------------------------
    # Foreground priority / resource claims
    # ------------------------------------------------------------------

    def wait_for_background_admission(self) -> None:
        while True:
            with self.connection() as conn, conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (self._ADMISSION_LOCK_KEY,))
                conn.execute(
                    "DELETE FROM procurement_foreground_presence WHERE lease_until <= CURRENT_TIMESTAMP"
                )
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS active_count,
                           COALESCE(EXTRACT(EPOCH FROM
                             (MIN(lease_until) - CURRENT_TIMESTAMP)), 0) AS remaining
                    FROM procurement_foreground_presence
                    WHERE lease_until > CURRENT_TIMESTAMP
                    """
                ).fetchone()
            if row is None or int(row["active_count"]) == 0:
                return
            remaining = max(0.0, float(row["remaining"] or 0.0))
            time.sleep(min(self.poll_interval, max(0.01, remaining)))

    def try_claim_resource(self, claim_key: str) -> Optional[ResourceClaim]:
        with self.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                INSERT INTO procurement_resource_claims
                    (claim_key, owner_id, fencing_token, lease_until, updated_at)
                VALUES (
                    %(claim_key)s, %(owner_id)s, 1,
                    CURRENT_TIMESTAMP + (%(lease_seconds)s * INTERVAL '1 second'),
                    CURRENT_TIMESTAMP
                )
                ON CONFLICT (claim_key) DO UPDATE SET
                    owner_id = EXCLUDED.owner_id,
                    fencing_token = CASE
                        WHEN procurement_resource_claims.owner_id = EXCLUDED.owner_id
                        THEN procurement_resource_claims.fencing_token
                        ELSE procurement_resource_claims.fencing_token + 1
                    END,
                    lease_until = EXCLUDED.lease_until,
                    updated_at = CURRENT_TIMESTAMP
                WHERE procurement_resource_claims.lease_until <= CURRENT_TIMESTAMP
                   OR procurement_resource_claims.owner_id = EXCLUDED.owner_id
                RETURNING fencing_token
                """,
                {
                    "claim_key": claim_key,
                    "owner_id": self.owner_id,
                    "lease_seconds": self.resource_lease_seconds,
                },
            ).fetchone()
        if row is None:
            return None
        return ResourceClaim(claim_key, self.owner_id, int(row["fencing_token"]))

    def wait_for_resource_claim(self, claim_key: str, timeout: Optional[float]) -> bool:
        started = time.monotonic()
        while True:
            with self.connection() as conn:
                row = conn.execute(
                    """
                    SELECT EXTRACT(EPOCH FROM
                        (lease_until - CURRENT_TIMESTAMP)) AS remaining
                    FROM procurement_resource_claims
                    WHERE claim_key = %(claim_key)s
                      AND lease_until > CURRENT_TIMESTAMP
                    """,
                    {"claim_key": claim_key},
                ).fetchone()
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
            time.sleep(delay)

    def renew_resource_claim(self, claim: ResourceClaim) -> None:
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE procurement_resource_claims SET
                    lease_until = CURRENT_TIMESTAMP
                        + (%(lease_seconds)s * INTERVAL '1 second'),
                    updated_at = CURRENT_TIMESTAMP
                WHERE claim_key = %(claim_key)s
                  AND owner_id = %(owner_id)s
                  AND fencing_token = %(token)s
                  AND lease_until > CURRENT_TIMESTAMP
                """,
                {
                    "claim_key": claim.claim_key,
                    "owner_id": claim.owner_id,
                    "token": claim.fencing_token,
                    "lease_seconds": self.resource_lease_seconds,
                },
            )
            if result.rowcount != 1:
                raise LeaseLost(f"resource claim lost for {claim.claim_key}")

    def release_resource_claim(self, claim: ResourceClaim) -> None:
        with self.connection() as conn, conn.transaction():
            conn.execute(
                """
                DELETE FROM procurement_resource_claims
                WHERE claim_key = %(claim_key)s
                  AND owner_id = %(owner_id)s
                  AND fencing_token = %(token)s
                """,
                {
                    "claim_key": claim.claim_key,
                    "owner_id": claim.owner_id,
                    "token": claim.fencing_token,
                },
            )

    @staticmethod
    def _assert_claim(conn, claim: ResourceClaim) -> None:
        row = conn.execute(
            """
            SELECT fencing_token FROM procurement_resource_claims
            WHERE claim_key = %(claim_key)s
              AND owner_id = %(owner_id)s
              AND fencing_token = %(token)s
              AND lease_until > CURRENT_TIMESTAMP
            FOR SHARE
            """,
            {
                "claim_key": claim.claim_key,
                "owner_id": claim.owner_id,
                "token": claim.fencing_token,
            },
        ).fetchone()
        if row is None:
            raise LeaseLost(f"write rejected after resource lease loss for {claim.claim_key}")

    # ------------------------------------------------------------------
    # Shared PNCP cooldown
    # ------------------------------------------------------------------

    def extend_provider_cooldown(self, seconds: float) -> None:
        seconds = max(0.0, float(seconds))
        with self.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO procurement_provider_cooldowns
                    (provider_key, cooldown_until, updated_at)
                VALUES (
                    'pncp', CURRENT_TIMESTAMP + (%(seconds)s * INTERVAL '1 second'),
                    CURRENT_TIMESTAMP
                )
                ON CONFLICT (provider_key) DO UPDATE SET
                    cooldown_until = GREATEST(
                        procurement_provider_cooldowns.cooldown_until,
                        EXCLUDED.cooldown_until
                    ),
                    updated_at = CURRENT_TIMESTAMP
                """,
                {"seconds": seconds},
            )

    def provider_cooldown_remaining(self) -> float:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(GREATEST(0, EXTRACT(EPOCH FROM
                    (cooldown_until - CURRENT_TIMESTAMP))), 0) AS remaining
                FROM procurement_provider_cooldowns WHERE provider_key = 'pncp'
                """
            ).fetchone()
        return max(0.0, float(row["remaining"] if row else 0.0))

    def wait_for_provider_cooldown(self) -> float:
        waited = 0.0
        while True:
            remaining = self.provider_cooldown_remaining()
            if remaining <= 0:
                return waited
            time.sleep(remaining)
            waited += remaining

    # ------------------------------------------------------------------
    # Selection projections
    # ------------------------------------------------------------------

    def workspace_order(self, active_workspace_id: Optional[str]) -> list[str]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT w.id
                FROM workspaces w
                WHERE w.deleted_at IS NULL AND EXISTS (
                    SELECT 1 FROM workspace_candidates c
                    WHERE c.workspace_id = w.id
                      AND c.merged_into_candidate_id IS NULL
                )
                ORDER BY w.updated_at DESC, w.id ASC
                """
            ).fetchall()
        ordered = [str(row["id"]) for row in rows]
        if active_workspace_id and active_workspace_id in ordered:
            ordered.remove(active_workspace_id)
            ordered.insert(0, active_workspace_id)
        return ordered

    def list_candidates(self, workspace_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, numero_controle_pncp
                FROM workspace_candidates
                WHERE workspace_id = %(workspace_id)s
                  AND EXISTS (SELECT 1 FROM workspaces w WHERE w.id = workspace_id AND w.deleted_at IS NULL)
                  AND merged_into_candidate_id IS NULL
                ORDER BY es_rank ASC NULLS LAST, id ASC
                """,
                {"workspace_id": workspace_id},
            ).fetchall()
            candidate_ids = [int(row["id"]) for row in rows]
        rich_ids: set[int] = set()
        for offset in range(0, len(candidate_ids), 256):
            chunk = candidate_ids[offset : offset + 256]
            if not chunk:
                continue
            with self.connection() as conn:
                occurrence_rows = conn.execute(
                    """
                    SELECT candidate_id, payload_json
                    FROM candidate_discovery_occurrences
                    WHERE candidate_id = ANY(%(candidate_ids)s)
                      AND source_type = 'edital'
                    """,
                    {"candidate_ids": chunk},
                ).fetchall()
            for occurrence in occurrence_rows:
                try:
                    payload = json.loads(occurrence["payload_json"] or "{}")
                except (TypeError, ValueError):
                    continue
                if isinstance(payload, dict) and EDITAL_SEARCH_SUMMARY_KEYS.issubset(payload):
                    rich_ids.add(int(occurrence["candidate_id"]))
        return [
            {
                "id": int(row["id"]),
                "workspace_id": str(row["workspace_id"]),
                "numero_controle_pncp": str(row["numero_controle_pncp"]),
                "edital_search_summary_complete": int(row["id"]) in rich_ids,
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Procurement cache
    # ------------------------------------------------------------------

    def read_state_batch(
        self,
        numeros_controle_pncp: Iterable[str],
        kinds: Iterable[str],
    ) -> Mapping[tuple[str, str], Optional[CacheRecord]]:
        ncps = list(dict.fromkeys(numeros_controle_pncp))
        kinds = list(dict.fromkeys(kinds))
        if not ncps or not kinds:
            return {}
        source_to_kind = {versioned_source_type(kind): kind for kind in kinds}
        result: dict[tuple[str, str], Optional[CacheRecord]] = {}
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT numero_controle_pncp, source_type, cache_version,
                       cache_state, cache_fetched_at, cache_attempted_at,
                       cache_is_empty, dados_json, updated_at
                FROM cache_contratacoes
                WHERE numero_controle_pncp = ANY(%(ncps)s)
                  AND source_type = ANY(%(source_types)s)
                """,
                {"ncps": ncps, "source_types": list(source_to_kind)},
            ).fetchall()
        for row in rows:
            kind = source_to_kind.get(row["source_type"])
            if kind is None:
                continue
            state = row["cache_state"]
            if (
                row["cache_version"] == CACHE_VERSION
                and state in {"success", "stale", "failed"}
                and row["cache_is_empty"] is not None
            ):
                result[(str(row["numero_controle_pncp"]), kind)] = CacheRecord(
                    state=str(state),
                    data=None,
                    fetched_at=as_utc(row["cache_fetched_at"]),
                    attempted_at=as_utc(row["cache_attempted_at"]),
                    is_empty=bool(row["cache_is_empty"]),
                )
                continue

            # Older v1 rows may not yet have the derived state columns. Decode
            # the already-fetched JSON in this batch rather than opening one
            # connection/query per missing resource.
            decoded = decode_payload(row["dados_json"])
            if decoded is not None:
                result[(str(row["numero_controle_pncp"]), kind)] = CacheRecord(
                    state=str(decoded["state"]),
                    data=None,
                    fetched_at=decoded["fetched_at"],
                    attempted_at=decoded["attempted_at"],
                    error=decoded["error"],
                    is_empty=is_empty(decoded["data"]),
                )

        missing = [
            (ncp, kind)
            for ncp in ncps
            for kind in kinds
            if (ncp, kind) not in result
        ]
        legacy_types = sorted(
            {
                legacy
                for _ncp, kind in missing
                if (legacy := legacy_source_type(kind)) is not None
            }
        )
        legacy_rows: dict[tuple[str, str], dict[str, Any]] = {}
        if legacy_types:
            with self.connection() as conn:
                rows = conn.execute(
                    """
                    SELECT numero_controle_pncp, source_type, dados_json, updated_at
                    FROM cache_contratacoes
                    WHERE numero_controle_pncp = ANY(%(ncps)s)
                      AND source_type = ANY(%(source_types)s)
                    """,
                    {"ncps": ncps, "source_types": legacy_types},
                ).fetchall()
            legacy_rows = {
                (str(row["numero_controle_pncp"]), str(row["source_type"])): row
                for row in rows
            }
        for ncp, kind in missing:
            legacy = legacy_source_type(kind)
            row = legacy_rows.get((ncp, legacy)) if legacy else None
            result[(ncp, kind)] = self._decode_legacy_row(kind, row)
        return result

    def read_cache(self, numero_controle_pncp: str, kind: str) -> Optional[CacheRecord]:
        current_source = versioned_source_type(kind)
        legacy_source = legacy_source_type(kind)
        sources = [current_source] + ([legacy_source] if legacy_source else [])
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT source_type, dados_json, cache_version, cache_state,
                       cache_fetched_at, cache_attempted_at, cache_is_empty, updated_at
                FROM cache_contratacoes
                WHERE numero_controle_pncp = %(ncp)s
                  AND source_type = ANY(%(sources)s)
                """,
                {"ncp": numero_controle_pncp, "sources": sources},
            ).fetchall()
        by_source = {str(row["source_type"]): row for row in rows}
        current = by_source.get(current_source)
        if current is not None:
            decoded = decode_payload(current["dados_json"])
            if decoded is not None:
                return CacheRecord(
                    state=str(decoded["state"]),
                    data=decoded["data"],
                    fetched_at=decoded["fetched_at"],
                    attempted_at=decoded["attempted_at"],
                    error=decoded["error"],
                    is_empty=is_empty(decoded["data"]),
                )
        return self._decode_legacy_row(kind, by_source.get(legacy_source) if legacy_source else None)

    @staticmethod
    def _decode_legacy_row(kind: str, row: Optional[Mapping[str, Any]]) -> Optional[CacheRecord]:
        if row is None:
            return None
        try:
            payload = json.loads(row["dados_json"])
        except (TypeError, ValueError):
            return None
        data = project_legacy(kind, payload)
        if data is None:
            return None
        updated_at = as_utc(row["updated_at"])
        return CacheRecord(
            state="success",
            data=data,
            fetched_at=updated_at,
            attempted_at=updated_at,
            is_empty=is_empty(data),
            legacy_projection=True,
        )

    def write_success(
        self,
        numero_controle_pncp: str,
        kind: str,
        data: Any,
        *,
        attempted_at: datetime,
        fetched_at: datetime,
        claim: ResourceClaim,
    ) -> CacheRecord:
        record = CacheRecord(
            "success",
            data,
            as_utc(fetched_at),
            as_utc(attempted_at),
            is_empty=is_empty(data),
        )
        source_type = versioned_source_type(kind)
        with self.connection() as conn, conn.transaction():
            self._assert_claim(conn, claim)
            existing_row = conn.execute(
                """
                SELECT dados_json FROM cache_contratacoes
                WHERE numero_controle_pncp = %(ncp)s AND source_type = %(source_type)s
                FOR UPDATE
                """,
                {"ncp": numero_controle_pncp, "source_type": source_type},
            ).fetchone()
            if existing_row is not None:
                decoded = decode_payload(existing_row["dados_json"])
                if (
                    decoded is not None
                    and decoded["state"] == "success"
                    and decoded["fetched_at"] is not None
                    and as_utc(decoded["fetched_at"]) > as_utc(fetched_at)
                ):
                    return CacheRecord(
                        "success",
                        decoded["data"],
                        decoded["fetched_at"],
                        decoded["attempted_at"],
                        decoded["error"],
                        is_empty(decoded["data"]),
                    )
            self._upsert_cache(conn, numero_controle_pncp, source_type, record)
        return record

    def write_failure(
        self,
        numero_controle_pncp: str,
        kind: str,
        *,
        attempted_at: datetime,
        error: str,
        prior: Optional[CacheRecord],
        claim: ResourceClaim,
    ) -> CacheRecord:
        source_type = versioned_source_type(kind)
        with self.connection() as conn, conn.transaction():
            self._assert_claim(conn, claim)
            existing_row = conn.execute(
                """
                SELECT dados_json FROM cache_contratacoes
                WHERE numero_controle_pncp = %(ncp)s AND source_type = %(source_type)s
                FOR UPDATE
                """,
                {"ncp": numero_controle_pncp, "source_type": source_type},
            ).fetchone()
            current = None
            if existing_row is not None:
                decoded = decode_payload(existing_row["dados_json"])
                if decoded is not None:
                    current = CacheRecord(
                        decoded["state"],
                        decoded["data"],
                        decoded["fetched_at"],
                        decoded["attempted_at"],
                        decoded["error"],
                        is_empty(decoded["data"]),
                    )
            effective = current or prior
            attempted_at = as_utc(attempted_at) or datetime.now(timezone.utc)
            if (
                current is not None
                and current.state == "success"
                and current.fetched_at is not None
                and as_utc(current.fetched_at) >= attempted_at
            ):
                return current
            if effective is not None and (
                effective.state == "success" or effective.data is not None
            ):
                record = CacheRecord(
                    "stale",
                    effective.data,
                    effective.fetched_at,
                    attempted_at,
                    error,
                    effective.is_empty,
                )
            else:
                record = CacheRecord("failed", None, None, attempted_at, error, None)
            self._upsert_cache(conn, numero_controle_pncp, source_type, record)
            return record

    @staticmethod
    def _upsert_cache(conn, ncp: str, source_type: str, record: CacheRecord) -> None:
        payload = encode_payload(
            state=record.state,
            data=record.data,
            fetched_at=record.fetched_at,
            attempted_at=record.attempted_at,
            error=record.error,
        )
        conn.execute(
            """
            INSERT INTO cache_contratacoes (
                numero_controle_pncp, source_type, dados_json,
                cache_version, cache_state, cache_fetched_at,
                cache_attempted_at, cache_is_empty, updated_at
            ) VALUES (
                %(ncp)s, %(source_type)s, %(payload)s,
                %(version)s, %(state)s, %(fetched_at)s,
                %(attempted_at)s, %(is_empty)s, %(updated_at)s
            )
            ON CONFLICT (numero_controle_pncp, source_type) DO UPDATE SET
                dados_json = EXCLUDED.dados_json,
                cache_version = EXCLUDED.cache_version,
                cache_state = EXCLUDED.cache_state,
                cache_fetched_at = EXCLUDED.cache_fetched_at,
                cache_attempted_at = EXCLUDED.cache_attempted_at,
                cache_is_empty = EXCLUDED.cache_is_empty,
                updated_at = EXCLUDED.updated_at
            """,
            {
                "ncp": ncp,
                "source_type": source_type,
                "payload": payload,
                "version": CACHE_VERSION,
                "state": record.state,
                "fetched_at": record.fetched_at,
                "attempted_at": record.attempted_at,
                "is_empty": (
                    record.is_empty
                    if record.is_empty is not None
                    else is_empty(record.data)
                ),
                "updated_at": record.attempted_at or record.fetched_at,
            },
        )

    # ------------------------------------------------------------------
    # Workspace projection
    # ------------------------------------------------------------------

    def apply_projection(
        self,
        workspace_id: str,
        candidate_id: int,
        hydration: Mapping[str, Any],
    ) -> bool:
        with self.connection() as conn, conn.transaction():
            workspace = conn.execute(
                "SELECT id FROM workspaces WHERE id = %(workspace_id)s AND deleted_at IS NULL FOR UPDATE",
                {"workspace_id": workspace_id},
            ).fetchone()
            if workspace is None:
                return False
            row = conn.execute(
                """
                SELECT metadata_json, metadata_fetched_at, arquivos_json,
                       arquivos_fetched_at, valor_estimado, valor_homologado, sigiloso
                FROM workspace_candidates
                WHERE id = %(candidate_id)s
                  AND workspace_id = %(workspace_id)s
                  AND merged_into_candidate_id IS NULL
                FOR UPDATE
                """,
                {"candidate_id": int(candidate_id), "workspace_id": workspace_id},
            ).fetchone()
            if row is None:
                return False

            updates: dict[str, Any] = {}
            metadata_result = hydration.get("metadata")
            items_result = hydration.get("items")
            usable = {"fresh", "empty", "stale"}
            try:
                metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else {}
            except (TypeError, ValueError):
                metadata = {}
            if not isinstance(metadata, dict):
                metadata = {}

            if metadata_result is not None and metadata_result.state in usable:
                incoming = metadata_result.data if isinstance(metadata_result.data, dict) else {}
                incoming = dict(incoming)
                incoming.pop("itens", None)
                metadata.update(incoming)
                if metadata_result.fetched_at is not None:
                    updates["metadata_fetched_at"] = metadata_result.fetched_at
            if items_result is not None and items_result.state in usable:
                incoming_items = items_result.data if isinstance(items_result.data, list) else []
                existing_items = metadata.get("itens") if isinstance(metadata.get("itens"), list) else []
                if incoming_items or not existing_items:
                    metadata["itens"] = incoming_items

            if (
                metadata_result is not None and metadata_result.state in usable
            ) or (items_result is not None and items_result.state in usable):
                updates["metadata_json"] = json.dumps(metadata, ensure_ascii=False)
                estimated = metadata.get("valorTotalEstimado")
                if estimated is None:
                    calculated = sum(
                        (item.get("valorUnitarioEstimado") or 0.0)
                        * (item.get("quantidade") or 1.0)
                        for item in metadata.get("itens", [])
                        if isinstance(item, dict) and item.get("valorUnitarioEstimado")
                    )
                    estimated = calculated if calculated else None
                if estimated is not None and row["valor_estimado"] is None:
                    updates["valor_estimado"] = estimated
                homologated = metadata.get("valorTotalHomologado")
                if homologated is not None and row["valor_homologado"] is None:
                    updates["valor_homologado"] = homologated
                if metadata.get("sigiloso"):
                    updates["sigiloso"] = True

            files_result = hydration.get("contratacao_files")
            if files_result is not None and files_result.state in usable:
                files = files_result.data if isinstance(files_result.data, list) else []
                try:
                    existing_files = json.loads(row["arquivos_json"]) if row["arquivos_json"] else []
                except (TypeError, ValueError):
                    existing_files = []
                if not isinstance(existing_files, list):
                    existing_files = []
                if files or not existing_files:
                    updates["arquivos_json"] = json.dumps(files, ensure_ascii=False)
                    if files_result.fetched_at is not None:
                        updates["arquivos_fetched_at"] = files_result.fetched_at

            if updates:
                assignments = ", ".join(f"{column} = %({column})s" for column in updates)
                conn.execute(
                    f"UPDATE workspace_candidates SET {assignments} "
                    "WHERE id = %(candidate_id)s AND workspace_id = %(workspace_id)s",
                    {
                        **updates,
                        "candidate_id": int(candidate_id),
                        "workspace_id": workspace_id,
                    },
                )
            return True
