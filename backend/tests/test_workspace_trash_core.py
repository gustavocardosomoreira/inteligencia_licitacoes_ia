from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.workspace_core.trash import list_trash, move_to_trash, restore_from_trash


def test_trash_and_restore_keep_workspace_data():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Workspace(id="w1", descricao_necessidade="Computadores", criterios_json="{}"))
    db.commit()
    move_to_trash(db, "w1")
    first = list_trash(db)[0]
    assert first["descricao_necessidade"] == "Computadores"
    assert first["expires_at"] - first["deleted_at"] == timedelta(days=30)
    move_to_trash(db, "w1")
    assert list_trash(db)[0]["deleted_at"] == first["deleted_at"]
    restore_from_trash(db, "w1")
    restore_from_trash(db, "w1")
    assert list_trash(db) == []
    assert db.get(Workspace, "w1").descricao_necessidade == "Computadores"


def test_expired_workspace_is_purged_and_other_workspace_survives(tmp_path, monkeypatch):
    from app.workspace_core import trash
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add_all([
        Workspace(id="expired", descricao_necessidade="Antigo", criterios_json="{}", deleted_at=datetime.now(timezone.utc) - timedelta(days=31)),
        Workspace(id="active", descricao_necessidade="Atual", criterios_json="{}"),
    ])
    db.commit()
    monkeypatch.setattr(trash, "_storage_roots", lambda: [tmp_path])
    (tmp_path / "expired").mkdir()
    (tmp_path / "expired" / "source.txt").write_text("source")
    assert trash.purge_expired(db) == 1
    db.expire_all()
    assert db.get(Workspace, "expired") is None
    assert db.get(Workspace, "active") is not None
    assert not (tmp_path / "expired").exists()


def test_busy_workspace_cannot_be_trashed():
    from app.db.workspace_models import WorkspaceTurn
    from app.workspace_core.trash import WorkspaceBusyError
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Workspace(id="w", descricao_necessidade="Pesquisa", criterios_json="{}"))
    db.add(WorkspaceTurn(id="turn", workspace_id="w", outcome_status="running"))
    db.commit()
    with pytest.raises(WorkspaceBusyError):
        move_to_trash(db, "w")
    assert db.get(Workspace, "w").deleted_at is None


def test_purge_retains_workspace_when_storage_is_not_safe(tmp_path, monkeypatch):
    from app.workspace_core import trash
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Workspace(id="w", descricao_necessidade="Pesquisa", criterios_json="{}", sdk_storage_path=str(tmp_path / "other"), deleted_at=datetime.now(timezone.utc) - timedelta(days=31)))
    db.commit()
    monkeypatch.setattr(trash, "_storage_roots", lambda: [tmp_path])
    assert trash.purge_expired(db) == 0
    assert db.get(Workspace, "w") is not None
