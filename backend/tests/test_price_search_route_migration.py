from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


OLD_HEAD = "f178e5f6a7b8"


def test_price_search_route_migration_preserves_executed_route_facts(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    url = f"sqlite:///{(tmp_path / 'price-search-routes.db').as_posix()}"
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, OLD_HEAD)

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
                "VALUES ('ws-routes', 'Objeto', '{}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO price_search_receipts "
                "(id, workspace_id, referential_revision, reference_target_key, "
                "query_text, result_status, homologated_search_exhausted, recorded_by, created_at) "
                "VALUES "
                "('hom-only', 'ws-routes', 'rev-1', 'rev-1:scope', 'objeto', "
                "'homologated_search', FALSE, 'test', CURRENT_TIMESTAMP), "
                "('legacy-mixed', 'ws-routes', 'rev-1', 'rev-1:scope', 'objeto amplo', "
                "'estimated_fallback', TRUE, 'test', CURRENT_TIMESTAMP)"
            )
        )

    command.upgrade(config, "head")
    columns = {column["name"] for column in inspect(engine).get_columns("price_search_receipts")}
    assert "homologated_search_exhausted" not in columns
    assert "homologated_search_performed" in columns
    assert "estimated_search_performed" in columns
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT id, homologated_search_performed, estimated_search_performed "
                "FROM price_search_receipts ORDER BY id"
            )
        ).mappings().all()
    assert rows == [
        {
            "id": "hom-only",
            "homologated_search_performed": 1,
            "estimated_search_performed": 0,
        },
        {
            "id": "legacy-mixed",
            "homologated_search_performed": 1,
            "estimated_search_performed": 1,
        },
    ]

    command.downgrade(config, OLD_HEAD)
    columns = {column["name"] for column in inspect(engine).get_columns("price_search_receipts")}
    assert "homologated_search_exhausted" in columns
    assert "homologated_search_performed" not in columns
    assert "estimated_search_performed" not in columns
    with engine.connect() as connection:
        legacy = connection.execute(
            text(
                "SELECT id, homologated_search_exhausted "
                "FROM price_search_receipts ORDER BY id"
            )
        ).mappings().all()
    assert legacy == [
        {"id": "hom-only", "homologated_search_exhausted": 0},
        {"id": "legacy-mixed", "homologated_search_exhausted": 1},
    ]
    engine.dispose()
