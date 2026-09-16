from pathlib import Path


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
