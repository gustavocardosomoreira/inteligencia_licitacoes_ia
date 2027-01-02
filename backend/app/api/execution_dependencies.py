"""Shared HTTP execution-scope dependencies for API adapters."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.workspace_models import Workspace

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


def require_active_workspace(request: Request, db: Session = Depends(get_db)):
    """Guard request-scoped access until the response is finished."""
    workspace_id = request.path_params.get("workspace_id")
    if not workspace_id:
        yield
        return
    path = request.url.path.rstrip("/")
    if (request.method == "DELETE" and path == f"/api/workspace/{workspace_id}") or (request.method == "POST" and path == f"/api/workspace/{workspace_id}/restore"):
        yield
        return
    def is_active():
        # The request may stream for a long time. Return the connection to the
        # pool before yielding while retaining the workspace activity guard.
        with Session(bind=db.get_bind()) as lookup:
            workspace = lookup.get(Workspace, workspace_id)
            return workspace is not None and workspace.deleted_at is None

    if not is_active():
        raise HTTPException(404, "Workspace não encontrado")
    from app.services.workspace_activity import acquire_workspace_activity
    guard = acquire_workspace_activity(workspace_id)
    if guard is None:
        raise HTTPException(409, "Workspace ocupado")
    try:
        if not is_active():
            raise HTTPException(404, "Workspace não encontrado")
        yield
    finally:
        guard.close()
