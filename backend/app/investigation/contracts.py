"""Lightweight Investigation lifecycle contracts shared by HTTP and cases."""

from enum import Enum


class InvestigationLifecycleStatus(str, Enum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"
