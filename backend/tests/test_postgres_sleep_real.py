"""Real PostgreSQL fault tests for the Railway sleep/wake transition.

This suite is intentionally opt-in.  It must point at a disposable migrated
database through POSTGRES_SLEEP_TEST_URL; ordinary pytest runs remain SQLite.
No paid provider or PNCP network call is made here.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import os
import time
import uuid

import litellm
import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.db.connectivity import DatabaseUnavailable, connect_postgres
from app.db.session import SessionLocal
from app.db.workspace_models import EntryConfirmationReceipt, Workspace, WorkspaceCandidate
from app.entry_preparation.initial_discovery import (
    InitialDiscoveryPage,
    InitialDiscoveryService,
)
from app.hydration_gateway import record_candidate_commit_wake
from app.llm.router import RouterLLM
from app.minimal_hydrator.db import DirectHydrationStore, LeaseLost
from app.minimal_hydrator.runtime import MinimalHydrationRuntime
from app.services.conversation_lease import ConversationLease
from app.services.turn_steering import TurnSteeringService
from app.workspace_core import ConversationCases, ExecutionContext, PermitAllAuthorizationPolicy
from app.workspace_core.service import WorkspaceCoreService
from tests.conversation_fakes import AllowConversationDeletionRetention


URL = os.environ.get("POSTGRES_SLEEP_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="requires disposable PostgreSQL sleep probe")


def _session_factory(url: str = URL, *, pool_pre_ping: bool = True, budget: float = 5.0):
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: connect_postgres(url, budget_seconds=budget),
        pool_pre_ping=pool_pre_ping,
        pool_size=2,
        max_overflow=1,
    )
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _admin_connect():
    return psycopg.connect(URL, autocommit=True, connect_timeout=5)


def _terminate_backend(pid: int) -> None:
    with _admin_connect() as admin:
        assert admin.execute("SELECT pg_terminate_backend(%s)", (pid,)).fetchone()[0]


def _bad_network_url() -> str:
    options = conninfo_to_dict(URL)
    options.update(host="127.0.0.1", port="1")
    return make_conninfo(**options)


def _wrong_password_url() -> str:
    options = conninfo_to_dict(URL)
    options["password"] = "definitely-wrong-password"
    return make_conninfo(**options)


def _workspace_id(prefix: str) -> str:
    return f"sleep-it-{prefix}-{uuid.uuid4().hex[:12]}"


def test_real_pool_replaces_stale_connection_and_does_not_replay_failed_query():
    engine, _ = _session_factory()
    try:
        with engine.connect() as conn:
            stale_pid = conn.execute(text("SELECT pg_backend_pid()" )).scalar_one()
        _terminate_backend(stale_pid)

        with engine.connect() as conn:
            replacement_pid = conn.execute(text("SELECT pg_backend_pid()" )).scalar_one()
        assert replacement_pid != stale_pid

        with engine.connect() as conn:
            live_pid = conn.execute(text("SELECT pg_backend_pid()" )).scalar_one()
            _terminate_backend(live_pid)
            with pytest.raises(DBAPIError):
                conn.execute(text("SELECT 1")).scalar_one()

        with engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()


def test_real_connection_failures_are_bounded_and_non_transport_errors_are_not_retried():
    started = time.monotonic()
    with pytest.raises(psycopg.OperationalError):
        connect_postgres(_wrong_password_url(), budget_seconds=4)
    assert time.monotonic() - started < 3.5

    started = time.monotonic()
    with pytest.raises(DatabaseUnavailable):
        connect_postgres(_bad_network_url(), budget_seconds=1.6)
    assert time.monotonic() - started < 3.0

    with psycopg.connect(URL) as conn:
        with pytest.raises(psycopg.errors.UndefinedTable):
            conn.execute("SELECT * FROM sleep_transition_table_that_does_not_exist").fetchall()


def test_real_candidate_commit_and_wake_intent_survive_dispatch_failure():
    workspace_id = _workspace_id("candidate")
    notifier_calls = []

    def unavailable_dispatch(value: str) -> None:
        notifier_calls.append(value)
        raise RuntimeError("synthetic hydrator dispatch outage")

    core = WorkspaceCoreService(
        candidate_commit_recorder=record_candidate_commit_wake,
        candidate_commit_notifier=unavailable_dispatch,
    )
    with SessionLocal() as db:
        core.create_workspace(
            db,
            "PostgreSQL sleep probe",
            {"objeto": "probe"},
            workspace_id=workspace_id,
        )
        rows = core.upsert_candidate_discoveries(
            db,
            workspace_id,
            [{
                "numero_controle_pncp": "00000000000191-1-000901/2026",
                "title": "Probe candidate",
                "source_type": "edital",
            }],
        )
        assert rows[0]["new_candidate"] is True

    with SessionLocal() as verify:
        assert verify.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 1
        signal = verify.execute(
            text("SELECT generation, workspace_id FROM hydration_pending_signals WHERE signal_key=:key"),
            {"key": f"candidate:{workspace_id}"},
        ).mappings().one()
        assert signal["workspace_id"] == workspace_id
        assert int(signal["generation"]) > 0
    assert notifier_calls == [workspace_id]


def test_real_lost_commit_ack_has_candidate_and_signal_atomically_visible(monkeypatch):
    workspace_id = _workspace_id("ambiguous")
    core = WorkspaceCoreService(candidate_commit_recorder=record_candidate_commit_wake)
    with SessionLocal() as db:
        core.create_workspace(
            db,
            "Ambiguous commit probe",
            {"objeto": "probe"},
            workspace_id=workspace_id,
        )
        original_commit = db.commit
        committed = False

        def commit_then_lose_ack():
            nonlocal committed
            original_commit()
            committed = True
            raise OperationalError("COMMIT", {}, psycopg.OperationalError("lost acknowledgement"))

        monkeypatch.setattr(db, "commit", commit_then_lose_ack)
        with pytest.raises(OperationalError):
            core.upsert_candidate_discoveries(
                db,
                workspace_id,
                [{
                    "numero_controle_pncp": "00000000000191-1-000902/2026",
                    "title": "Ambiguous commit candidate",
                    "source_type": "edital",
                }],
            )
        assert committed

    with SessionLocal() as verify:
        assert verify.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 1
        assert verify.execute(
            text("SELECT COUNT(*) FROM hydration_pending_signals WHERE signal_key=:key"),
            {"key": f"candidate:{workspace_id}"},
        ).scalar_one() == 1


def test_real_hydrator_retries_only_persistence_after_remote_result():
    class OneOutageStore(DirectHydrationStore):
        def __init__(self, database_url: str):
            super().__init__(database_url, resource_lease_seconds=10)
            self.write_attempts = 0

        def write_success(self, *args, **kwargs):
            self.write_attempts += 1
            if self.write_attempts == 1:
                with self.connection() as conn:
                    pid = conn.execute(
                        "SELECT pg_backend_pid() AS pid"
                    ).fetchone()["pid"]
                    _terminate_backend(pid)
                    conn.execute("SELECT 1").fetchone()
            return super().write_success(*args, **kwargs)

    class FakePNCP:
        def __init__(self):
            self.calls = 0

        def fetch(self, _ncp, kind):
            self.calls += 1
            return {"kind": kind, "source": "synthetic"}

    store = OneOutageStore(URL)
    client = FakePNCP()
    runtime = MinimalHydrationRuntime(store, client, sleep_fn=lambda _seconds: None)
    runtime.INFRA_RECOVERY_SECONDS = 30.0
    runtime.INFRA_RECOVERY_DELAY = 0.0
    ncp = f"00000000000191-1-{uuid.uuid4().int % 900000 + 100000:06d}/2026"

    result = runtime._hydrate_one(ncp, "metadata", "background")

    assert result.state == "fresh"
    assert client.calls == 1
    assert store.write_attempts == 2
    persisted = store.read_cache(ncp, "metadata")
    assert persisted is not None and persisted.state == "success"


def test_real_expired_resource_claim_fences_old_writer():
    claim_key = f"sleep-it-claim-{uuid.uuid4().hex}"
    ncp = f"00000000000191-1-{uuid.uuid4().int % 900000 + 100000:06d}/2026"
    old = DirectHydrationStore(URL, owner_id="old-owner", resource_lease_seconds=0.25)
    new = DirectHydrationStore(URL, owner_id="new-owner", resource_lease_seconds=5)
    old_claim = old.try_claim_resource(claim_key)
    assert old_claim is not None
    time.sleep(0.35)
    new_claim = new.try_claim_resource(claim_key)
    assert new_claim is not None
    assert new_claim.fencing_token > old_claim.fencing_token

    with pytest.raises(LeaseLost):
        old.write_success(
            ncp,
            "metadata",
            {"source": "stale-owner"},
            attempted_at=datetime.now(timezone.utc),
            fetched_at=datetime.now(timezone.utc),
            claim=old_claim,
        )
    assert old.read_cache(ncp, "metadata") is None
    new.release_resource_claim(new_claim)


def test_real_initial_discovery_resumes_owned_cursor_after_connection_loss():
    workspace_id = _workspace_id("discovery")
    token = uuid.uuid4().hex
    plan = {
        "tipo_busca": "editais",
        "termos_busca": ["probe"],
        "max_hits_por_fonte": 2,
        "somente_vigentes": False,
    }
    with SessionLocal() as db:
        db.add(Workspace(
            id=workspace_id,
            descricao_necessidade="Discovery probe",
            criterios_json='{"objeto":"probe"}',
            status="fetching",
        ))
        db.flush()
        db.add(EntryConfirmationReceipt(
            preparation_id=f"prep-{uuid.uuid4().hex}",
            idempotency_key_hash=uuid.uuid4().hex * 2,
            token_hash=uuid.uuid4().hex * 2,
            command_hash=uuid.uuid4().hex * 2,
            snapshot_hash=uuid.uuid4().hex * 2,
            workspace_id=workspace_id,
            referential_revision="rev-1",
            source_manifest_json="[]",
            discovery_plan_json=__import__("json").dumps(plan),
            discovery_status="running",
            discovery_source="editais",
            discovery_term_index=0,
            discovery_page=2,
            discovery_consumed_editais=1,
            discovery_consumed_atas=0,
            discovery_lease_token=token,
            discovery_lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        ))
        db.commit()

    class Gateway:
        def __init__(self):
            self.pages = []

        def fetch_page(self, *, source, term, page, page_size, only_current):
            self.pages.append((source, term, page))
            assert page == 2
            return InitialDiscoveryPage(
                records=[{
                    "numero_controle_pncp": "00000000000191-1-000903/2026",
                    "title": "Discovery resumed",
                    "description": "Synthetic discovery record for PostgreSQL recovery",
                    "valor_estimado": None,
                    "valor_homologado": None,
                    "sigiloso": False,
                    "orgao_nome": "Órgão sintético",
                    "uf": "RJ",
                    "data_publicacao": "2026-11-21",
                    "tipo_documento": "edital",
                    "permite_adesao": None,
                    "data_encerramento_proposta": None,
                    "tem_resultado": False,
                    "situacao": "ATIVA",
                }],
                raw_count=1,
                filtered_count=1,
                item_positions=[1],
            )

    gateway = Gateway()
    service = InitialDiscoveryService(WorkspaceCoreService(), gateway)

    engine, sessions = _session_factory()
    try:
        broken = sessions()
        pid = broken.execute(text("SELECT pg_backend_pid()" )).scalar_one()
        _terminate_backend(pid)
        with pytest.raises((DBAPIError, psycopg.Error)):
            service._resume_claim(broken, workspace_id, token)
        broken.close()

        with sessions() as recovered:
            service.drain_workspace(recovered, workspace_id, lease_token=token)
    finally:
        engine.dispose()

    with SessionLocal() as verify:
        receipt = verify.query(EntryConfirmationReceipt).filter_by(workspace_id=workspace_id).one()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 2
        assert receipt.discovery_page == 3
        assert receipt.discovery_lease_token is None
        assert verify.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 1
    assert gateway.pages == [("editais", "probe", 2)]


@pytest.mark.asyncio
async def test_real_conversation_lease_detects_database_outage_and_stops_ownership():
    workspace_id = _workspace_id("lease")
    core = WorkspaceCoreService()
    context = ExecutionContext.system(workspace_id, subject="sleep-test")
    cases = ConversationCases(
        core,
        PermitAllAuthorizationPolicy(),
        AllowConversationDeletionRetention(),
    )
    with SessionLocal() as db:
        core.create_workspace(db, "Lease probe", {"objeto": "probe"}, workspace_id=workspace_id)
        conversation = core.ensure_default_conversation(db, workspace_id)
        conversation_id = conversation.id
        db.commit()

    good_engine, good_sessions = _session_factory()
    bad_engine, bad_sessions = _session_factory(_bad_network_url(), budget=1.2)
    selected = {"factory": good_sessions}

    def sessions():
        return selected["factory"]()

    lease = ConversationLease(cases, sessions, context, workspace_id, conversation_id)
    try:
        assert lease.acquire()
        selected["factory"] = bad_sessions
        await lease.start(interval_seconds=0.05)
        await asyncio.wait_for(lease.wait_lost(), timeout=3.0)
        assert lease._lost.is_set()
    finally:
        selected["factory"] = good_sessions
        await lease.close()
        good_engine.dispose()
        bad_engine.dispose()


def test_real_steering_idempotency_survives_client_retry():
    workspace_id = _workspace_id("steering")
    core = WorkspaceCoreService()
    with SessionLocal() as db:
        core.create_workspace(db, "Steering probe", {"objeto": "probe"}, workspace_id=workspace_id)
        conversation = core.ensure_default_conversation(db, workspace_id)
        from app.db.workspace_models import WorkspaceTurn
        turn_id = f"turn-{uuid.uuid4().hex}"
        db.add(WorkspaceTurn(
            id=turn_id,
            workspace_id=workspace_id,
            conversation_id=conversation.id,
            outcome_status="running",
        ))
        db.commit()
        service = TurnSteeringService(db)
        first = service.enqueue(
            workspace_id,
            conversation.id,
            turn_id,
            content="continue",
            client_message_id=f"msg-{uuid.uuid4().hex}",
            idempotency_key=f"idem-{uuid.uuid4().hex}",
        )
        same = service.enqueue(
            workspace_id,
            conversation.id,
            turn_id,
            content="continue",
            client_message_id=first.client_message_id,
            idempotency_key=first.idempotency_key,
        )
        assert same.id == first.id


def test_real_router_db_outage_blocks_provider_and_log_outage_does_not_replay(monkeypatch):
    router = RouterLLM(models_config=[{
        "model": "openai/postgres-sleep-probe",
        "api_key": "test-key",
        "max_retries": 0,
        "timeout": 1,
    }])
    bad_engine, bad_sessions = _session_factory(_bad_network_url(), budget=1.2)
    provider_calls = 0

    def completion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return litellm.ModelResponse(
            model="openai/postgres-sleep-probe",
            choices=[{"message": {"role": "assistant", "content": "ok"}}],
        )

    monkeypatch.setattr("app.db.session.SessionLocal", bad_sessions)
    monkeypatch.setattr(litellm, "completion", completion)
    try:
        with pytest.raises(Exception):
            router.invoke("probe")
        assert provider_calls == 0

        monkeypatch.setattr(RouterLLM, "_get_active_configs", lambda self: self.models_config)
        monkeypatch.setattr(RouterLLM, "_create_log_entry", lambda *_args, **_kwargs: 17)
        monkeypatch.setattr(
            "app.llm.router.circuit_breaker.should_allow_request",
            lambda _model: (True, "closed", None),
        )
        monkeypatch.setattr("app.llm.router.circuit_breaker.record_success", lambda _model: None)
        monkeypatch.setattr("app.llm.router.check_model_rate_limit", lambda _model: (False, None, None))
        monkeypatch.setattr(litellm, "completion_cost", lambda **_kwargs: 0.0)

        response = router.invoke("probe")
        assert response.content == "ok"
        assert provider_calls == 1
    finally:
        bad_engine.dispose()
