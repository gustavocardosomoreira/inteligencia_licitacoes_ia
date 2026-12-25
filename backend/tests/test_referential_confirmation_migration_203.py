"""Validate the additive confirmation receipt migration on a disposable SQLite DB."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.workspace_models import ReferentialConfirmationReceipt, ResearchReferentialDraft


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
        with Session(engine) as db:
            db.add(ResearchReferentialDraft(
                workspace_id="existing", draft_id="pending", base_revision_id="rev-1",
                descricao_necessidade="Água sem gás", criterios_json='{}', updated_by="fixture",
            ))
            db.commit()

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
        with Session(engine) as db:
            db.add(ReferentialConfirmationReceipt(
                workspace_id="existing", command_id="completed-command", draft_id="previous-draft",
                base_revision_id="rev-1", draft_version=1, revision_id="rev-1",
                changed=False, confirmed_by="fixture",
            ))
            db.commit()
        with Session(engine) as db:
            receipt = db.get(ReferentialConfirmationReceipt, ("existing", "completed-command"))
            assert receipt is not None
            assert (receipt.draft_id, receipt.revision_id, receipt.changed) == ("previous-draft", "rev-1", False)
        assert existing_rows() == before
        command.downgrade(config, OLD_HEAD)
        assert set(inspect(engine).get_table_names()) == original_tables
        assert existing_rows() == before
        command.upgrade(config, NEW_HEAD)
        assert existing_rows() == before
        with Session(engine) as db:
            assert db.get(ReferentialConfirmationReceipt, ("existing", "completed-command")) is None
            assert db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == NEW_HEAD
    finally:
        engine.dispose()
