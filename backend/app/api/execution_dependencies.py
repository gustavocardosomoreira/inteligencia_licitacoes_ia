"""Shared HTTP execution-scope dependencies for API adapters."""

from fastapi import Request

from app.workspace_core import (
    AuthorizationPolicy,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
)


def get_execution_context(request: Request) -> ExecutionContext:
    """Build the HTTP scope server-side; request bodies never define identity."""
    return ExecutionContext.http(request.path_params.get("workspace_id"))


def get_authorization_policy() -> AuthorizationPolicy:
    """Compatibility policy only; deliberately not an authentication implementation."""
    return PermitAllAuthorizationPolicy()
