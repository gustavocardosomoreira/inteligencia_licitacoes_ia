from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_candidate_decision_migration_supports_forward_and_rollback(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'candidate-decisions.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "candidate_decision_states",
        "candidate_decision_events",
        "research_cohorts",
        "research_cohort_members",
        "frozen_reports",
        "frozen_report_entries",
    }
    assert expected.issubset(tables)

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
                "VALUES ('migration-workspace', 'objeto', '{}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO workspace_candidates "
                "(id, workspace_id, numero_controle_pncp) "
                "VALUES (1, 'migration-workspace', 'pncp-1')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO candidate_decision_states "
                "(workspace_id, candidate_id, quick_viability, semantic_triage, user_disposition, "
                "analysis_lifecycle, evidence_eligibility, created_at, updated_at) "
                "VALUES ('migration-workspace', 1, 'unknown', 'unknown', 'neutral', 'not_started', "
                "'unknown', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )

    command.downgrade(config, "6f3b2d9c4a10")
    tables = set(inspect(engine).get_table_names())
    assert not expected.intersection(tables)
