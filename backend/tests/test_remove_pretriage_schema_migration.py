from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


RETIRED_WORKSPACE_COLUMNS = {"auto_triage_enabled"}
RETIRED_CANDIDATE_COLUMNS = {
    "blended_rank",
    "triagem_resultado",
    "triagem_justificativa",
    "triagem_avaliado_em",
    "user_flag",
    "user_flag_at",
}


def test_remove_pretriage_schema_migration_supports_forward_and_rollback(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'remove-pretriage.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "b1c2d3e4f519")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    workspace_columns = {column["name"] for column in inspector.get_columns("workspaces")}
    candidate_columns = {column["name"] for column in inspector.get_columns("workspace_candidates")}
    candidate_indexes = {index["name"] for index in inspector.get_indexes("workspace_candidates")}
    assert RETIRED_WORKSPACE_COLUMNS.issubset(workspace_columns)
    assert RETIRED_CANDIDATE_COLUMNS.issubset(candidate_columns)
    assert "ix_workspace_candidates_blended_rank" in candidate_indexes

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspaces (id, descricao_necessidade, criterios_json, auto_triage_enabled) "
                "VALUES ('migration-workspace', 'objeto', '{}', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO workspace_candidates "
                "(id, workspace_id, numero_controle_pncp, blended_rank, triagem_resultado, user_flag) "
                "VALUES (1, 'migration-workspace', 'pncp-1', 0.91, 'MATCH', 'highlighted')"
            )
        )

    command.upgrade(config, "head")
    inspector = inspect(engine)
    workspace_columns = {column["name"] for column in inspector.get_columns("workspaces")}
    candidate_columns = {column["name"] for column in inspector.get_columns("workspace_candidates")}
    candidate_indexes = {index["name"] for index in inspector.get_indexes("workspace_candidates")}
    assert not RETIRED_WORKSPACE_COLUMNS.intersection(workspace_columns)
    assert not RETIRED_CANDIDATE_COLUMNS.intersection(candidate_columns)
    assert "ix_workspace_candidates_blended_rank" not in candidate_indexes
    with engine.connect() as connection:
        preserved = connection.execute(
            text("SELECT numero_controle_pncp FROM workspace_candidates WHERE id = 1")
        ).scalar_one()
    assert preserved == "pncp-1"

    command.downgrade(config, "b1c2d3e4f519")
    inspector = inspect(engine)
    workspace_columns = {column["name"] for column in inspector.get_columns("workspaces")}
    candidate_columns = {column["name"] for column in inspector.get_columns("workspace_candidates")}
    candidate_indexes = {index["name"] for index in inspector.get_indexes("workspace_candidates")}
    assert RETIRED_WORKSPACE_COLUMNS.issubset(workspace_columns)
    assert RETIRED_CANDIDATE_COLUMNS.issubset(candidate_columns)
    assert "ix_workspace_candidates_blended_rank" in candidate_indexes
