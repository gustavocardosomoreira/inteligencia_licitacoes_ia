from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError


def test_workspace_browser_migration_converges_duplicate_canonical_identity_before_unique_index(
    tmp_path,
    monkeypatch,
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'workspace-browser-162.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "f156e1f2a4b7")

    engine = create_engine(database_url)
    identity = "00394411000109-1-000021/2026"
    ata_id = f"{identity}-000001"
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
                "VALUES ('ws-duplicate-162', 'equipamentos', '{}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO workspace_candidates "
                "(id, workspace_id, numero_controle_pncp, title, es_rank) VALUES "
                "(101, 'ws-duplicate-162', :identity, 'Entrada tardia', 7), "
                "(102, 'ws-duplicate-162', :identity, 'Entrada mais antiga', 2)"
            ),
            {"identity": identity},
        )
        connection.execute(
            text(
                "INSERT INTO candidate_discovery_occurrences "
                "(workspace_id, candidate_id, source_type, source_entity_id, query_text, "
                "source_rank, criteria_json, payload_json, discovered_at) VALUES "
                "('ws-duplicate-162', 101, 'ata', :ata_id, 'equipamentos', 1, '{}', '{}', "
                "CURRENT_TIMESTAMP)"
            ),
            {"ata_id": ata_id},
        )

    command.upgrade(config, "head")

    indexes = {
        item["name"]: item for item in inspect(engine).get_indexes("workspace_candidates")
    }
    assert indexes["uq_workspace_candidate_canonical_identity"]["unique"] == 1

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT id, es_rank, merged_into_candidate_id FROM workspace_candidates "
                "WHERE workspace_id='ws-duplicate-162' ORDER BY id"
            )
        ).mappings().all()
        occurrence = connection.execute(
            text(
                "SELECT candidate_id, source_entity_id FROM candidate_discovery_occurrences "
                "WHERE workspace_id='ws-duplicate-162'"
            )
        ).mappings().one()

    assert rows == [
        {"id": 101, "es_rank": 7, "merged_into_candidate_id": 102},
        {"id": 102, "es_rank": 2, "merged_into_candidate_id": None},
    ]
    assert occurrence == {"candidate_id": 102, "source_entity_id": ata_id}

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO workspace_candidates "
                    "(workspace_id, numero_controle_pncp, title, es_rank) "
                    "VALUES ('ws-duplicate-162', :identity, 'Novo duplicado', 8)"
                ),
                {"identity": identity},
            )

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspace_candidates "
                "(workspace_id, numero_controle_pncp, title, merged_into_candidate_id) "
                "VALUES ('ws-duplicate-162', :identity, 'Alias preservado', 102)"
            ),
            {"identity": identity},
        )
