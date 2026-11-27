import asyncio

import pytest

from app.services.conversation_lease import (
    ConversationLease,
    ConversationLeaseLostError,
    lease_guarded_events,
    leased_event_stream,
)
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
async def test_leased_event_stream_cancels_source_when_renewal_loses_ownership(renewal):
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
    with pytest.raises(ConversationLeaseLostError):
        await asyncio.wait_for(anext(stream), timeout=1)

    assert source_started.is_set()
    await asyncio.wait_for(source_closed.wait(), timeout=1)
    assert cases.released == 1


@pytest.mark.asyncio
async def test_lease_guarded_events_leaves_release_to_consumer_finalizer():
    cases = _Cases(True)
    lease = ConversationLease(
        cases,
        _Session,
        ExecutionContext.system("ws-direct", subject="test"),
        "ws-direct",
    )
    source_closed = asyncio.Event()

    async def source():
        try:
            yield "first"
            await asyncio.Event().wait()
        finally:
            source_closed.set()

    stream = lease_guarded_events(lease, source())
    assert await anext(stream) == "first"
    await stream.aclose()

    await asyncio.wait_for(source_closed.wait(), timeout=1)
    # The endpoint must persist the final turn outcome before releasing its lease.
    assert cases.released == 0
    lease._consumer_cleanup_succeeded = True
    lease.mark_consumer_finalized("completed")
    readiness = await lease.close()
    assert cases.released == 1
    assert readiness["ready_for_next_run"] is True
