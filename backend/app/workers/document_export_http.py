"""Private HTTP surface for artifacts owned by the document-export worker."""

from __future__ import annotations

import hmac

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import _utcnow, as_utc
from app.db.session import get_db
from app.db.workspace_document_export_models import WorkspaceDocumentExport
from app.workers.document_export_tasks import artifact_path, cleanup_expired_artifacts


app = FastAPI(title="Workspace Document Export Worker")


def _authorize_worker_request(x_download_worker_token: str | None = Header(default=None)) -> None:
    configured = settings.DOWNLOAD_WORKER_TOKEN.strip()
    if configured and not hmac.compare_digest(x_download_worker_token or "", configured):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/artifacts/{job_id}", dependencies=[Depends(_authorize_worker_request)])
def get_artifact(job_id: str, db: Session = Depends(get_db)):
    job = db.get(WorkspaceDocumentExport, job_id)
    if job is None or job.status not in {"completed", "completed_partial"}:
        raise HTTPException(status_code=404, detail="Artifact not available")
    artifact_key = job.artifact_key
    filename = job.filename
    workspace_id = job.workspace_id
    expires_at = job.expires_at
    # File I/O must not hold the transaction opened by the durable-row read.
    if db.in_transaction():
        db.rollback()
    if expires_at is not None and as_utc(expires_at) <= _utcnow():
        cleanup_expired_artifacts()
        raise HTTPException(status_code=410, detail="Artifact expired")
    if not artifact_key:
        raise HTTPException(status_code=404, detail="Artifact not available")
    try:
        path = artifact_path(artifact_key)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Artifact not available") from exc
    if not path.exists():
        raise HTTPException(status_code=404, detail="Artifact not available")
    return FileResponse(
        path=path,
        media_type="application/zip",
        filename=filename or f"workspace_{workspace_id[:8]}_documentos.zip",
    )
