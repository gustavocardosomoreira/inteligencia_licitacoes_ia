import importlib.util
import json
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def _migration_module():
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "f180a7b8c9d0_add_procurement_cache_state_projection.py"
    )
    spec = importlib.util.spec_from_file_location("cache_projection_migration", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_cache_projection_migration_backfills_versioned_rows_and_round_trips(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.sqlite'}")
    payload = {
        "_procurement_cache_version": 1,
        "state": "success",
        "data": [],
        "fetched_at": "2026-11-20T12:00:00+00:00",
        "attempted_at": "2026-11-20T12:00:01+00:00",
        "error": None,
    }

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE cache_contratacoes ("
                "id INTEGER PRIMARY KEY, numero_controle_pncp VARCHAR, "
                "source_type VARCHAR, dados_json VARCHAR, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO cache_contratacoes "
                "(id, numero_controle_pncp, source_type, dados_json) "
                "VALUES (1, 'ncp-1', 'procurement:v1:metadata', :payload), "
                "(2, 'ncp-2', 'procurement:v1:items', 'malformed')"
            ),
            {"payload": json.dumps(payload)},
        )
        migration = _migration_module()
        migration.op = Operations(MigrationContext.configure(connection))

        migration.upgrade()
        row = connection.execute(
            text(
                "SELECT cache_version, cache_state, cache_is_empty "
                "FROM cache_contratacoes WHERE id = 1"
            )
        ).one()
        malformed = connection.execute(
            text("SELECT cache_version FROM cache_contratacoes WHERE id = 2")
        ).scalar_one()
        assert tuple(row) == (1, "success", 1)
        assert malformed is None

        migration.downgrade()
        columns = {column["name"] for column in inspect(connection).get_columns("cache_contratacoes")}
        assert "cache_version" not in columns
        assert "cache_state" not in columns
        assert "cache_is_empty" not in columns

    engine.dispose()
