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
        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

        async def aclose(self):
            raise RuntimeError("source cleanup failed")

    stream = leased_event_stream(lease, FailingCleanupSource())
    try:
        with pytest.raises(RuntimeError, match="source cleanup failed"):
            await asyncio.wait_for(anext(stream), timeout=1)
        assert cases.released == 1
    finally:
        await stream.aclose()
        await lease.close()
