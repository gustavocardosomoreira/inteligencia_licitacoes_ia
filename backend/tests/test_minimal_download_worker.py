import os
import threading
import time
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import requests
import pytest

from app.minimal_download_worker.config import DownloadWorkerConfig
from app.minimal_download_worker.runtime import (
    ExportAttempt,
    ExportLimits,
    MinimalDownloadWorkerRuntime,
)
from app.minimal_download_worker.pncp import MinimalExportPNCPClient, MinimalExportSource
from app.minimal_download_worker.db import ArtifactRecord, DirectExportStore
from app.minimal_download_worker.server import build_server
from app.services.document_export_artifact_client import DocumentExportArtifactClient


class _Store:
    def __init__(self, attempts):
        self.attempts = list(attempts)
        self.claim_calls = 0
        self.reconcile_calls = 0
        self.cleanup_calls = 0
        self.updates = []
        self.finished = []
        self.failed = []

    def reconcile_stale(self):
        self.reconcile_calls += 1
        return 0

    def cleanup_expired(self, _root, *, ttl_seconds):
        self.cleanup_calls += 1
        return 0

    def claim_next(self, *, lease_seconds):
        self.claim_calls += 1
        return self.attempts.pop(0) if self.attempts else None

    def renew(self, _attempt, *, lease_seconds):
        return True

    def update(self, attempt, *, lease_seconds, **values):
        self.updates.append((attempt.job_id, values))
        return True

    def finish(self, attempt, **values):
        self.finished.append((attempt.job_id, values))
        return True

    def fail(self, attempt, message):
        self.failed.append((attempt.job_id, message))
        return True


def test_download_worker_config_requires_private_token(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    monkeypatch.delenv("DOWNLOAD_WORKER_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="DOWNLOAD_WORKER_TOKEN"):
        DownloadWorkerConfig.from_env()


class _Source:
    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def discover(self, numero_controle_pncp):
        return ([{
            "id": "compra__1",
            "pncp_document_id": 1,
            "source_type": "contratacao",
            "source_entity_id": None,
            "titulo": f"{numero_controle_pncp}.pdf",
        }], {})

    def stream(self, numero_controle_pncp, _item):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(0.03)
            yield b"oversized" if numero_controle_pncp.endswith("-1") else b"pdf"
        finally:
            with self.lock:
                self.active -= 1


def test_backend_wake_retries_transient_cold_start_failure(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            raise requests.ConnectionError("cold start")
        response = requests.Response()
        response.status_code = 200
        response._content = b"{}"
        response._content_consumed = True
        return response

    monkeypatch.setattr(
        "app.services.document_export_artifact_client.requests.post",
        fake_post,
    )
    monkeypatch.setattr(
        "app.services.document_export_artifact_client.time.sleep",
        lambda _seconds: None,
    )

    client = DocumentExportArtifactClient(
        base_url="https://worker.internal",
        token="secret",
    )
    client.wake(deadline_seconds=2)

    assert len(calls) == 2
    assert calls[1][0] == "https://worker.internal/wake"
    assert calls[1][1]["headers"] == {"X-Download-Worker-Token": "secret"}


def test_invalid_queued_job_does_not_block_next_valid_job(monkeypatch):
    invalid = {
        "id": "11111111-1111-1111-1111-111111111111",
        "workspace_id": "workspace",
        "scope": "selected",
        "candidate_ids_json": "[1]",
    }
    valid = {
        "id": "22222222-2222-2222-2222-222222222222",
        "workspace_id": "workspace",
        "scope": "selected",
        "candidate_ids_json": "[2]",
    }

    class Result:
        def __init__(self, *, one=None, many=None, rowcount=0):
            self._one = one
            self._many = many or []
            self.rowcount = rowcount

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._many

    class Connection:
        def __init__(self):
            self.queue = [invalid, valid]
            self.current = None

        @contextmanager
        def transaction(self):
            yield

        def execute(self, sql, params=None):
            if "SELECT id, workspace_id, scope, candidate_ids_json" in sql:
                self.current = self.queue[0] if self.queue else None
                return Result(one=self.current)
            if "candidate_completed = 0" in sql:
                return Result(rowcount=1)
            if "SELECT id, numero_controle_pncp" in sql:
                if self.current is invalid:
                    return Result(many=[])
                return Result(many=[{"id": 2, "numero_controle_pncp": "pncp-2"}])
            if "A seleção da exportação deixou de ser válida" in sql:
                self.queue.pop(0)
                return Result(rowcount=1)
            raise AssertionError(sql)

    connection = Connection()
    store = DirectExportStore("postgresql://example")

    @contextmanager
    def fake_connection():
        yield connection

    monkeypatch.setattr(store, "connection", fake_connection)
    attempt = store.claim_next(lease_seconds=30)

    assert attempt is not None
    assert attempt.job_id == valid["id"]
    assert attempt.candidate_ids == (2,)
    assert attempt.candidates == {2: "pncp-2"}


def test_document_http_204_is_confirmed_absence(monkeypatch):
    class Coordination:
        def wait_for_provider_cooldown(self):
            return 0.0

        def extend_provider_cooldown(self, _seconds):
            return None

    class Response:
        status = 204

        def read(self, _size=-1):
            return b""

        def close(self):
            return None

    monkeypatch.setattr(
        "app.minimal_download_worker.pncp.urllib.request.urlopen",
        lambda *_args, **_kwargs: Response(),
    )
    client = MinimalExportPNCPClient(Coordination(), max_attempts=1)

    chunks = list(client.stream_document(
        "12345678000199-1-000001/2026",
        {
            "pncp_document_id": 1,
            "source_type": "contratacao",
        },
    ))

    assert chunks == []


def _attempt(job_id, candidate_id):
    return ExportAttempt(
        job_id=job_id,
        run_token=f"00000000-0000-0000-0000-{candidate_id:012d}",
        workspace_id="workspace-worker",
        scope="selected",
        candidate_ids=(candidate_id,),
        candidates={candidate_id: f"pncp-{candidate_id}"},
    )


def test_wake_drains_jobs_sequentially_and_becomes_store_silent(tmp_path):
    first_id = "11111111-1111-1111-1111-111111111111"
    second_id = "22222222-2222-2222-2222-222222222222"
    store = _Store([_attempt(first_id, 1), _attempt(second_id, 2)])
    source = _Source()
    runtime = MinimalDownloadWorkerRuntime(
        store,
        source,
        storage_root=tmp_path,
        limits=ExportLimits(
            max_document_bytes=1024,
            max_package_bytes=4096,
            artifact_ttl_seconds=60,
            lease_seconds=2,
        ),
    )

    assert runtime.accept_wake().status == "started"
    assert runtime.accept_wake().status == "already_running"
    assert runtime.wait_until_idle(timeout=3)

    assert source.max_active == 1
    assert [job_id for job_id, _values in store.finished] == [first_id, second_id]
    assert store.failed == []
    calls_after_drain = (store.claim_calls, store.reconcile_calls, store.cleanup_calls)
    time.sleep(0.05)
    assert (store.claim_calls, store.reconcile_calls, store.cleanup_calls) == calls_after_drain

    for _job_id, values in store.finished:
        path = tmp_path / "artifacts" / values["artifact_key"]
        assert path.exists()
        with zipfile.ZipFile(path) as archive:
            assert len(archive.namelist()) == 1


def test_wake_arriving_during_empty_queue_handoff_is_not_lost(tmp_path):
    job_id = "77777777-7777-7777-7777-777777777777"

    class RaceStore(_Store):
        def __init__(self):
            super().__init__([])
            self.empty_claim_started = threading.Event()
            self.release_empty_claim = threading.Event()

        def claim_next(self, *, lease_seconds):
            self.claim_calls += 1
            if self.claim_calls == 1:
                self.empty_claim_started.set()
                assert self.release_empty_claim.wait(timeout=2)
                return None
            return self.attempts.pop(0) if self.attempts else None

    store = RaceStore()
    runtime = MinimalDownloadWorkerRuntime(
        store,
        _Source(),
        storage_root=tmp_path,
        limits=ExportLimits(
            max_document_bytes=1024,
            max_package_bytes=4096,
            artifact_ttl_seconds=60,
            lease_seconds=2,
        ),
    )

    assert runtime.accept_wake().status == "started"
    assert store.empty_claim_started.wait(timeout=2)
    store.attempts.append(_attempt(job_id, 2))
    assert runtime.accept_wake().status == "already_running"
    store.release_empty_claim.set()

    assert runtime.wait_until_idle(timeout=3)
    assert [finished_id for finished_id, _values in store.finished] == [job_id]


def test_package_limit_failure_is_durable_and_does_not_block_next_job(tmp_path):
    big_id = "33333333-3333-3333-3333-333333333333"
    ok_id = "44444444-4444-4444-4444-444444444444"
    store = _Store([_attempt(big_id, 1), _attempt(ok_id, 2)])
    source = _Source()
    runtime = MinimalDownloadWorkerRuntime(
        store,
        source,
        storage_root=tmp_path,
        limits=ExportLimits(
            max_document_bytes=4,
            max_package_bytes=4096,
            artifact_ttl_seconds=60,
            lease_seconds=2,
        ),
    )

    runtime.accept_wake()
    assert runtime.wait_until_idle(timeout=3)

    assert store.failed[0][0] == big_id
    assert store.finished[-1][0] == ok_id


def test_cleanup_removes_orphan_zip_preserves_active_attempt_and_clears_expired_keys(tmp_path, monkeypatch):
    expired_id = "88888888-8888-8888-8888-888888888888"
    missing_id = "99999999-9999-9999-9999-999999999999"
    active_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    expired_token = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    missing_token = "cccccccc-cccc-cccc-cccc-cccccccccccc"
    active_token = "dddddddd-dddd-dddd-dddd-dddddddddddd"
    orphan_token = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    expired_key = f"{expired_id}_{expired_token}.zip"
    missing_key = f"{missing_id}_{missing_token}.zip"
    active_key = f"{active_id}_{active_token}.zip"
    orphan_key = f"{expired_id}_{orphan_token}.zip"

    class Result:
        def __init__(self, *, many=None, rowcount=0):
            self._many = many or []
            self.rowcount = rowcount

        def fetchall(self):
            return self._many

    class Connection:
        def __init__(self):
            self.cleared = []

        @contextmanager
        def transaction(self):
            yield

        def execute(self, sql, params=None):
            if "SELECT id, artifact_key" in sql:
                return Result(many=[
                    {"id": expired_id, "artifact_key": expired_key},
                    {"id": missing_id, "artifact_key": missing_key},
                ])
            if "SET status = 'expired'" in sql:
                return Result(rowcount=2)
            if "SELECT id, run_token, artifact_key" in sql:
                return Result(many=[{
                    "id": active_id,
                    "run_token": active_token,
                    "artifact_key": None,
                }])
            if "SELECT artifact_key" in sql:
                return Result(many=[
                    {"artifact_key": expired_key},
                    {"artifact_key": missing_key},
                ])
            if "artifact_key = NULL" in sql:
                self.cleared.append((params["job_id"], params["artifact_key"]))
                return Result(rowcount=1)
            raise AssertionError(sql)

    connection = Connection()
    store = DirectExportStore("postgresql://example")

    @contextmanager
    def fake_connection():
        yield connection

    monkeypatch.setattr(store, "connection", fake_connection)
    artifact_root = tmp_path / "artifacts"
    artifact_root.mkdir(parents=True)
    expired_path = artifact_root / expired_key
    active_path = artifact_root / active_key
    orphan_path = artifact_root / orphan_key
    active_partial = artifact_root / f"{active_key}.partial"
    for path in (expired_path, active_path, orphan_path, active_partial):
        path.write_bytes(b"zip")
        old = time.time() - 120
        path.touch()
        os.utime(path, (old, old))

    cleaned = store.cleanup_expired(tmp_path, ttl_seconds=60)

    assert cleaned == 2
    assert not expired_path.exists()
    assert not orphan_path.exists()
    assert active_path.exists()
    assert active_partial.exists()
    assert set(connection.cleared) == {
        (expired_id, expired_key),
        (missing_id, missing_key),
    }


def test_minimal_source_keeps_purchase_ata_and_contract_document_scope():
    class Client:
        def fetch_files(self, _ncp):
            return [{"sequencialDocumento": 1, "titulo": "edital.pdf"}]

        def fetch_atas(self, _cnpj, _ano, _sequencial):
            return [{"numeroControlePNCPAta": "12345678000199-1-000007/2026-000002"}]

        def fetch_contratos(self, _cnpj, _ano, _sequencial):
            return [{"numeroControlePNCP": "12345678000199-2-000009/2026"}]

        def fetch_entity_files(self, entity_id, source_type):
            document_id = 2 if source_type == "ata" else 3
            return [{"sequencialDocumento": document_id, "titulo": f"{source_type}.pdf"}]

        def fetch_contracts_for_ata(self, _ata_id):
            return [{"numeroControlePNCP": "12345678000199-2-000009/2026"}]

    source = MinimalExportSource(Client())
    files, errors = source.discover("12345678000199-1-000007/2026")

    assert errors == {}
    assert [(item["source_type"], item["pncp_document_id"]) for item in files] == [
        ("contratacao", 1),
        ("ata", 2),
        ("contrato", 3),
    ]


def test_private_http_health_is_db_silent_and_wake_and_artifact_are_authenticated(tmp_path):
    job_id = "55555555-5555-5555-5555-555555555555"
    token = "66666666-6666-6666-6666-666666666666"
    artifact_key = f"{job_id}_{token}.zip"
    artifact = tmp_path / "artifacts" / artifact_key
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"zip-bytes")

    class Store:
        def __init__(self):
            self.calls = 0

        def get_artifact(self, requested_id):
            self.calls += 1
            assert requested_id == job_id
            return ArtifactRecord(
                job_id=job_id,
                workspace_id="workspace",
                status="completed",
                artifact_key=artifact_key,
                filename="workspace.zip",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            )

    class Runtime:
        def __init__(self):
            self.wakes = 0

        def accept_wake(self):
            self.wakes += 1
            return type("Ack", (), {"status": "started"})()

    store = Store()
    runtime = Runtime()
    server = build_server(
        ("127.0.0.1", 0),
        runtime=runtime,
        store=store,
        token="secret",
        storage_root=tmp_path,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=2) as response:
            assert response.status == 200
        assert store.calls == 0

        wake = urllib.request.Request(
            f"{base}/wake",
            data=b"{}",
            headers={"X-Download-Worker-Token": "secret"},
            method="POST",
        )
        with urllib.request.urlopen(wake, timeout=2) as response:
            assert response.status == 200
        assert runtime.wakes == 1
        assert store.calls == 0

        artifact_request = urllib.request.Request(
            f"{base}/artifacts/{job_id}",
            headers={"X-Download-Worker-Token": "secret"},
        )
        with urllib.request.urlopen(artifact_request, timeout=2) as response:
            assert response.read() == b"zip-bytes"
        assert store.calls == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
