"""Lightweight Workspace Core application errors."""


class CandidateNavigationNotFound(LookupError):
    """Raised when candidate navigation cannot resolve the requested candidate."""


class ReferentialDraftConflict(ValueError):
    """The expected editing state no longer matches the Workspace."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class AnalysisCriteriaNotFound(ValueError):
    """The Workspace or requested criteria version does not exist."""


class AnalysisCriteriaConflict(ValueError):
    def __init__(self, code, current):
        super().__init__(code)
        self.code = code
        self.current = current
