"""protect canonical workspace candidate identity

Revision ID: f157f2a3b5c8
Revises: f156e1f2a4b7
Create Date: 2026-10-10
"""

from collections import defaultdict
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "f157f2a3b5c8"
down_revision = "f156e1f2a4b7"
branch_labels = None
depends_on = None


_INDEX_NAME = "uq_workspace_candidate_canonical_identity"
_LEGACY_ANALYSIS_FIELDS = (
    "potencial_aprofundamento",
    "analise_profunda_json",
    "analise_profunda_status",
    "analise_profunda_updated_at",
    "raciocinio_comparacao",
    "duvidas_pendentes",
)
_DECISION_DIMENSIONS = (
    (
        "quick_viability",
        "unknown",
        "quick_viability_at",
        ("quick_viability_reason", "quick_viability_at"),
    ),
    (
        "semantic_triage",
        "unknown",
        "semantic_triage_at",
        (
            "semantic_triage_rationale",
            "semantic_triage_at",
            "semantic_triage_referential_revision",
        ),
    ),
    (
        "user_disposition",
        "neutral",
        "disposition_at",
        (
            "disposition_reason",
            "disposition_actor",
            "disposition_at",
            "disposition_referential_revision",
        ),
    ),
    (
        "analysis_lifecycle",
        "not_started",
        "analysis_lifecycle_at",
        (
            "analysis_lifecycle_reason",
            "analysis_lifecycle_at",
            "analysis_lifecycle_referential_revision",
        ),
    ),
    (
        "evidence_eligibility",
        "unknown",
        "evidence_eligibility_at",
        (
            "evidence_eligibility_reason",
            "evidence_eligibility_at",
            "evidence_eligibility_referential_revision",
        ),
    ),
)


def _table(connection, metadata, table_name):
    return sa.Table(table_name, metadata, autoload_with=connection)


def _decision_value_is_explicit(row, value_column, default_value):
    value = row.get(value_column)
    return value is not None and str(value).strip().lower() != default_value


def _merge_decision_states(connection, table, *, alias_id, parent_id):
    alias_state = connection.execute(
        sa.select(table).where(table.c.candidate_id == alias_id)
    ).mappings().first()
    parent_state = connection.execute(
        sa.select(table).where(table.c.candidate_id == parent_id)
    ).mappings().first()
    if alias_state is None:
        return
    if parent_state is None:
        connection.execute(
            sa.update(table)
            .where(table.c.id == alias_state["id"])
            .values(candidate_id=parent_id)
        )
        return

    updates = {}
    for value_column, default_value, timestamp_column, related_columns in _DECISION_DIMENSIONS:
        alias_explicit = _decision_value_is_explicit(
            alias_state, value_column, default_value
        )
        parent_explicit = _decision_value_is_explicit(
            parent_state, value_column, default_value
        )
        choose_alias = alias_explicit and not parent_explicit
        if alias_explicit and parent_explicit:
            alias_at = alias_state.get(timestamp_column)
            parent_at = parent_state.get(timestamp_column)
            choose_alias = alias_at is not None and (
                parent_at is None or alias_at > parent_at
            )
        if choose_alias:
            updates[value_column] = alias_state.get(value_column)
            for column_name in related_columns:
                updates[column_name] = alias_state.get(column_name)

    if (
        parent_state.get("current_referential_revision") is None
        and alias_state.get("current_referential_revision") is not None
    ):
        updates["current_referential_revision"] = alias_state.get(
            "current_referential_revision"
        )
    if updates:
        updates["updated_at"] = datetime.now(timezone.utc)
        connection.execute(
            sa.update(table)
            .where(table.c.id == parent_state["id"])
            .values(**updates)
        )
    connection.execute(sa.delete(table).where(table.c.id == alias_state["id"]))


def _merge_unique_memberships(
    connection,
    metadata,
    tables,
    *,
    table_name,
    alias_id,
    parent_id,
    group_column,
):
    if table_name not in tables:
        return
    table = _table(connection, metadata, table_name)
    group = table.c[group_column]
    alias_rows = connection.execute(
        sa.select(table).where(table.c.candidate_id == alias_id)
    ).mappings().all()
    for row in alias_rows:
        existing = connection.execute(
            sa.select(table).where(
                group == row[group_column],
                table.c.candidate_id == parent_id,
            )
        ).mappings().first()
        selector = sa.and_(
            group == row[group_column],
            table.c.candidate_id == alias_id,
        )
        if existing:
            connection.execute(sa.delete(table).where(selector))
        else:
            connection.execute(
                sa.update(table).where(selector).values(candidate_id=parent_id)
            )


def _move_discovery_occurrences(connection, table, *, alias_id, parent_id):
    alias_rows = connection.execute(
        sa.select(table).where(table.c.candidate_id == alias_id)
    ).mappings().all()
    for row in alias_rows:
        existing = connection.execute(
            sa.select(table.c.id).where(
                table.c.workspace_id == row["workspace_id"],
                table.c.candidate_id == parent_id,
                table.c.source_type == row["source_type"],
                table.c.source_entity_id == row["source_entity_id"],
                table.c.query_text == row["query_text"],
            )
        ).first()
        if existing:
            connection.execute(sa.delete(table).where(table.c.id == row["id"]))
        else:
            connection.execute(
                sa.update(table)
                .where(table.c.id == row["id"])
                .values(candidate_id=parent_id)
            )


def _merge_duplicate(connection, metadata, tables, candidates, *, alias_id, parent_id):
    alias = connection.execute(
        sa.select(candidates).where(candidates.c.id == alias_id)
    ).mappings().one()
    parent = connection.execute(
        sa.select(candidates).where(candidates.c.id == parent_id)
    ).mappings().one()
    updates = {
        field: alias[field]
        for field in _LEGACY_ANALYSIS_FIELDS
        if parent.get(field) is None and alias.get(field) is not None
    }
    if updates:
        connection.execute(
            sa.update(candidates)
            .where(candidates.c.id == parent_id)
            .values(**updates)
        )

    if "candidate_discovery_occurrences" in tables:
        occurrences = _table(
            connection, metadata, "candidate_discovery_occurrences"
        )
        _move_discovery_occurrences(
            connection,
            occurrences,
            alias_id=alias_id,
            parent_id=parent_id,
        )
    if "workspace_chats" in tables:
        chats = _table(connection, metadata, "workspace_chats")
        connection.execute(
            sa.update(chats)
            .where(chats.c.candidate_id == alias_id)
            .values(candidate_id=parent_id)
        )
    if "candidate_decision_states" in tables:
        decision_states = _table(connection, metadata, "candidate_decision_states")
        _merge_decision_states(
            connection,
            decision_states,
            alias_id=alias_id,
            parent_id=parent_id,
        )
    _merge_unique_memberships(
        connection,
        metadata,
        tables,
        table_name="research_cohort_members",
        alias_id=alias_id,
        parent_id=parent_id,
        group_column="cohort_id",
    )
    _merge_unique_memberships(
        connection,
        metadata,
        tables,
        table_name="investigation_candidate_links",
        alias_id=alias_id,
        parent_id=parent_id,
        group_column="investigation_id",
    )
    connection.execute(
        sa.update(candidates)
        .where(candidates.c.id == alias_id)
        .values(merged_into_candidate_id=parent_id)
    )


def _entry_order(row):
    rank = row["es_rank"]
    return (rank is None, int(rank or 0), int(row["id"]))


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    tables = set(inspector.get_table_names())
    metadata = sa.MetaData()
    candidates = _table(connection, metadata, "workspace_candidates")

    canonical_rows = connection.execute(
        sa.select(candidates).where(candidates.c.merged_into_candidate_id.is_(None))
    ).mappings().all()
    grouped = defaultdict(list)
    for row in canonical_rows:
        identity = row["numero_controle_pncp"]
        if identity:
            grouped[(row["workspace_id"], identity)].append(row)

    for rows in grouped.values():
        if len(rows) < 2:
            continue
        ordered = sorted(rows, key=_entry_order)
        parent_id = int(ordered[0]["id"])
        for alias in ordered[1:]:
            _merge_duplicate(
                connection,
                metadata,
                tables,
                candidates,
                alias_id=int(alias["id"]),
                parent_id=parent_id,
            )

    op.create_index(
        _INDEX_NAME,
        "workspace_candidates",
        ["workspace_id", "numero_controle_pncp"],
        unique=True,
        sqlite_where=sa.text("merged_into_candidate_id IS NULL"),
        postgresql_where=sa.text("merged_into_candidate_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(_INDEX_NAME, table_name="workspace_candidates")
