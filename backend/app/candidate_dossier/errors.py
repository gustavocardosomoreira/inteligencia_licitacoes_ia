"""Lightweight Candidate Dossier application errors."""


class ReferentialRevisionConflict(RuntimeError):
    """Retryable failure raised instead of returning mixed-revision content."""


class SourceIdentityConflict(RuntimeError):
    """Raised when hydrated source facts belong to another PNCP identity."""


class CandidateDossierNotFound(LookupError):
    """Raised when the requested Workspace candidate cannot be resolved in scope."""


class ProjectionBudgetExceeded(RuntimeError):
    """Raised when mandatory projection identity cannot fit the configured budget."""
