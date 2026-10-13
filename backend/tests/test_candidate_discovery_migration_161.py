from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_candidate_discovery_migration_canonicalizes_legacy_atas_without_data_loss(
    tmp_path,
    monkeypatch,
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", None)
    database_url = f"sqlite:///{(tmp_path / 'candidate-discovery-161.db').as_posix()}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "f155d0e1f3a6")

    engine = create_engine(database_url)
    parent = "00394411000109-1-000042/2026"
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO workspaces (id, descricao_necessidade, criterios_json) "
                "VALUES ('only-ata', 'objeto', '{}'), ('duplicate', 'objeto', '{}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO workspace_candidates "
                "(id, workspace_id, numero_controle_pncp, tipo_documento, es_rank, analise_profunda_json) "
                "VALUES "
                "(1, 'only-ata', :ata, 'ata', 1, '{\"preservar\": true}'), "
                "(2, 'duplicate', :parent, 'edital', 1, NULL), "
                "(3, 'duplicate', :ata, 'ata', 2, '{\"preservar\": true}')"
            ),
            {"parent": parent, "ata": f"{parent}-000001"},
        )
        connection.execute(
            text(
                "INSERT INTO candidate_decision_events "
                "(id, workspace_id, candidate_id, dimension, new_value, occurred_at) "
                "VALUES (1, 'duplicate', 3, 'user_disposition', 'keep', CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO candidate_decision_states "
                "(id, workspace_id, candidate_id, quick_viability, quick_viability_reason, "
                "quick_viability_at, semantic_triage, semantic_triage_rationale, semantic_triage_at, "
                "semantic_triage_referential_revision, user_disposition, disposition_reason, "
                "disposition_actor, disposition_at, disposition_referential_revision, "
                "analysis_lifecycle, analysis_lifecycle_reason, analysis_lifecycle_at, "
                "analysis_lifecycle_referential_revision, evidence_eligibility, "
                "evidence_eligibility_reason, evidence_eligibility_at, "
                "evidence_eligibility_referential_revision, current_referential_revision, "
                "created_at, updated_at) VALUES "
                "(1, 'duplicate', 2, 'unknown', NULL, NULL, 'unknown', NULL, NULL, NULL, "
                "'excluded', 'decisão humana', 'user-1', '2026-01-01 10:00:00', 'rev-1', "
                "'not_started', NULL, NULL, NULL, 'unknown', NULL, NULL, NULL, 'rev-1', "
                "'2026-01-01 09:00:00', '2026-01-01 10:00:00'), "
                "(2, 'duplicate', 3, 'viable', 'metadados', '2026-01-02 09:00:00', "
                "'relevant', 'semântica', '2026-01-02 09:30:00', 'rev-2', "
                "'neutral', NULL, NULL, NULL, NULL, 'completed', 'análise pronta', "
                "'2026-01-02 10:00:00', 'rev-2', 'eligible', 'fonte válida', "
                "'2026-01-02 10:30:00', 'rev-2', 'rev-2', "
                "'2026-01-02 08:00:00', '2026-01-02 11:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO workspace_investigations "
                "(id, workspace_id, primary_capability, mission, origin, status, summary_line, "
                "created_at, updated_at) VALUES "
                "('inv-1', 'duplicate', 'pesquisa_precos', 'validar amostra', 'user_chat', "
                "'open', 'snapshot legado', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO investigation_scope_snapshots "
                "(id, investigation_id, workspace_id, sequence, population_count, reason, "
                "acquisition_json, created_at) VALUES "
                "('scope-1', 'inv-1', 'duplicate', 1, 2, 'initial', '{}', CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO investigation_scope_members "
                "(snapshot_id, candidate_id, canonical_candidate_key, ordinal) VALUES "
                "('scope-1', 2, :parent, 0), ('scope-1', 3, :ata, 1)"
            ),
            {"parent": parent, "ata": f"{parent}-000001"},
        )

    command.upgrade(config, "head")

    columns = {column["name"] for column in inspect(engine).get_columns("workspace_candidates")}
    assert "merged_into_candidate_id" in columns
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT id, numero_controle_pncp, merged_into_candidate_id, analise_profunda_json "
                "FROM workspace_candidates ORDER BY id"
            )
        ).mappings().all()
        occurrences = connection.execute(
            text(
                "SELECT workspace_id, candidate_id, source_type, source_entity_id "
                "FROM candidate_discovery_occurrences ORDER BY workspace_id"
            )
        ).mappings().all()
        decision_events = connection.execute(
            text(
                "SELECT candidate_id, dimension, new_value "
                "FROM candidate_decision_events ORDER BY id"
            )
        ).mappings().all()
        decision_state = connection.execute(
            text(
                "SELECT candidate_id, quick_viability, semantic_triage, user_disposition, "
                "disposition_reason, disposition_actor, analysis_lifecycle, evidence_eligibility "
                "FROM candidate_decision_states WHERE workspace_id='duplicate'"
            )
        ).mappings().one()
        scope = connection.execute(
            text(
                "SELECT population_count FROM investigation_scope_snapshots WHERE id='scope-1'"
            )
        ).mappings().one()
        scope_members = connection.execute(
            text(
                "SELECT candidate_id, canonical_candidate_key, ordinal "
                "FROM investigation_scope_members WHERE snapshot_id='scope-1' ORDER BY ordinal"
            )
        ).mappings().all()

    only_ata_alias = next(row for row in rows if row["id"] == 1)
    only_ata_parent = next(
        row
        for row in rows
        if row["id"] != 1 and row["numero_controle_pncp"] == parent and row["merged_into_candidate_id"] is None
        and row["id"] != 2
    )
    duplicate_parent = next(row for row in rows if row["id"] == 2)
    duplicate_alias = next(row for row in rows if row["id"] == 3)
    assert only_ata_alias["numero_controle_pncp"] == f"{parent}-000001"
    assert only_ata_alias["merged_into_candidate_id"] == only_ata_parent["id"]
    assert only_ata_parent["analise_profunda_json"] == '{"preservar": true}'
    assert duplicate_alias["numero_controle_pncp"] == f"{parent}-000001"
    assert duplicate_alias["merged_into_candidate_id"] == duplicate_parent["id"]
    assert duplicate_alias["analise_profunda_json"] == '{"preservar": true}'
    assert duplicate_parent["analise_profunda_json"] == '{"preservar": true}'
    assert [(row["candidate_id"], row["dimension"], row["new_value"]) for row in decision_events] == [
        (3, "user_disposition", "keep")
    ]
    occurrence_by_workspace = {row["workspace_id"]: row for row in occurrences}
    assert occurrence_by_workspace["duplicate"]["candidate_id"] == 2
    assert occurrence_by_workspace["only-ata"]["candidate_id"] == only_ata_parent["id"]
    assert all(row["source_type"] == "ata" for row in occurrences)
    assert all(row["source_entity_id"] == f"{parent}-000001" for row in occurrences)
    assert decision_state["candidate_id"] == 2
    assert decision_state["quick_viability"] == "viable"
    assert decision_state["semantic_triage"] == "relevant"
    assert decision_state["analysis_lifecycle"] == "completed"
    assert decision_state["evidence_eligibility"] == "eligible"
    assert decision_state["user_disposition"] == "excluded"
    assert decision_state["disposition_reason"] == "decisão humana"
    assert decision_state["disposition_actor"] == "user-1"
    assert scope["population_count"] == 2
    assert [(row["candidate_id"], row["canonical_candidate_key"], row["ordinal"]) for row in scope_members] == [
        (2, parent, 0),
        (3, f"{parent}-000001", 1),
    ]
