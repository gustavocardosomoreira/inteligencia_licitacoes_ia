"""Lightweight public contract for hydration lifecycle and acknowledgements."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class HydrationLifecycle(str, Enum):
    DRAINING = "draining"
    IDLE_COMPLETE = "idle_complete"
    IDLE_DEFERRED = "idle_deferred"


class HydrationWakeStatus(str, Enum):
    STARTED = "started"
    ALREADY_RUNNING = "already_running"
    IDLE = "idle"


@dataclass(frozen=True)
class HydrationSnapshot:
    state: HydrationLifecycle
    session_id: Optional[str]


@dataclass(frozen=True)
class HydrationWakeAcknowledgement:
    status: HydrationWakeStatus
    state: HydrationLifecycle
    session_id: Optional[str]
