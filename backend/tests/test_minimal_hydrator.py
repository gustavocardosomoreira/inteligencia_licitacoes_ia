from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import threading
from types import SimpleNamespace

import psycopg
import pytest

from app.hydration_selection import ResourceSnapshot
from app.minimal_hydrator.db import CacheRecord, ControlSnapshot, ExecutorLease
from app.minimal_hydrator.pncp_http import MinimalPNCPClient
from app.minimal_hydrator.runtime import ALL_RESOURCES, MinimalHydrationRuntime
from app.procurement.cache_codec import decode_payload, encode_payload, project_legacy


NCP = "00000000000191-1-000001/2026"


def snapshot(**overrides):
    values = {
        "requested_generation": 1,
        "observed_generation": 0,
        "priority_generation": 1,
        "lifecycle": "draining",
        "session_id": "session",
        "active_workspace_id": "ws-active",
        "focused_workspace_id": None,
        "focused_candidate_id": None,
        "executor_owner": "owner",
        "executor_token": 1,
        "executor_lease_active": True,
    }
    values.update(overrides)
    return ControlSnapshot(**values)


def test_cache_codec_roundtrips_v1_and_preserves_legacy_projection_shapes():
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    raw = encode_payload(
        state="success",
        data={"objetoCompra": "Notebook"},
        fetched_at=now,
        attempted_at=now,
        error=None,
    )

    decoded = decode_payload(raw)

    assert decoded == {
        "state": "success",
        "data": {"objetoCompra": "Notebook"},
        "fetched_at": now,
        "attempted_at": now,
        "error": None,
    }
    assert project_legacy(
        "metadata",
        {"objetoCompra": "Notebook", "itens": [{"numeroItem": 1}]},
    ) == {"objetoCompra": "Notebook"}
    assert project_legacy(
        "items",
        {"objetoCompra": "Notebook", "itens": [{"numeroItem": 1}]},
    ) == [{"numeroItem": 1}]


def test_minimal_runtime_classifies_normal_and_empty_cache_with_existing_ttls():
    runtime = MinimalHydrationRuntime(SimpleNamespace())
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)

    fresh = CacheRecord("success", {"x": 1}, now - timedelta(days=89), now, is_empty=False)
    expired = CacheRecord("success", {"x": 1}, now - timedelta(days=91), now, is_empty=False)
    empty_fresh = CacheRecord("success", [], now - timedelta(minutes=4), now, is_empty=True)
    empty_expired = CacheRecord("success", [], now - timedelta(minutes=6), now, is_empty=True)

    assert runtime._classify_record(fresh, now=now)[0] == "fresh"
    assert runtime._classify_record(expired, now=now)[0] == "stale"
    assert runtime._classify_record(empty_fresh, now=now)[0] == "empty"
    assert runtime._classify_record(empty_expired, now=now)[0] == "stale"


class SelectionStore:
    def __init__(self):
        self.order_calls = []
        self.rows = {
            "ws-active": [
                {
                    "id": 2,
                    "workspace_id": "ws-active",
                    "numero_controle_pncp": "00000000000191-1-000002/2026",
                    "edital_search_summary_complete": False,
                },
                {
                    "id": 1,
                    "workspace_id": "ws-active",
                    "numero_controle_pncp": NCP,
                    "edital_search_summary_complete": False,
                },
            ],
            "ws-other": [
                {
                    "id": 3,
                    "workspace_id": "ws-other",
                    "numero_controle_pncp": "00000000000191-1-000003/2026",
                    "edital_search_summary_complete": False,
                }
            ],
        }

    def workspace_order(self, active_workspace_id):
        self.order_calls.append(active_workspace_id)
        return [active_workspace_id, "ws-other"]

    def list_candidates(self, workspace_id):
        return self.rows[workspace_id]

    def read_state_batch(self, ncps, kinds):
        return {(ncp, kind): None for ncp in list(ncps) for kind in kinds}


def test_minimal_runtime_prioritizes_active_workspace_and_focused_candidate():
    store = SelectionStore()
    runtime = MinimalHydrationRuntime(store)
    control = snapshot(
        focused_workspace_id="ws-active",
        focused_candidate_id=1,
    )

    work = runtime._next_work(control)

    assert work.workspace_id == "ws-active"
    assert work.candidate_id == 1
    assert work.track == "metadata"
    assert work.resources == ("metadata",)
    assert work.focused_priority is True
    assert store.order_calls == ["ws-active"]


class ClaimStore:
    def __init__(self):
        self.claim_keys = []
        self.successes = []
        self.released = []

    def read_cache(self, _ncp, _kind):
        return None

    def try_claim_resource(self, claim_key):
        self.claim_keys.append(claim_key)
        return SimpleNamespace(claim_key=claim_key)

    def renew_resource_claim(self, _claim):
        return None

    def write_success(self, ncp, kind, data, *, attempted_at, fetched_at, claim):
        self.successes.append((ncp, kind, data, claim.claim_key))
        return CacheRecord("success", data, fetched_at, attempted_at, is_empty=data in (None, [], {}))

    def write_failure(self, *args, **kwargs):
        raise AssertionError("unexpected write_failure")

    def release_resource_claim(self, claim):
        self.released.append(claim.claim_key)


class ClaimClient:
    def __init__(self):
        self.calls = []

    def fetch(self, _ncp, kind):
        self.calls.append((_ncp, kind))
        return {"kind": kind}


class DrainStore(ClaimStore):
    """In-memory DB boundary for a full public wake/drain, with one pending resource."""

    def __init__(self):
        super().__init__()
        self.control = snapshot()
        self.finished = threading.Event()
        self.projected = {}
        now = datetime.now(timezone.utc)
        self.cache = {
            kind: CacheRecord("success", [], now, now, is_empty=True)
            for kind in ALL_RESOURCES if kind != "metadata"
        }

    def snapshot(self):
        return self.control

    def claim_executor(self, session_id):
        return ExecutorLease("owner", 1, session_id)

    def observe_executor(self, lease):
        return self.control

    def workspace_order(self, active_workspace_id):
        return ["ws-active"]

    def list_candidates(self, workspace_id):
        return [{"id": 1, "numero_controle_pncp": NCP, "edital_search_summary_complete": False}]

    def read_state_batch(self, ncps, kinds):
        return {(ncp, kind): self.cache.get(kind) for ncp in ncps for kind in kinds}

    def read_cache(self, ncp, kind):
        return self.cache.get(kind)

    def write_success(self, ncp, kind, *args, **kwargs):
        record = super().write_success(ncp, kind, *args, **kwargs)
        self.cache[kind] = record
        return record

    def wait_for_background_admission(self):
        pass

    def apply_projection(self, workspace_id, candidate_id, hydration):
        self.projected.update({kind: result.data for kind, result in hydration.items()})
        return True

    def try_finish(self, lease, *, observed_generation, lifecycle):
        self.control = replace(self.control, observed_generation=observed_generation, lifecycle=lifecycle)
        self.finished.set()
        return True

    def abandon_executor(self, lease, *, lifecycle):
        self.control = replace(self.control, lifecycle=lifecycle)
        self.finished.set()


@pytest.mark.parametrize("source_failed", [False, True])
def test_drain_retries_projection_before_consuming_wake_without_refetching_pncp(source_failed):
    class FlakyProjectionStore(DrainStore):
        def __init__(self):
            super().__init__()
            self.projection_attempts = 0

        def apply_projection(self, *args, **kwargs):
            self.projection_attempts += 1
            if self.projection_attempts == 1:
                raise psycopg.OperationalError("connection lost before projection")
            return super().apply_projection(*args, **kwargs)

        def write_failure(self, ncp, kind, *, attempted_at, error, prior, claim):
            return CacheRecord("failed", None, None, attempted_at, error=error)

    class Client(ClaimClient):
        def fetch(self, ncp, kind):
            result = super().fetch(ncp, kind)
            if source_failed:
                raise ValueError("PNCP source unavailable")
            return result

    store = FlakyProjectionStore()
    client = Client()
    runtime = MinimalHydrationRuntime(store, client, sleep_fn=lambda _: None)

    assert runtime.accept_wake().acknowledgement == "started"
    assert store.finished.wait(5)

    assert store.projected == {"metadata": None if source_failed else {"kind": "metadata"}}
    assert client.calls == [(NCP, "metadata")]
    assert runtime.snapshot().lifecycle == ("idle_deferred" if source_failed else "idle_complete")
    assert runtime.snapshot().observed_generation == 1


@pytest.mark.parametrize("failure_boundary", ["admission", "projection"])
def test_drain_late_outage_gets_recovery_time_after_long_healthy_work(monkeypatch, failure_boundary):
    clock = {"now": 0.0}
    monkeypatch.setattr("app.minimal_hydrator.runtime.time.monotonic", lambda: clock["now"])

    class LateOutageStore(DrainStore):
        failed_once = False

        def maybe_fail(self, boundary):
            if boundary == failure_boundary and not self.failed_once:
                self.failed_once = True
                clock["now"] = 60.0  # Foreground admission / PNCP work took a minute.
                raise psycopg.OperationalError("brief database outage")

        def wait_for_background_admission(self):
            self.maybe_fail("admission")

        def apply_projection(self, *args, **kwargs):
            self.maybe_fail("projection")
            return super().apply_projection(*args, **kwargs)

    store = LateOutageStore()
    runtime = MinimalHydrationRuntime(store, ClaimClient(), sleep_fn=lambda _: None)
    runtime.accept_wake()
    assert store.finished.wait(5)

    assert store.projected == {"metadata": {"kind": "metadata"}}
    assert runtime.snapshot().lifecycle == "idle_complete"


def test_drain_persistent_projection_outage_is_bounded_and_keeps_wake_pending(monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr("app.minimal_hydrator.runtime.time.monotonic", lambda: clock["now"])

    class UnavailableProjectionStore(DrainStore):
        def apply_projection(self, *args, **kwargs):
            raise psycopg.OperationalError("database remains unavailable")

    def advance_clock(_seconds):
        clock["now"] += 10.0

    store = UnavailableProjectionStore()
    client = ClaimClient()
    runtime = MinimalHydrationRuntime(store, client, sleep_fn=advance_clock)
    runtime.accept_wake()
    assert store.finished.wait(5)

    assert clock["now"] == 30.0
    assert runtime.snapshot().lifecycle == "idle_deferred"
    assert runtime.snapshot().observed_generation == 0
    assert client.calls == [(NCP, "metadata")]


def test_minimal_runtime_claim_keys_match_existing_cross_process_contract():
    store = ClaimStore()
    runtime = MinimalHydrationRuntime(store, ClaimClient())

    runtime._hydrate_one(NCP, "metadata", "background")
    runtime._hydrate_one(NCP, "items", "background")
    runtime._hydrate_one(NCP, "items", "active_background")

    assert store.claim_keys == [
        f"{NCP}\x1fmetadata",
        f"{NCP}\x1fitems\x1fbackground",
        f"{NCP}\x1fitems\x1factive_background",
    ]
    assert store.released == store.claim_keys


def test_minimal_runtime_retries_only_persistence_after_pncp_response_on_db_wake():
    class FlakyPersistenceStore(ClaimStore):
        def __init__(self):
            super().__init__()
            self.write_attempts = 0

        def write_success(self, *args, **kwargs):
            self.write_attempts += 1
            if self.write_attempts == 1:
                raise psycopg.OperationalError("server closed the connection unexpectedly")
            return super().write_success(*args, **kwargs)

    store = FlakyPersistenceStore()
    client = ClaimClient()
    runtime = MinimalHydrationRuntime(store, client)
    runtime._sleep = lambda _seconds: None

    result = runtime._hydrate_one(NCP, "metadata", "background")

    assert result.state == "fresh"
    assert client.calls == [(NCP, "metadata")]
    assert store.write_attempts == 2
    assert len(store.successes) == 1


def test_minimal_runtime_stops_persistence_retry_when_recovery_budget_expires(monkeypatch):
    class AlwaysUnavailableStore(ClaimStore):
        def write_success(self, *args, **kwargs):
            raise psycopg.OperationalError("server closed the connection unexpectedly")

    store = AlwaysUnavailableStore()
    client = ClaimClient()
    runtime = MinimalHydrationRuntime(store, client)
    runtime.INFRA_RECOVERY_SECONDS = 0.02
    runtime.INFRA_RECOVERY_DELAY = 0.0
    runtime._sleep = lambda _seconds: None

    with pytest.raises(psycopg.OperationalError):
        runtime._hydrate_one(NCP, "metadata", "background")

    assert client.calls == [(NCP, "metadata")]


class ScriptedClient(MinimalPNCPClient):
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def _request_json(self, url, *, params=None):
        self.calls.append((url, params))
        return self.responses.pop(0)


def test_minimal_pncp_metadata_preserves_fallback_route():
    client = ScriptedClient(
        [
            (404, None),
            (200, {"numeroControlePNCP": NCP, "objetoCompra": "Notebook"}),
        ]
    )

    payload = client.fetch_metadata(NCP)

    assert payload["objetoCompra"] == "Notebook"
    assert "/api/consulta/v1/orgaos/" in client.calls[0][0]
    assert client.calls[1][0].endswith(f"/api/pncp/v1/contratacoes/{NCP}")


def test_minimal_pncp_contracts_follow_advertised_pagination():
    client = ScriptedClient(
        [
            (200, {"data": [{"numeroContrato": "1"}], "totalPaginas": 2}),
            (200, {"data": [{"numeroContrato": "2"}], "totalPaginas": 2}),
        ]
    )

    rows = client.fetch_contratos("00000000000191", 2026, 1)

    assert [row["numeroContrato"] for row in rows] == ["1", "2"]
    assert [call[1]["pagina"] for call in client.calls] == [1, 2]
