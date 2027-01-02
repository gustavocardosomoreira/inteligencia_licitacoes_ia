"""Lifecycle helpers for the database lease around the default AGY turn."""

import asyncio
import contextlib
import json
import logging
from typing import AsyncIterator, Callable, TypeVar, cast
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.workspace_core import ConversationCases, ExecutionContext
from app.services.workspace_activity import acquire_workspace_activity
from app.db.workspace_models import Workspace


T = TypeVar("T")
logger = logging.getLogger(__name__)
_background_event_tasks: set[asyncio.Task[None]] = set()


class ConversationLeaseBusyError(ValueError):
    """Raised when another turn already owns the workspace conversation."""


class ConversationLeaseLostError(RuntimeError):
    """Raised when an active turn can no longer prove ownership of its lease."""


class ConversationLease:
    """Owns one workspace lease and renews it while an event stream is active."""

    def __init__(
        self,
        cases: ConversationCases,
        session_factory: Callable[[], Session],
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ):
        self.cases = cases
        self.session_factory = session_factory
        self.context = context
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.token = uuid.uuid4().hex
        self._renewal_task: asyncio.Task[None] | None = None
        self._lost = asyncio.Event()
        self._consumer_finalized = False
        self._consumer_cleanup_succeeded: bool | None = None
        self._consumer_outcome_status: str | None = None
        self._closed = False
        self._readiness_result: dict[str, object] | None = None
        self._activity_guard = None

    def acquire(self) -> bool:
        guard = acquire_workspace_activity(self.workspace_id)
        if guard is None:
            return False
        try:
            with self.session_factory() as db:
                workspace = db.get(Workspace, self.workspace_id)
                if workspace is None or workspace.deleted_at is not None:
                    guard.close()
                    return False
                acquired = self.cases.acquire_lease(
                    db, self.context, self.workspace_id, self.token, self.conversation_id,
                )
        except BaseException:
            guard.close()
            raise
        if not acquired:
            guard.close()
            return False
        self._activity_guard = guard
        return True

    async def start(self, interval_seconds: int = 60) -> None:
        async def renew_forever():
            while True:
                await asyncio.sleep(interval_seconds)
                try:
                    with self.session_factory() as db:
                        if not self.cases.renew_lease(
                            db,
                            self.context,
                            self.workspace_id,
                            self.token,
                            conversation_id=self.conversation_id,
                        ):
                            self._lost.set()
                            return
                except Exception:
                    logger.exception(
                        "Conversation lease renewal failed for workspace %s",
                        self.workspace_id,
                    )
                    self._lost.set()
                    return

        self._renewal_task = asyncio.create_task(renew_forever())

    async def wait_lost(self) -> None:
        await self._lost.wait()

    def mark_consumer_finalized(self, outcome_status: str) -> None:
        """Record that the owning consumer completed its cleanup and finalizer."""
        if self._closed:
            raise RuntimeError("Cannot finalize a conversation consumer after lease close.")
        self._consumer_finalized = True
        self._consumer_outcome_status = outcome_status

    async def close(self) -> dict[str, object]:
        if self._readiness_result is not None:
            return dict(self._readiness_result)
        self._closed = True
        if self._renewal_task is not None:
            self._renewal_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._renewal_task
            self._renewal_task = None
        ready = False
        release_failed = False
        consumer_ready = (
            self._consumer_finalized
            and self._consumer_cleanup_succeeded is True
            and self._consumer_outcome_status in {
                "completed",
                "failed",
                "stopped",
                "cancelled",
            }
            and not self._lost.is_set()
        )
        try:
            with self.session_factory() as db:
                released = self.cases.release_lease(
                    db,
                    self.context,
                    self.workspace_id,
                    self.token,
                    conversation_id=self.conversation_id,
                    confirm_readiness=consumer_ready,
                )
                ready = bool(released and consumer_ready)
        except Exception:
            release_failed = True
            logger.exception(
                "Conversation lease release failed for workspace %s",
                self.workspace_id,
            )
        if ready:
            reason = None
        elif self._lost.is_set():
            reason = "lease_lost"
        elif release_failed:
            reason = "lease_release_failed"
        elif self._consumer_cleanup_succeeded is False:
            reason = "consumer_cleanup_failed"
        elif not self._consumer_finalized:
            reason = "consumer_not_finalized"
        elif self._consumer_cleanup_succeeded is not True:
            reason = "consumer_cleanup_unconfirmed"
        elif self._consumer_outcome_status not in {
            "completed",
            "failed",
            "stopped",
            "cancelled",
        }:
            reason = "turn_not_terminal"
        else:
            reason = "lease_not_owned"
        if self._activity_guard is not None and self._consumer_cleanup_succeeded is True:
            self._activity_guard.close()
            self._activity_guard = None
        elif self._activity_guard is not None:
            self._activity_guard.retain_until_exit()
            self._activity_guard = None
        self._readiness_result = {
            "turn_id": self.token,
            "outcome_status": self._consumer_outcome_status,
            "consumer_finalized": self._consumer_finalized,
            "consumer_cleanup_succeeded": self._consumer_cleanup_succeeded,
            "ready_for_next_run": bool(ready),
            "lease_lost": self._lost.is_set(),
            "reason": reason,
        }
        return dict(self._readiness_result)


def acquire_workspace_lease(
    cases: ConversationCases,
    context: ExecutionContext,
    db: Session,
    workspace_id: str,
    conversation_id: str,
):
    """Create and acquire the lease for one endpoint conversation."""
    if db.in_transaction():
        db.rollback()
    scoped_sessions = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    lease = ConversationLease(
        cases,
        scoped_sessions,
        context,
        workspace_id,
        conversation_id,
    )
    if not lease.acquire():
        raise ConversationLeaseBusyError("Já existe um turno ativo nesta conversa.")
    return lease


async def leased_event_stream(
    lease: ConversationLease, events: AsyncIterator[T]
) -> AsyncIterator[T]:
    """Run an event source independently from the lifetime of its SSE subscriber."""
    queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()
    subscriber_active = True

    async def consume_events() -> None:
        nonlocal subscriber_active
        source_error: Exception | None = None
        cancellation: asyncio.CancelledError | None = None
        try:
            async for event in lease_guarded_events(lease, events):
                if subscriber_active:
                    queue.put_nowait(("event", event))
        except asyncio.CancelledError as exc:
            cancellation = exc
        except Exception as exc:
            source_error = exc
            if not subscriber_active:
                logger.exception("Detached workspace event stream failed after SSE disconnect")
        finally:
            if subscriber_active:
                readiness = await lease.close()
                if source_error is not None:
                    queue.put_nowait(("error", source_error))
                else:
                    queue.put_nowait((
                        "event",
                        {
                            "event": "execution_readiness",
                            "data": json.dumps(readiness, ensure_ascii=False),
                        },
                    ))
                queue.put_nowait(("done", None))
            else:
                await lease.close()
        if cancellation is not None:
            raise cancellation

    task = asyncio.create_task(consume_events())
    _background_event_tasks.add(task)
    task.add_done_callback(_background_event_tasks.discard)
    try:
        while True:
            kind, item = await queue.get()
            if kind == "event":
                yield cast(T, item)
            elif kind == "error":
                raise cast(Exception, item)
            else:
                return
    finally:
        # The SSE connection observes the turn; it does not own turn lifetime.
        subscriber_active = False


async def lease_guarded_events(
    lease: ConversationLease, events: AsyncIterator[T]
) -> AsyncIterator[T]:
    """Fence events; the caller releases the lease after its durable finalization."""
    loss_task: asyncio.Task[None] | None = None
    next_task: asyncio.Future[T] | None = None
    try:
        await lease.start()
        loss_task = asyncio.create_task(lease.wait_lost())
        while True:
            next_task = asyncio.ensure_future(anext(events))
            done, _pending = await asyncio.wait(
                {next_task, loss_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if loss_task in done:
                next_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                    await next_task
                raise ConversationLeaseLostError(
                    "Workspace conversation lease was lost during the active turn."
                )
            try:
                yield next_task.result()
            except StopAsyncIteration:
                return
            finally:
                next_task = None
    finally:
        if next_task is not None and not next_task.done():
            next_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                await next_task
        if loss_task is not None:
            loss_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await loss_task
        close_events = getattr(events, "aclose", None)
        if callable(close_events):
            try:
                await close_events()
            except BaseException:
                lease._consumer_cleanup_succeeded = False
                raise
            else:
                lease._consumer_cleanup_succeeded = True
        else:
            lease._consumer_cleanup_succeeded = True
