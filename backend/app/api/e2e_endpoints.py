"""Authenticated test-support endpoints for deterministic browser E2E setup."""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceConversationLease
from app.services.e2e_agent import require_e2e_request


router = APIRouter(prefix="/api/e2e", tags=["E2E"])


class E2EWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.get("/identity")
def e2e_identity(request: Request):
    require_e2e_request(request)
    return {
        "e2e_mode": True,
        "sha": os.getenv("APP_COMMIT_SHA") or os.getenv("RAILWAY_GIT_COMMIT_SHA") or "local",
    }


@router.post("/workspaces", status_code=201)
def create_e2e_workspace(
    req: E2EWorkspaceRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    require_e2e_request(request)
    workspace = Workspace(
        descricao_necessidade=req.name,
        criterios_json=json.dumps({"criterio_completo": True, "objeto": req.name}),
        total_candidates=0,
        status="ready",
        tipo_busca="editais",
        auto_triage_enabled=False,
    )
    db.add(workspace)
    db.flush()
    conversation = WorkspaceConversation(
        workspace_id=workspace.id,
        title="Conversa Principal",
    )
    db.add(conversation)
    db.commit()
    db.refresh(workspace)
    db.refresh(conversation)
    return {
        "workspace_id": workspace.id,
        "conversation_id": conversation.id,
        "name": workspace.descricao_necessidade,
    }


@router.delete("/workspaces/{workspace_id}", status_code=204)
def delete_e2e_workspace(
    workspace_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    require_e2e_request(request)
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id).one_or_none()
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace E2E não encontrado.")
    (
        db.query(WorkspaceConversationLease)
        .filter_by(workspace_id=workspace_id)
        .delete(synchronize_session=False)
    )
    db.delete(workspace)
    db.commit()
    return None
