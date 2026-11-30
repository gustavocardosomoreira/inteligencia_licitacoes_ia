from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_active_turn_steering_migration_contains_durable_queue_and_message_identity():
    migration = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "f149a1b2c3d4_add_active_turn_steering.py"
    ).read_text(encoding="utf-8")

    assert 'down_revision = "e4b7c9d2a610"' in migration
    assert '"workspace_turn_steering"' in migration
    assert '"client_message_id"' in migration
    assert '"delivery_state"' in migration
    assert '"uq_workspace_turn_steering_idempotency"' in migration
    assert '"uq_workspace_turn_steering_sequence"' in migration


def test_t09_queue_envelope_migration_is_additive_and_reversible():
    migration = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "f181b2c3d4e5_add_turn_queue_envelope.py"
    ).read_text(encoding="utf-8")

    assert 'revision = "f181b2c3d4e5"' in migration
    assert 'down_revision = "f180a1b2c3d4"' in migration
    assert 'op.add_column(' in migration
    assert '"workspace_turn_steering"' in migration
    assert 'sa.Column("envelope_json", sa.Text(), nullable=True)' in migration
    assert 'op.drop_column("workspace_turn_steering", "envelope_json")' in migration


def test_t09_queue_envelope_migration_roundtrip(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 't09-queue-envelope.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "f180a1b2c3d4")
    engine = create_engine(database_url)
    before = {column["name"] for column in inspect(engine).get_columns("workspace_turn_steering")}
    assert "envelope_json" not in before

    command.upgrade(config, "f181b2c3d4e5")
    after_upgrade = {
        column["name"] for column in inspect(engine).get_columns("workspace_turn_steering")
    }
    assert "envelope_json" in after_upgrade

    command.downgrade(config, "f180a1b2c3d4")
    after_downgrade = {
        column["name"] for column in inspect(engine).get_columns("workspace_turn_steering")
    }
    assert "envelope_json" not in after_downgrade
