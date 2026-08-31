from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_turn_activity_migration_supports_forward_and_rollback(tmp_path, monkeypatch):
    # Alembic's env module normally gives the deployed DATABASE_URL precedence
    # over the test config; isolate this migration test to its temporary DB.
    from app.core.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'turn-activity.db').as_posix()}"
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
            "(id, workspace_id, started_at, outcome_status) "
            "VALUES ('migration-turn', 'migration-workspace', CURRENT_TIMESTAMP, 'running')"
        ))
        connection.execute(text(
            "INSERT INTO workspace_turn_activities "
            "(workspace_id, turn_id, sequence, step_id, event_type, status, summary, metadata_json, created_at, updated_at) "
            "VALUES ('migration-workspace', 'migration-turn', 0, 'turn', 'turn', 'running', 'Turn iniciado.', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))

    tables = set(inspect(engine).get_table_names())
    assert {"workspace_turns", "workspace_turn_activities"}.issubset(tables)
    turn_columns = {column["name"] for column in inspect(engine).get_columns("workspace_turns")}
    assert {
        "parent_turn_id",
        "trajectory_id",
        "trajectory_kind",
        "sdk_trajectory_id",
        "trajectory_label",
    }.issubset(turn_columns)

    # #94 is the next linear revision after the integrated #102/#103 head.
    command.downgrade(config, "8c9e1f4a7b2d")
    turn_columns = {column["name"] for column in inspect(engine).get_columns("workspace_turns")}
    assert not {
        "parent_turn_id",
        "trajectory_id",
        "trajectory_kind",
        "sdk_trajectory_id",
        "trajectory_label",
    }.intersection(turn_columns)

    command.downgrade(config, "2f4a6e1b9c02")
    assert "workspace_turn_activities" not in inspect(engine).get_table_names()
    assert "workspace_turns" not in inspect(engine).get_table_names()
