from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_experiential_memory_migration_supports_forward_and_rollback(
    tmp_path, monkeypatch
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'workspace-memory.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("workspaces")
        }
        assert "experiential_memory_json" in columns

        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO workspaces "
                    "(id, descricao_necessidade, criterios_json, experiential_memory_json) "
                    "VALUES ('memory-workspace', 'objeto', '{}', :memory)"
                ),
                {
                    "memory": '{"schema_version": 1, "entries": []}',
                },
            )
            stored = connection.execute(
                text(
                    "SELECT experiential_memory_json FROM workspaces "
                    "WHERE id = 'memory-workspace'"
                )
            ).scalar_one()
        assert '"schema_version": 1' in stored

        command.downgrade(config, "b7d4e6f8a9c1")
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("workspaces")
        }
        assert "experiential_memory_json" not in columns
    finally:
        engine.dispose()
