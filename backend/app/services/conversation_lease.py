"""Lifecycle helpers for the database lease around the default AGY turn."""

import asyncio
import contextlib
import logging
from typing import AsyncIterator, Callable, TypeVar, cast
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.workspace_core import ConversationCases, ExecutionContext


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
        conversation_id=None,
    ):
        self.cases = cases
        self.session_factory = session_factory
        self.context = context
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.token = uuid.uuid4().hex
        self._renewal_task: asyncio.Task[None] | None = None
        self._lost = asyncio.Event()

    def acquire(self) -> bool:
        with self.session_factory() as db:
            return self.cases.acquire_lease(
                db,
                self.context,
                self.workspace_id,
                self.token,
                self.conversation_id,
            )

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

    async def close(self) -> None:
        if self._renewal_task is not None:
            self._renewal_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._renewal_task
            self._renewal_task = None
        try:
            with self.session_factory() as db:
                self.cases.release_lease(
                    db,
                    self.context,
                    self.workspace_id,
                    self.token,
                    conversation_id=self.conversation_id,
                )
        except Exception:
            logger.exception(
                "Conversation lease release failed for workspace %s",
                self.workspace_id,
            )


def acquire_workspace_lease(
    cases: ConversationCases,
    context: ExecutionContext,
    db: Session,
    workspace_id: str,
    conversation_id=None,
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
        try:
            try:
                async for event in lease_guarded_events(lease, events):
                    if subscriber_active:
                        queue.put_nowait(("event", event))
            finally:
                await lease.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if subscriber_active:
                queue.put_nowait(("error", exc))
            else:
                logger.exception("Detached workspace event stream failed after SSE disconnect")
        finally:
            if subscriber_active:
                queue.put_nowait(("done", None))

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
            await close_events()
