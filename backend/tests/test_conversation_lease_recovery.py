"""Lease lifecycle at its caller interface; DB failures here are local doubles."""

import asyncio

import pytest

from app.services.conversation_lease import ConversationLease, leased_event_stream
from app.workspace_core import ExecutionContext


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
