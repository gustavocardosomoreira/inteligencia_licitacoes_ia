"""Lightweight Workspace Core application errors."""


class CandidateNavigationNotFound(LookupError):
    """Raised when candidate navigation cannot resolve the requested candidate."""
