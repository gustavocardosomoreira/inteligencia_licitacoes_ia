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
from .retention import ConversationRetentionPort
from .service import WorkspaceCoreService
from .read_ports import WorkspaceCoreReadPort, WorkspaceReadPort
from .cases import (
    AgentTurnCases,
    BackgroundCases,
    CandidateNavigationCases,
    CandidateNavigationNotFound,
    CandidateDecisionCases,
    ConversationCases,
    FrozenReportCases,
    ResearchCohortCases,
    WorkspaceBrowserCases,
    WorkspaceLifecycleCases,
)

__all__ = [
    "AgentTurnCases",
    "BackgroundCases",
    "AuthorizationDenied",
    "AuthorizationPolicy",
    "CandidateDecisionCases",
    "CandidateNavigationCases",
    "CandidateNavigationNotFound",
    "ConversationCases",
    "ConversationRetentionPort",
    "ExecutionContext",
    "ExecutionOrigin",
    "FrozenReportCases",
    "PermitAllAuthorizationPolicy",
    "Principal",
    "ReferentialRevisionService",
    "ResearchCohortCases",
    "WorkspaceBrowserCases",
    "WorkspaceLifecycleCases",
    "WorkspaceCoreService",
    "WorkspaceCoreReadPort",
    "WorkspaceReadPort",
]
