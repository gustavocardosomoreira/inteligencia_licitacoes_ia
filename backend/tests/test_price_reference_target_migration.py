"""Add target links without backfilling facts or rewriting frozen history."""

import json
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, Table, create_engine, inspect, select


OLD_HEAD = "f175b2c3d4e5"


def test_reference_target_migration_roundtrip_preserves_rows_and_legacy_frozen_report(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    url = f"sqlite:///{(tmp_path / 'reference-targets.db').as_posix()}"
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, OLD_HEAD)
    engine = create_engine(url)
    metadata = MetaData()
    tables = {name: Table(name, metadata, autoload_with=engine) for name in (
        "workspaces", "workspace_candidates", "price_observations", "price_comparability_assessments",
        "frozen_reports", "frozen_price_observations",
    )}
    now = datetime.now(timezone.utc)
    observation = {
        "id": "observation-old", "workspace_id": "ws-old", "candidate_id": 5347,
        "source_identity": "fonte-5347", "observation_level": "lot", "item_key": "conjunto",
        "description": "Manutenção do conjunto de dois elevadores", "unit": "mês/conjunto",
        "unit_price": 3200.0, "total_price": 96000.0, "price_basis": "homologated",
        "price_origin": "source_document", "evidence_quote": "Dois elevadores: R$3.200/mês; R$96.000/30 meses.",
        "verification_state": "verified", "created_at": now,
    }
    assessment = {
        "id": "assessment-old", "workspace_id": "ws-old", "observation_id": "observation-old",
        "referential_revision": "rev-1", "score": 95.0, "comparability_status": "direct",
        "report_visibility": "primary", "eligible_for_statistics": True, "evidence_satisfied": True,
        "unit_understood": True, "price_basis_accepted": True, "price_basis_relation": "same_basis",
        "dimension_scores_json": "{}", "mismatches_json": "[]", "rationale": "Histórico preservado.",
        "created_at": now,
    }
    stats = {
        "included_ids": ["observation-old"], "included_values": [3200.0], "median": 3200.0,
        "quantidade_amostras": 1, "population": [{"observation_id": "observation-old", "value": 3200.0}],
        "basis_breakdown": {"homologated": {"values": [3200.0], "statistics": {"median": 3200.0}}},
    }
    snapshot = json.dumps(observation, default=str, ensure_ascii=False)
    assessment_snapshot = json.dumps(assessment, default=str, ensure_ascii=False)
    statistics_snapshot = json.dumps(stats, ensure_ascii=False)
    with engine.begin() as connection:
        connection.execute(tables["workspaces"].insert(), {
            "id": "ws-old", "descricao_necessidade": "Dois elevadores", "criterios_json": "{}",
        })
        connection.execute(tables["workspace_candidates"].insert(), {
            "id": 5347, "workspace_id": "ws-old", "numero_controle_pncp": "5347",
        })
        connection.execute(tables["price_observations"].insert(), observation)
        connection.execute(tables["price_comparability_assessments"].insert(), assessment)
        connection.execute(tables["frozen_reports"].insert(), {
            "id": "report-old", "workspace_id": "ws-old", "referential_revision": "rev-1",
            "metric": "median", "sample_hash": "unchanged-legacy-hash", "created_at": now,
            "sensitivity_analysis_json": "{}", "statistics_result_json": statistics_snapshot,
        })
        connection.execute(tables["frozen_price_observations"].insert(), {
            "report_id": "report-old", "observation_id": "observation-old", "assessment_id": "assessment-old",
            "position": 0, "included": True, "observation_snapshot_json": snapshot,
            "assessment_snapshot_json": assessment_snapshot, "created_at": now,
        })
        before = {name: [dict(row) for row in connection.execute(select(table)).mappings()]
                  for name, table in tables.items()}

    command.upgrade(config, "head")
    columns = {column["name"]: column for column in inspect(engine).get_columns("price_comparability_assessments")}
    assert "reference_target_key" in columns
    assert columns["reference_target_key"]["nullable"] is True
    assert "reference_target_key" not in {column["name"] for column in inspect(engine).get_columns("price_observations")}
    assert any(index["column_names"] == ["workspace_id", "referential_revision", "reference_target_key"]
               for index in inspect(engine).get_indexes("price_comparability_assessments"))
    upgraded = Table("price_comparability_assessments", MetaData(), autoload_with=engine)
    with engine.begin() as connection:
        assert connection.execute(select(upgraded.c.reference_target_key)).scalar_one() is None
        connection.execute(upgraded.insert(), {**assessment, "id": "assessment-new", "reference_target_key": "rev-1:scope"})
        assert connection.execute(select(upgraded.c.reference_target_key).where(upgraded.c.id == "assessment-new")).scalar_one() == "rev-1:scope"

    assert inspect(engine).has_table("issued_price_reports")
    observations = Table("price_observations", MetaData(), autoload_with=engine)
    with engine.connect() as connection:
        saved = connection.execute(select(observations)).mappings().one()
        assert saved["notes"] is None
        assert saved["unit_price"] == 3200.0
        frozen = connection.execute(select(tables["frozen_reports"])).mappings().one()
        assert json.loads(frozen["statistics_result_json"]) == stats
        assert frozen["sample_hash"] == "unchanged-legacy-hash"
        entry = connection.execute(select(tables["frozen_price_observations"])).mappings().one()
        assert json.loads(entry["assessment_snapshot_json"]).get("reference_target_key") is None

    command.downgrade(config, OLD_HEAD)
    assert "reference_target_key" not in {column["name"] for column in inspect(engine).get_columns("price_comparability_assessments")}
    with engine.connect() as connection:
        for name, table in tables.items():
            after = [dict(row) for row in connection.execute(select(table)).mappings()]
            if name == "price_comparability_assessments":
                assert len(after) == 2
                after = [row for row in after if row["id"] == "assessment-old"]
            assert after == before[name]

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert list(connection.execute(select(upgraded.c.reference_target_key)).scalars()) == [None, None]
    engine.dispose()


def test_reference_target_migration_emits_additive_postgresql_sql_without_data_rewrites():
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    migration = ScriptDirectory.from_config(config).get_revision("f176c3d4e5f6").module
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
    )
    with Operations.context(context):
        migration.upgrade()
    sql = output.getvalue()
    assert "ALTER TABLE price_comparability_assessments ADD COLUMN reference_target_key VARCHAR" in sql
    assert "CREATE INDEX ix_price_assessments_workspace_revision_target" in sql
    assert not any(command in sql.upper() for command in ["UPDATE ", "DELETE ", "INSERT ", "CREATE TABLE", "DROP TABLE"])
    output.seek(0)
    output.truncate()
    with Operations.context(context):
        migration.downgrade()
    assert "ALTER TABLE price_comparability_assessments DROP COLUMN reference_target_key" in output.getvalue()
