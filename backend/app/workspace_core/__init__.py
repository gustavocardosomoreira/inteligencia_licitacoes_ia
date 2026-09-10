"""Workspace Core public interfaces.

The module owns workspace scope, referential lifecycle, candidate decisions and
durable conversation application cases. Agent runtime and Procurement consume
these interfaces without becoming owners of workspace invariants.
"""

from .execution import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    Principal,
)
from .referential import ReferentialRevisionService
from .service import WorkspaceCoreService
from .cases import (
    AgentTurnCases,
    BackgroundCases,
    CandidateDecisionCases,
    ConversationCases,
    FrozenReportCases,
    ResearchCohortCases,
    WorkspaceLifecycleCases,
)

__all__ = [
    "AgentTurnCases",
    "BackgroundCases",
    "AuthorizationDenied",
    "AuthorizationPolicy",
    "CandidateDecisionCases",
    "ConversationCases",
    "ExecutionContext",
    "ExecutionOrigin",
    "FrozenReportCases",
    "PermitAllAuthorizationPolicy",
    "Principal",
    "ReferentialRevisionService",
    "ResearchCohortCases",
    "WorkspaceLifecycleCases",
    "WorkspaceCoreService",
]
