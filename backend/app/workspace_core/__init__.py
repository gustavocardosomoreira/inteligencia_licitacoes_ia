"""Workspace Core public seam with lazy compatibility exports.

Internal callers should import concrete modules so selecting one interface does not
load unrelated cases or persistence adapters at process startup.
"""

from importlib import import_module

_EXPORTS = {
    "AuthorizationDenied": ".execution",
    "AuthorizationPolicy": ".execution",
    "ExecutionContext": ".execution",
    "ExecutionOrigin": ".execution",
    "PermitAllAuthorizationPolicy": ".execution",
    "Principal": ".execution",
    "ReferentialRevisionService": ".referential",
    "ConversationRetentionPort": ".retention",
    "WorkspaceCoreService": ".service",
    "WorkspaceCoreReadPort": ".read_ports",
    "WorkspaceReadPort": ".read_ports",
    "AgentTurnCases": ".cases",
    "BackgroundCases": ".cases",
    "CandidateNavigationCases": ".cases",
    "CandidateNavigationNotFound": ".errors",
    "CandidateDecisionCases": ".cases",
    "ConversationCases": ".cases",
    "FrozenReportCases": ".cases",
    "ResearchCohortCases": ".cases",
    "WorkspaceBrowserCases": ".cases",
    "WorkspaceLifecycleCases": ".cases",
}

__all__ = list(_EXPORTS)

def __getattr__(name: str) -> object:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name, __name__), name)
    globals()[name] = value
    return value

def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
