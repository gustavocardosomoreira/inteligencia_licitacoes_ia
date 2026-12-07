"""Lease lifecycle coverage with local doubles and persisted SQLite state."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import (
    Workspace,
    WorkspaceConversation,
    WorkspaceConversationLease,
    WorkspaceTurn,
)
from app.services.conversation_lease import ConversationLease, leased_event_stream
from app.services.turn_activity import TurnActivityService
from app.workspace_core import (
    ConversationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
)
from app.workspace_core.service import WorkspaceCoreService
from tests.conversation_fakes import AllowConversationDeletionRetention


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _Cases:
    def __init__(self, renewal):
        self.renewal = renewal
        self.released = 0

    def renew_lease(self, *_args, **_kwargs):
        if isinstance(self.renewal, Exception):
            raise self.renewal
        return self.renewal

    def release_lease(self, *_args, **_kwargs):
        self.released += 1
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize("renewal", [False, RuntimeError("database unavailable")])
async def test_leased_event_stream_fences_slow_source_when_renewal_loses_ownership(renewal):
    cases = _Cases(renewal)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-lease", subject="test"),
        "ws-lease",
        "conversation-lease",
    )
    original_start = lease.start

    async def fast_start():
        await original_start(interval_seconds=0)

    lease.start = fast_start
    source_started = asyncio.Event()
    source_closed = asyncio.Event()

    async def source():
        try:
            source_started.set()
            await asyncio.Event().wait()
            yield "unreachable"
        finally:
            source_closed.set()

    stream = leased_event_stream(lease, source())
    try:
        with pytest.raises(RuntimeError, match="lease was lost"):
            await asyncio.wait_for(anext(stream), timeout=1)
        assert source_started.is_set()
        await asyncio.wait_for(source_closed.wait(), timeout=1)
        assert cases.released == 1
        assert lease._readiness_result["ready_for_next_run"] is False
        assert lease._readiness_result["reason"] == "lease_lost"
    finally:
        await stream.aclose()


@pytest.mark.asyncio
async def test_leased_event_stream_releases_lease_when_source_cleanup_fails():
    cases = _Cases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-cleanup", subject="test"),
        "ws-cleanup",
        "conversation-cleanup",
    )

    class FailingCleanupSource:
        def __init__(self):
            self.close_calls = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

        async def aclose(self):
            self.close_calls += 1
            if self.close_calls == 1:
                raise RuntimeError("source cleanup failed")

    source = FailingCleanupSource()
    stream = leased_event_stream(lease, source)
    try:
        with pytest.raises(RuntimeError, match="source cleanup failed"):
            await asyncio.wait_for(anext(stream), timeout=1)
        # The non-SSE endpoint also calls aclose from its outer finally. A
        # successful second close must not erase the first cleanup failure.
        await source.aclose()
        assert source.close_calls == 2
        assert cases.released == 1
        assert lease._consumer_cleanup_succeeded is False
        assert lease._readiness_result["ready_for_next_run"] is False
        assert lease._readiness_result["reason"] == "consumer_cleanup_failed"
    finally:
        await stream.aclose()
        await lease.close()


@pytest.mark.asyncio
async def test_close_does_not_confirm_readiness_without_consumer_finalization():
    cases = _Cases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-unfinalized", subject="test"),
        "ws-unfinalized",
        "conversation-unfinalized",
    )

    readiness = await lease.close()

    assert cases.released == 1
    assert readiness["consumer_finalized"] is False
    assert readiness["ready_for_next_run"] is False
    assert readiness["reason"] == "consumer_not_finalized"


@pytest.mark.asyncio
async def test_close_does_not_confirm_readiness_for_nonterminal_consumer_outcome():
    cases = _Cases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-awaiting-input", subject="test"),
        "ws-awaiting-input",
        "conversation-awaiting-input",
    )
    lease._consumer_cleanup_succeeded = True
    lease.mark_consumer_finalized("awaiting_input")

    readiness = await lease.close()

    assert cases.released == 1
    assert readiness["consumer_finalized"] is True
    assert readiness["ready_for_next_run"] is False
    assert readiness["reason"] == "turn_not_terminal"


@pytest.mark.asyncio
async def test_close_does_not_confirm_readiness_when_cleanup_failed_after_finalization():
    cases = _Cases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-cleanup-failed", subject="test"),
        "ws-cleanup-failed",
        "conversation-cleanup-failed",
    )
    lease._consumer_cleanup_succeeded = False
    lease.mark_consumer_finalized("completed")

    readiness = await lease.close()

    assert cases.released == 1
    assert readiness["consumer_finalized"] is True
    assert readiness["consumer_cleanup_succeeded"] is False
    assert readiness["ready_for_next_run"] is False
    assert readiness["reason"] == "consumer_cleanup_failed"


@pytest.mark.asyncio
async def test_close_does_not_confirm_readiness_when_lease_release_fails():
    class ReleaseFailureCases(_Cases):
        def release_lease(self, *_args, **_kwargs):
            self.released += 1
            raise RuntimeError("lease release failed")

    cases = ReleaseFailureCases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-release-failed", subject="test"),
        "ws-release-failed",
        "conversation-release-failed",
    )
    lease._consumer_cleanup_succeeded = True
    lease.mark_consumer_finalized("completed")

    readiness = await lease.close()
    repeated_readiness = await lease.close()

    assert cases.released == 1
    assert repeated_readiness == readiness
    assert readiness["consumer_finalized"] is True
    assert readiness["consumer_cleanup_succeeded"] is True
    assert readiness["ready_for_next_run"] is False
    assert readiness["reason"] == "lease_release_failed"


@pytest.mark.asyncio
async def test_cleanup_failure_keeps_persisted_lease_and_blocks_successor(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'lease-recovery.db'}")
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    workspace = Workspace(
        id="cleanup-failure-workspace",
        descricao_necessidade="Teste de lease após falha de cleanup",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(
        id="cleanup-failure-conversation",
        workspace_id=workspace.id,
        title="Conversa de teste",
    )
    with sessions() as db:
        db.add_all([workspace, conversation])
        db.commit()

    core = WorkspaceCoreService()
    cases = ConversationCases(
        core,
        PermitAllAuthorizationPolicy(),
        AllowConversationDeletionRetention(),
    )
    context = ExecutionContext.system(workspace.id, subject="cleanup-failure-test")
    lease = ConversationLease(cases, sessions, context, workspace.id, conversation.id)
    assert lease.acquire()

    with sessions() as db:
        activity = TurnActivityService(db)
        activity.start_turn(
            workspace.id,
            conversation_id=conversation.id,
            turn_id=lease.token,
        )
        activity.finish_turn(
            workspace.id,
            lease.token,
            status="failed",
            conversation_id=conversation.id,
        )

    lease._consumer_cleanup_succeeded = False
    lease.mark_consumer_finalized("failed")
    readiness = await lease.close()

    assert readiness["ready_for_next_run"] is False
    assert readiness["reason"] == "consumer_cleanup_failed"
    with sessions() as observer:
        persisted_lease = observer.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace.id,
            conversation_id=conversation.id,
        ).one_or_none()
        persisted_token = persisted_lease.lease_token if persisted_lease else None
        persisted_turn = observer.query(WorkspaceTurn).filter_by(id=lease.token).one()
        assert persisted_turn.execution_ready_at is None

    with sessions() as successor:
        successor_acquired = core.acquire_conversation_lease(
            successor,
            workspace.id,
            "successor-owner",
            conversation.id,
        )
    assert (persisted_token, successor_acquired) == (lease.token, False)

    with sessions() as recovery:
        persisted_lease = recovery.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace.id,
            conversation_id=conversation.id,
        ).one()
        persisted_lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        recovery.commit()
        assert core.acquire_conversation_lease(
            recovery,
            workspace.id,
            "recovered-owner",
            conversation.id,
        )
        assert not core.renew_conversation_lease(
            recovery,
            workspace.id,
            lease.token,
            conversation_id=conversation.id,
        )
        assert not core.release_conversation_lease(
            recovery,
            workspace.id,
            lease.token,
            conversation.id,
            confirm_readiness=True,
        )
        assert recovery.query(WorkspaceConversationLease).filter_by(
            workspace_id=workspace.id,
            conversation_id=conversation.id,
        ).one().lease_token == "recovered-owner"
        successor_turn = TurnActivityService(recovery).start_turn(
            workspace.id,
            conversation_id=conversation.id,
            turn_id="recovered-owner",
        )
        assert successor_turn == "recovered-owner"

    engine.dispose()
