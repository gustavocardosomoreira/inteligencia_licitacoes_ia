"""Lifecycle helpers for the database lease around the default AGY turn."""

import asyncio
import contextlib
from typing import AsyncIterator, Callable, TypeVar
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.workspace_core import ConversationCases, ExecutionContext


T = TypeVar("T")


class ConversationLeaseBusyError(ValueError):
    """Raised when another turn already owns the workspace conversation."""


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
        self._renewal_task = None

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
                with self.session_factory() as db:
                    if not self.cases.renew_lease(
                        db,
                        self.context,
                        self.workspace_id,
                        self.token,
                        conversation_id=self.conversation_id,
                    ):
                        return

        self._renewal_task = asyncio.create_task(renew_forever())

    async def close(self) -> None:
        if self._renewal_task is not None:
            self._renewal_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._renewal_task
            self._renewal_task = None
        with self.session_factory() as db:
            self.cases.release_lease(
                db,
                self.context,
                self.workspace_id,
                self.token,
                conversation_id=self.conversation_id,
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
    """Wrap an async event stream with renewal and guaranteed release."""
    await lease.start()
    try:
        async for event in events:
            yield event
    finally:
        # Closing an async generator from the outside does not implicitly
        # close the generator consumed by ``async for``. The workspace stream
        # owns turn finalization in that inner generator, so close it before
        # releasing the lease when a client disconnects mid-response.
        try:
            close_events = getattr(events, "aclose", None)
            if callable(close_events):
                await close_events()
        finally:
            await lease.close()
