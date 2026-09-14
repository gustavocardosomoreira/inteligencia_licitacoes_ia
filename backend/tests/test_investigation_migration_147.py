from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_investigation_migration_supports_forward_and_rollback(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'investigation-147-migration.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    expected = {
        "workspace_investigations",
        "investigation_candidate_links",
        "investigation_scope_snapshots",
        "investigation_scope_members",
        "investigation_trajectories",
        "investigation_checkpoints",
    }
    assert expected.issubset(set(inspector.get_table_names()))

    trajectory_fks = {
        fk["constrained_columns"][0]: fk.get("options", {}).get("ondelete")
        for fk in inspector.get_foreign_keys("investigation_trajectories")
        if fk["constrained_columns"]
    }
    assert trajectory_fks["conversation_id"] == "SET NULL"
    assert trajectory_fks["root_turn_id"] == "SET NULL"
    assert trajectory_fks["child_turn_id"] == "SET NULL"

    checkpoint_fks = {
        fk["constrained_columns"][0]: fk.get("options", {}).get("ondelete")
        for fk in inspector.get_foreign_keys("investigation_checkpoints")
        if fk["constrained_columns"]
    }
    assert checkpoint_fks["conversation_id"] == "SET NULL"
    assert checkpoint_fks["turn_id"] == "SET NULL"
    assert checkpoint_fks["trajectory_id"] == "SET NULL"

    command.downgrade(config, "d2e3f4a5b620")
    assert not expected.intersection(set(inspect(engine).get_table_names()))
