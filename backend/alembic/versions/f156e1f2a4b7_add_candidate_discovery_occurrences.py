"""add auditable candidate discovery occurrences

Revision ID: f156e1f2a4b7
Revises: f155d0e1f3a6
Create Date: 2026-10-08
"""

from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone
import re


revision = "f156e1f2a4b7"
down_revision = "f155d0e1f3a6"
branch_labels = None
depends_on = None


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


def _reflected_table(connection, metadata, table_name):
    return sa.Table(table_name, metadata, autoload_with=connection)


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
    table = _reflected_table(connection, metadata, table_name)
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


def _decision_value_is_explicit(row, value_column, default_value):
    value = row.get(value_column)
    return value is not None and str(value).strip().lower() != default_value


def _merge_decision_states(connection, metadata, table, *, alias_id, parent_id):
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


def _merge_legacy_candidate_data(connection, *, alias_id, parent_id):
    inspector = sa.inspect(connection)
    tables = set(inspector.get_table_names())
    metadata = sa.MetaData()
    candidates = _reflected_table(connection, metadata, "workspace_candidates")
    alias = connection.execute(
        sa.select(candidates).where(candidates.c.id == alias_id)
    ).mappings().one()
    parent = connection.execute(
        sa.select(candidates).where(candidates.c.id == parent_id)
    ).mappings().one()
    candidate_updates = {
        field: alias[field]
        for field in _LEGACY_ANALYSIS_FIELDS
        if parent.get(field) is None and alias.get(field) is not None
    }
    if candidate_updates:
        connection.execute(
            sa.update(candidates)
            .where(candidates.c.id == parent_id)
            .values(**candidate_updates)
        )

    if "candidate_decision_states" in tables:
        table = _reflected_table(connection, metadata, "candidate_decision_states")
        _merge_decision_states(
            connection,
            metadata,
            table,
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

def upgrade() -> None:
    with op.batch_alter_table("workspace_candidates") as batch_op:
        batch_op.add_column(
            sa.Column("merged_into_candidate_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_workspace_candidate_merged_into",
            "workspace_candidates",
            ["merged_into_candidate_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            op.f("ix_workspace_candidates_merged_into_candidate_id"),
            ["merged_into_candidate_id"],
            unique=False,
        )
    op.create_table(
        "candidate_discovery_occurrences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("source_entity_id", sa.String(), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("source_rank", sa.Integer(), nullable=False),
        sa.Column("criteria_json", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["workspace_candidates.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "candidate_id",
            "source_type",
            "source_entity_id",
            "query_text",
            name="uq_candidate_discovery_occurrence",
        ),
    )
    op.create_index(
        op.f("ix_candidate_discovery_occurrences_id"),
        "candidate_discovery_occurrences",
        ["id"],
        unique=False,
    )

    connection = op.get_bind()
    candidate_table = sa.Table(
        "workspace_candidates",
        sa.MetaData(),
        autoload_with=connection,
    )
    rows = list(
        connection.execute(
            sa.text(
                "SELECT id, workspace_id, numero_controle_pncp, tipo_documento, es_rank "
                "FROM workspace_candidates ORDER BY id"
            )
        ).mappings()
    )
    candidates_by_identity = {
        (row["workspace_id"], row["numero_controle_pncp"]): row["id"]
        for row in rows
        if row["numero_controle_pncp"]
    }
    ata_pattern = re.compile(
        r"^(\d{14})-\d+-0*(\d+)/(\d{4})-0*(\d+)$"
    )
    now = datetime.now(timezone.utc)
    for row in rows:
        ata_identity = row["numero_controle_pncp"] or ""
        match = ata_pattern.match(ata_identity)
        if not match:
            continue
        parent_identity = (
            f"{match.group(1)}-1-{int(match.group(2)):06d}/{int(match.group(3))}"
        )
        key = (row["workspace_id"], parent_identity)
        parent_id = candidates_by_identity.get(key)
        if parent_id is None:
            alias_row = connection.execute(
                sa.select(candidate_table).where(candidate_table.c.id == row["id"])
            ).mappings().one()
            payload = {
                column.name: alias_row[column.name]
                for column in candidate_table.columns
                if column.name
                not in {
                    "id",
                    "numero_controle_pncp",
                    "tipo_documento",
                    "merged_into_candidate_id",
                }
            }
            payload.update(
                {
                    "numero_controle_pncp": parent_identity,
                    "tipo_documento": "edital",
                    "merged_into_candidate_id": None,
                }
            )
            result = connection.execute(sa.insert(candidate_table).values(**payload))
            parent_id = int(result.inserted_primary_key[0])
            candidates_by_identity[key] = parent_id
            _merge_legacy_candidate_data(
                connection,
                alias_id=row["id"],
                parent_id=parent_id,
            )
            connection.execute(
                sa.update(candidate_table)
                .where(candidate_table.c.id == row["id"])
                .values(merged_into_candidate_id=parent_id)
            )
        elif parent_id != row["id"]:
            _merge_legacy_candidate_data(
                connection,
                alias_id=row["id"],
                parent_id=parent_id,
            )
            connection.execute(
                sa.text(
                    "UPDATE workspace_candidates SET merged_into_candidate_id=:parent_id "
                    "WHERE id=:candidate_id"
                ),
                {"parent_id": parent_id, "candidate_id": row["id"]},
            )
        connection.execute(
            sa.text(
                "INSERT INTO candidate_discovery_occurrences "
                "(workspace_id, candidate_id, source_type, source_entity_id, "
                "query_text, source_rank, criteria_json, payload_json, discovered_at) "
                "VALUES (:workspace_id, :candidate_id, 'ata', :source_entity_id, "
                "'__legacy_migration__', :source_rank, '{}', '{}', :discovered_at)"
            ),
            {
                "workspace_id": row["workspace_id"],
                "candidate_id": parent_id,
                "source_entity_id": ata_identity,
                "source_rank": int(row["es_rank"] or 0),
                "discovered_at": now,
            },
        )
    op.create_index(
        op.f("ix_candidate_discovery_occurrences_workspace_id"),
        "candidate_discovery_occurrences",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_candidate_discovery_occurrences_candidate_id"),
        "candidate_discovery_occurrences",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ix_candidate_discovery_workspace_source_rank",
        "candidate_discovery_occurrences",
        ["workspace_id", "source_type", "source_rank"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_candidate_discovery_workspace_source_rank",
        table_name="candidate_discovery_occurrences",
    )
    op.drop_index(
        op.f("ix_candidate_discovery_occurrences_candidate_id"),
        table_name="candidate_discovery_occurrences",
    )
    op.drop_index(
        op.f("ix_candidate_discovery_occurrences_workspace_id"),
        table_name="candidate_discovery_occurrences",
    )
    op.drop_index(
        op.f("ix_candidate_discovery_occurrences_id"),
        table_name="candidate_discovery_occurrences",
    )
    op.drop_table("candidate_discovery_occurrences")
    with op.batch_alter_table("workspace_candidates") as batch_op:
        batch_op.drop_index(
            op.f("ix_workspace_candidates_merged_into_candidate_id")
        )
        batch_op.drop_constraint(
            "fk_workspace_candidate_merged_into",
            type_="foreignkey",
        )
        batch_op.drop_column("merged_into_candidate_id")
