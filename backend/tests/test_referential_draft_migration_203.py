"""Install and remove the formal draft schema without rewriting confirmed data."""

from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, create_engine, inspect, select, text
from sqlalchemy.orm import Session


OLD_HEAD = "f187f2a6b7c8"
DRAFT_HEAD = "f188a3b7c8d9"
DRAFT_TABLE = "research_referential_drafts"


def test_formal_draft_migration_roundtrip_preserves_confirmed_data(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.db.workspace_models import ResearchReferentialDraft

    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    url = f"sqlite:///{(tmp_path / 'referential-draft-migration.db').as_posix()}"
    # env.py takes precedence from settings; pin both to this disposable file.
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, OLD_HEAD)

    engine = create_engine(url)
    try:
        old_tables = set(inspect(engine).get_table_names())
        assert DRAFT_TABLE not in old_tables
        metadata = MetaData()
        tables = {name: Table(name, metadata, autoload_with=engine) for name in (
            "workspaces", "research_referential_revisions",
            "workspace_analysis_criteria_versions", "frozen_reports",
        )}
        now = datetime.now(timezone.utc)
        with engine.begin() as connection:
            connection.execute(tables["workspaces"].insert(), {
                "id": "ws-existing", "descricao_necessidade": "Água mineral",
                "criterios_json": '{"objeto":"Água mineral"}',
                "active_referential_revision": "rev-2", "analysis_criteria_version": 1,
            })
            connection.execute(tables["research_referential_revisions"].insert(), [
                {"id": "confirmed-1", "workspace_id": "ws-existing", "revision_id": "rev-1",
                 "sequence": 1, "descricao_necessidade": "Água potável", "criterios_json": "{}",
                 "confirmed_by": "fixture", "confirmed_at": now},
                {"id": "confirmed-2", "workspace_id": "ws-existing", "revision_id": "rev-2",
                 "sequence": 2, "descricao_necessidade": "Água mineral",
                 "criterios_json": '{"objeto":"Água mineral"}',
                 "confirmed_by": "fixture", "confirmed_at": now},
            ])
            connection.execute(tables["workspace_analysis_criteria_versions"].insert(), {
                "workspace_id": "ws-existing", "version": 1, "referential_revision": "rev-2",
                "text": "Comparar por galão", "updated_at": now,
            })
            connection.execute(tables["frozen_reports"].insert(), {
                "id": "report-existing", "workspace_id": "ws-existing",
                "referential_revision": "rev-1", "metric": "median",
                "sample_hash": "legacy-snapshot", "created_at": now,
                "sensitivity_analysis_json": "{}", "statistics_result_json": '{"median":12}',
            })

        def confirmed_rows():
            with engine.connect() as connection:
                return {name: [dict(row) for row in connection.execute(
                    select(table).order_by(*table.primary_key.columns)
                ).mappings()] for name, table in tables.items()}

        before = confirmed_rows()
        command.upgrade(config, DRAFT_HEAD)
        assert set(inspect(engine).get_table_names()) == old_tables | {DRAFT_TABLE}
        assert confirmed_rows() == before
        schema = inspect(engine)
        assert schema.get_pk_constraint(DRAFT_TABLE)["constrained_columns"] == ["workspace_id"]
        assert any(unique["column_names"] == ["draft_id"]
                   for unique in schema.get_unique_constraints(DRAFT_TABLE))
        assert any(fk["constrained_columns"] == ["workspace_id"]
                   and fk["referred_table"] == "workspaces"
                   and fk["referred_columns"] == ["id"]
                   and fk["options"].get("ondelete") == "CASCADE"
                   for fk in schema.get_foreign_keys(DRAFT_TABLE))
        with Session(engine) as db:
            assert db.get(ResearchReferentialDraft, "ws-existing") is None
            draft = ResearchReferentialDraft(
                workspace_id="ws-existing", base_revision_id="rev-2",
                descricao_necessidade="Água mineral sem gás", criterios_json='{"objeto":"Água mineral sem gás"}',
                updated_by="fixture",
            )
            db.add(draft)
            db.flush()
            draft_id = draft.draft_id
            db.commit()
        engine.dispose()
        with Session(engine) as db:
            saved = db.get(ResearchReferentialDraft, "ws-existing")
            assert saved is not None
            assert saved.draft_id == draft_id
            assert saved.version == 1
            assert saved.base_revision_id == "rev-2"
            assert saved.descricao_necessidade == "Água mineral sem gás"
            assert saved.criterios_json == '{"objeto":"Água mineral sem gás"}'
            assert saved.updated_by == "fixture"
        assert confirmed_rows() == before

        command.downgrade(config, OLD_HEAD)
        assert set(inspect(engine).get_table_names()) == old_tables
        assert confirmed_rows() == before
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == OLD_HEAD

        command.upgrade(config, DRAFT_HEAD)
        assert set(inspect(engine).get_table_names()) == old_tables | {DRAFT_TABLE}
        assert confirmed_rows() == before
        with Session(engine) as db:
            # Rolling back the schema deliberately removes drafts, not confirmed data.
            assert db.get(ResearchReferentialDraft, "ws-existing") is None
            assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == DRAFT_HEAD
    finally:
        engine.dispose()
