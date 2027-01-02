"""Workspace retention and restoration, with caller-managed transactions."""
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import shutil

from sqlalchemy import delete, inspect, select, text
from sqlalchemy.orm import Session

from app.db.workspace_models import (
    EntryConfirmationReceipt, Workspace, WorkspaceCandidate, WorkspaceChat,
    WorkspaceConversation, WorkspaceConversationLease, WorkspaceTurn,
    WorkspaceTurnActivity, WorkspaceTurnSteering,
)
from app.db.workspace_document_export_models import WorkspaceDocumentExport

RETENTION = timedelta(days=30)
logger = logging.getLogger(__name__)
_purge_offset = 0


class WorkspaceNotFoundError(LookupError):
    pass


class WorkspaceBusyError(RuntimeError):
    pass


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _locked(db, workspace_id):
    workspace = db.execute(select(Workspace).where(Workspace.id == workspace_id).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if workspace is None:
        raise WorkspaceNotFoundError(workspace_id)
    return workspace


def _ensure_idle(db, workspace_id, now):
    checks = (
        ("Maestro em execução", select(WorkspaceConversationLease.workspace_id).where(WorkspaceConversationLease.workspace_id == workspace_id, WorkspaceConversationLease.expires_at > now)),
        ("Maestro em execução", select(WorkspaceTurn.id).where(WorkspaceTurn.workspace_id == workspace_id, WorkspaceTurn.outcome_status == "running")),
        ("Busca inicial em andamento", select(EntryConfirmationReceipt.id).where(EntryConfirmationReceipt.workspace_id == workspace_id, EntryConfirmationReceipt.discovery_status.in_(("pending", "running")))),
        ("Exportação em andamento", select(WorkspaceDocumentExport.id).where(WorkspaceDocumentExport.workspace_id == workspace_id, WorkspaceDocumentExport.status.in_(("queued", "running")))),
    )
    for reason, query in checks:
        if db.execute(query.limit(1)).first() is not None:
            raise WorkspaceBusyError(reason)


def move_to_trash(db, workspace_id):
    workspace = _locked(db, workspace_id)
    if workspace.deleted_at is None:
        now = datetime.now(timezone.utc)
        _ensure_idle(db, workspace_id, now)
        workspace.deleted_at = now
        db.flush()
    return workspace


def restore_from_trash(db, workspace_id):
    workspace = _locked(db, workspace_id)
    if workspace.deleted_at is not None:
        if _utc(workspace.deleted_at) + RETENTION <= datetime.now(timezone.utc):
            raise WorkspaceNotFoundError(workspace_id)
        workspace.deleted_at = None
        db.flush()
    return workspace


def list_trash(db):
    now = datetime.now(timezone.utc)
    workspaces = db.execute(select(Workspace).where(Workspace.deleted_at.is_not(None), Workspace.deleted_at > now - RETENTION).order_by(Workspace.deleted_at.desc())).scalars()
    return [dict(id=ws.id, display_title=ws.display_title, descricao_necessidade=ws.descricao_necessidade, deleted_at=_utc(ws.deleted_at), expires_at=_utc(ws.deleted_at) + RETENTION) for ws in workspaces]


def _storage_roots():
    from app.services.agy_storage import _configured_sdk_storage_root
    from app.workspace_core import referential_sources

    roots = [_configured_sdk_storage_root(), referential_sources.ENTRY_REFERENCE_STORAGE_ROOT]
    legacy = getattr(referential_sources, "LEGACY_ENTRY_REFERENCE_STORAGE_ROOT", None)
    if legacy is not None:
        roots.append(legacy)
    return roots


def _remove_files(workspace):
    # Only the workspace-owned subtree may be removed; never trust stored paths
    # or identifiers to escape a configured root (including through symlinks).
    if not workspace.id or workspace.id.startswith("_") or Path(workspace.id).name != workspace.id or workspace.id in (".", ".."):
        raise ValueError("Unsafe workspace identifier")
    roots = [Path(root).resolve() for root in _storage_roots()]
    raw_owned = [root / workspace.id for root in roots]
    if any(path.is_symlink() for path in raw_owned):
        raise ValueError("Workspace storage is a symlink")
    owned = [path.resolve() for path in raw_owned]
    if any(path.parent != root for path, root in zip(owned, roots)):
        raise ValueError("Workspace storage escapes configured root")
    stored = [workspace.sdk_storage_path] + [c.sdk_storage_path for c in workspace.conversations]
    for value in filter(None, stored):
        path = Path(value).resolve()
        if not any(path == target or target in path.parents for target in owned):
            raise ValueError("Unrecognized workspace storage path")
    for path in owned:
        if path.exists():
            shutil.rmtree(path)


def _delete_workspace(db, workspace):
    workspace_id = workspace.id
    for model in (WorkspaceTurnSteering, WorkspaceTurnActivity, WorkspaceChat,
                  WorkspaceConversationLease, WorkspaceTurn, WorkspaceConversation):
        db.execute(delete(model).where(model.workspace_id == workspace_id))
    # Dependents of candidates and workspaces use database ON DELETE CASCADE.
    db.execute(delete(WorkspaceCandidate).where(WorkspaceCandidate.workspace_id == workspace_id))
    if inspect(db.get_bind()).has_table("hydration_pending_signals"):
        db.execute(text("DELETE FROM hydration_pending_signals WHERE workspace_id = :workspace_id"), {"workspace_id": workspace_id})
    if inspect(db.get_bind()).has_table("hydration_runtime_control"):
        db.execute(text("UPDATE hydration_runtime_control SET active_workspace_id = NULL WHERE active_workspace_id = :workspace_id"), {"workspace_id": workspace_id})
        db.execute(text("UPDATE hydration_runtime_control SET focused_workspace_id = NULL, focused_candidate_id = NULL WHERE focused_workspace_id = :workspace_id"), {"workspace_id": workspace_id})
    db.execute(delete(Workspace).where(Workspace.id == workspace_id))


def purge_expired(db, *, limit=20):
    """Best-effort bounded maintenance; each workspace commits independently."""
    from app.services.workspace_activity import acquire_workspace_activity

    global _purge_offset
    now = datetime.now(timezone.utc)
    try:
        query = select(Workspace.id).where(Workspace.deleted_at.is_not(None), Workspace.deleted_at <= now - RETENTION).order_by(Workspace.deleted_at, Workspace.id).limit(limit)
        ids = list(db.execute(query.offset(_purge_offset)).scalars())
        if not ids and _purge_offset:
            _purge_offset = 0
            ids = list(db.execute(query).scalars())
        db.rollback()
    except Exception:
        db.rollback()
        logger.exception("Could not find expired workspaces")
        return 0
    purged = 0
    for workspace_id in ids:
        guard = maestro_guard = None
        try:
            guard = acquire_workspace_activity(workspace_id, exclusive=True)
            if guard is None:
                continue
            maestro_guard = acquire_workspace_activity(workspace_id, exclusive=True, maestro=True)
            if maestro_guard is None:
                continue
            with Session(db.get_bind()) as item_db:
                try:
                    workspace = _locked(item_db, workspace_id)
                    if workspace.deleted_at is None or _utc(workspace.deleted_at) + RETENTION > datetime.now(timezone.utc):
                        continue
                    _ensure_idle(item_db, workspace_id, datetime.now(timezone.utc))
                    _remove_files(workspace)
                    _delete_workspace(item_db, workspace)
                    item_db.commit()
                    purged += 1
                except Exception:
                    item_db.rollback()
                    raise
        except WorkspaceBusyError:
            logger.info("Skipping busy expired workspace %s", workspace_id)
        except Exception:
            logger.exception("Could not purge expired workspace %s", workspace_id)
        finally:
            if maestro_guard is not None:
                maestro_guard.close()
            if guard is not None:
                guard.close()
    _purge_offset = max(0, _purge_offset + len(ids) - purged) if len(ids) == limit else 0
    return purged
