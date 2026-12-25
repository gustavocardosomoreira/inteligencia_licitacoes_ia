"""Validate the additive confirmation receipt migration on a disposable SQLite DB."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, create_engine, inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.workspace_models import ReferentialConfirmationReceipt
from datetime import datetime, timezone

import pytest


OLD_HEAD = "f188a3b7c8d9"
NEW_HEAD = "f189a4b8c9d0"
TABLE = "referential_confirmation_receipts"


def test_confirmation_receipt_migration_preserves_existing_drafts(tmp_path, monkeypatch):
    backend = Path(__file__).resolve().parents[1]
    config = Config()
    config.set_main_option("script_location", str(backend / "alembic").replace("%", "%%"))
    url = f"sqlite:///{(tmp_path / 'confirmation-migration.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    command.upgrade(config, OLD_HEAD)
    engine = create_engine(url)
    try:
        original_tables = set(inspect(engine).get_table_names())
        assert TABLE not in original_tables
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO workspaces (id, descricao_necessidade, criterios_json, active_referential_revision)
                VALUES ('existing', 'Água', '{}', 'rev-1')
            """))
        with engine.begin() as connection:
            table = Table("research_referential_drafts", MetaData(), autoload_with=connection)
            now = datetime.now(timezone.utc)
            connection.execute(table.insert(), {"workspace_id": "existing", "draft_id": "pending",
                "base_revision_id": "rev-1", "descricao_necessidade": "Água sem gás", "criterios_json": "{}",
                "version": 1, "updated_by": "fixture", "created_at": now, "updated_at": now})

        def existing_rows():
            with engine.connect() as connection:
                return [connection.execute(text(f"SELECT * FROM {table}")).all()
                        for table in ("workspaces", "research_referential_drafts")]

        before = existing_rows()
        command.upgrade(config, NEW_HEAD)
        schema = inspect(engine)
        assert set(schema.get_table_names()) == original_tables | {TABLE}
        assert schema.get_pk_constraint(TABLE)["constrained_columns"] == ["workspace_id", "command_id"]
        assert any(fk["referred_table"] == "workspaces" and fk["options"].get("ondelete") == "CASCADE"
                   for fk in schema.get_foreign_keys(TABLE))
        with engine.begin() as connection:
            receipts = Table(TABLE, MetaData(), autoload_with=connection)
            connection.execute(receipts.insert(), {"workspace_id": "existing", "command_id": "completed-command",
                "draft_id": "previous-draft", "base_revision_id": "rev-1", "draft_version": 1,
                "revision_id": "rev-1", "changed": False, "confirmed_by": "fixture", "confirmed_at": now})
        with engine.connect() as connection:
            receipt = connection.execute(receipts.select()).mappings().one()
            assert (receipt["draft_id"], receipt["revision_id"], receipt["changed"]) == ("previous-draft", "rev-1", False)
        assert existing_rows() == before
        command.downgrade(config, OLD_HEAD)
        assert set(inspect(engine).get_table_names()) == original_tables
        assert existing_rows() == before
        command.upgrade(config, NEW_HEAD)
        assert existing_rows() == before
        with Session(engine) as db:
            assert db.execute(text(f"SELECT COUNT(*) FROM {TABLE}")).scalar_one() == 0
            assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == NEW_HEAD
    finally:
        engine.dispose()


EPHEMERAL_HEAD = "f190b5c9d0e1"


def test_ephemeral_migration_preserves_confirmed_rows_and_refuses_pending_drafts(tmp_path, monkeypatch):
    backend = Path(__file__).resolve().parents[1]
    config = Config()
    config.set_main_option("script_location", str(backend / "alembic").replace("%", "%%"))
    url = f"sqlite:///{(tmp_path / 'ephemeral-migration.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    command.upgrade(config, NEW_HEAD)
    engine = create_engine(url)
    try:
        now = datetime.now(timezone.utc)
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, descricao_necessidade, criterios_json) VALUES ('existing', 'Água', '{}')"))
            table = Table("research_referential_drafts", MetaData(), autoload_with=connection)
            connection.execute(table.insert(), {"workspace_id": "existing", "draft_id": "pending",
                "base_revision_id": "rev-1", "descricao_necessidade": "Água sem gás", "criterios_json": "{}",
                "version": 1, "updated_by": "fixture", "created_at": now, "updated_at": now})
        with pytest.raises(RuntimeError, match="nonempty research_referential_drafts"):
            command.upgrade(config, EPHEMERAL_HEAD)
        with engine.begin() as connection:
            assert connection.execute(table.select()).mappings().one()["draft_id"] == "pending"
            # Dispose of the synthetic fixture only, then test the empty-draft upgrade.
            connection.execute(table.delete())
            original = connection.execute(text("SELECT * FROM workspaces")).all()
            receipts = Table(TABLE, MetaData(), autoload_with=connection)
            connection.execute(receipts.insert(), {"workspace_id": "existing", "command_id": "old-command",
                "draft_id": "previous-draft", "base_revision_id": "rev-1", "draft_version": 1,
                "revision_id": "rev-1", "changed": False, "confirmed_by": "fixture", "confirmed_at": now})
        command.upgrade(config, EPHEMERAL_HEAD)
        assert "research_referential_drafts" not in inspect(engine).get_table_names()
        assert {c["name"] for c in inspect(engine).get_columns(TABLE)} >= {"request_fingerprint", "revision_id"}
        with Session(engine) as db:
            old = db.get(ReferentialConfirmationReceipt, ("existing", "old-command"))
            assert old.revision_id == "rev-1" and not old.changed and old.request_fingerprint is None
            db.add(ReferentialConfirmationReceipt(workspace_id="existing", command_id="new-command",
                base_revision_id="rev-1", request_fingerprint="1" * 64, revision_id="rev-1", changed=False,
                confirmed_by="fixture"))
            db.commit()
        with pytest.raises(RuntimeError, match="nonempty referential_confirmation_receipts"):
            command.downgrade(config, NEW_HEAD)
        with engine.begin() as connection:
            assert connection.execute(text("SELECT * FROM workspaces")).all() == original
            assert connection.execute(text(f"SELECT COUNT(*) FROM {TABLE}")).scalar_one() == 2
            # Only the synthetic test receipts are removed to exercise empty rollback.
            connection.execute(text(f"DELETE FROM {TABLE}"))
        command.downgrade(config, NEW_HEAD)
        assert "research_referential_drafts" in inspect(engine).get_table_names()
        command.upgrade(config, EPHEMERAL_HEAD)
        assert "research_referential_drafts" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.execute(text("SELECT * FROM workspaces")).all() == original
    finally:
        engine.dispose()


def test_conversation_revision_marker_migration_leaves_existing_history_unknown(tmp_path, monkeypatch):
    backend = Path(__file__).resolve().parents[1]
    config = Config()
    config.set_main_option("script_location", str(backend / "alembic").replace("%", "%%"))
    url = f"sqlite:///{(tmp_path / 'conversation-revision.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    command.upgrade(config, EPHEMERAL_HEAD)
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, descricao_necessidade, criterios_json, active_referential_revision) VALUES ('existing', 'Banco', '{}', 'rev-2')"))
            connection.execute(text("INSERT INTO workspace_conversations (id, workspace_id, title, sdk_conversation_id) VALUES ('existing-c', 'existing', 'Existing', 'known-sdk')"))
            before = connection.execute(text("SELECT id, workspace_id, title, sdk_conversation_id FROM workspace_conversations WHERE id='existing-c'")).one()
        command.upgrade(config, "f191c6d0e1f2")
        with engine.connect() as connection:
            row = connection.execute(text("SELECT id, workspace_id, title, sdk_conversation_id, last_referential_revision FROM workspace_conversations WHERE id='existing-c'")).one()
            assert tuple(row) == (*tuple(before), None)
        command.downgrade(config, EPHEMERAL_HEAD)
        assert "last_referential_revision" not in {col["name"] for col in inspect(engine).get_columns("workspace_conversations")}
        command.upgrade(config, "f191c6d0e1f2")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT last_referential_revision FROM workspace_conversations WHERE id='existing-c'")).scalar_one() is None
    finally:
        engine.dispose()
