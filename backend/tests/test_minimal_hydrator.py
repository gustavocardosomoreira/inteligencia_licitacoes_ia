from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import psycopg
import pytest

from app.hydration_selection import ResourceSnapshot
from app.minimal_hydrator.db import CacheRecord, ControlSnapshot
from app.minimal_hydrator.pncp_http import MinimalPNCPClient
from app.minimal_hydrator.runtime import MinimalHydrationRuntime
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
