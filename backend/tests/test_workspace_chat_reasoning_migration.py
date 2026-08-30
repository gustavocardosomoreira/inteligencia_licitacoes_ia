from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.core.config import settings


def test_existing_chat_history_survives_reasoning_migration(tmp_path, monkeypatch):
    database_path = tmp_path / "workspace-chat-migration.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", database_url)

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "16deba2d2515")

    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
            "VALUES ('workspace-legacy', 'Água mineral', '{}')"
        ))
        connection.execute(text(
            "INSERT INTO workspace_chats (workspace_id, role, content) "
            "VALUES ('workspace-legacy', 'assistant', 'Mensagem anterior')"
        ))

    command.upgrade(config, "head")

    columns = {column["name"] for column in inspect(engine).get_columns("workspace_chats")}
    assert "reasoning" in columns
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT content, reasoning FROM workspace_chats WHERE workspace_id = 'workspace-legacy'"
        )).one()
    assert row.content == "Mensagem anterior"
    assert row.reasoning is None
