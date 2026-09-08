"""Lifecycle helpers for the database lease around the default AGY turn."""

import asyncio
import contextlib
from typing import AsyncIterator, TypeVar
import uuid

from app.services.workspace_service import WorkspaceService


T = TypeVar("T")


class ConversationLeaseBusyError(ValueError):
    """Raised when another turn already owns the workspace conversation."""


class ConversationLease:
    """Owns one workspace lease and renews it while an event stream is active."""

    def __init__(self, service: WorkspaceService, db, workspace_id: str, conversation_id=None):
        self.service = service
        self.db = db
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self.token = uuid.uuid4().hex
        self._renewal_task = None

    def acquire(self) -> bool:
        return self.service.acquire_conversation_lease(
            self.db, self.workspace_id, self.token, self.conversation_id
        )

    async def start(self, interval_seconds: int = 60) -> None:
        async def renew_forever():
            while True:
                await asyncio.sleep(interval_seconds)
                if not self.service.renew_conversation_lease(
                    self.db,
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
        self.service.release_conversation_lease(
            self.db,
            self.workspace_id,
            self.token,
            conversation_id=self.conversation_id,
        )


def acquire_workspace_lease(service: WorkspaceService, db, workspace_id: str, conversation_id=None):
    """Create and acquire the lease for one endpoint conversation."""
    lease = ConversationLease(service, db, workspace_id, conversation_id)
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
