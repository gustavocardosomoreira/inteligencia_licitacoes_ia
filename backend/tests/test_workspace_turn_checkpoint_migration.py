from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_turn_checkpoint_migration_supports_forward_and_rollback(tmp_path, monkeypatch):
    # Alembic's env module normally gives the deployed DATABASE_URL precedence
    # over the test config; isolate this migration test to its temporary DB.
    from app.core.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'turn-checkpoint.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
            "VALUES ('migration-workspace', 'objeto', '{}')"
        ))
        connection.execute(text(
            "INSERT INTO workspace_turns "
            "(id, workspace_id, started_at, outcome_status, checkpoint_id, checkpoint_question, checkpoint_options_json) "
            "VALUES ('migration-turn', 'migration-workspace', CURRENT_TIMESTAMP, 'running', 'chk_1', 'question', '[]')"
        ))

    inspector = inspect(engine)
    columns = [col["name"] for col in inspector.get_columns("workspace_turns")]
    assert "checkpoint_id" in columns
    assert "checkpoint_question" in columns
    assert "checkpoint_options_json" in columns

    command.downgrade(config, "6f3b2d9c4a10")
    
    inspector = inspect(engine)
    columns = [col["name"] for col in inspector.get_columns("workspace_turns")]
    assert "checkpoint_id" not in columns
    assert "checkpoint_question" not in columns
    assert "checkpoint_options_json" not in columns
