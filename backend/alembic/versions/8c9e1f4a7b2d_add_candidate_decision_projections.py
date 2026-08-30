"""add candidate decisions, research cohorts, and frozen report samples

Revision ID: 8c9e1f4a7b2d
Revises: 6f3b2d9c4a10
Create Date: 2026-08-30

This migration is intentionally after the safe turn-activity migration from
#93.  Related #94 does not own a migration in this chain; its child
trajectory work can add a later revision without creating a fork.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8c9e1f4a7b2d"
down_revision: Union[str, Sequence[str], None] = "6f3b2d9c4a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if "candidate_decision_states" not in tables:
        op.create_table(
            "candidate_decision_states",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("quick_viability", sa.String(), nullable=False),
            sa.Column("quick_viability_reason", sa.Text(), nullable=True),
            sa.Column("quick_viability_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("semantic_triage", sa.String(), nullable=False),
            sa.Column("semantic_triage_rationale", sa.Text(), nullable=True),
            sa.Column("semantic_triage_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("semantic_triage_referential_revision", sa.String(), nullable=True),
            sa.Column("user_disposition", sa.String(), nullable=False),
            sa.Column("disposition_reason", sa.Text(), nullable=True),
            sa.Column("disposition_actor", sa.String(), nullable=True),
            sa.Column("disposition_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("disposition_referential_revision", sa.String(), nullable=True),
            sa.Column("analysis_lifecycle", sa.String(), nullable=False),
            sa.Column("analysis_lifecycle_reason", sa.Text(), nullable=True),
            sa.Column("analysis_lifecycle_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("analysis_lifecycle_referential_revision", sa.String(), nullable=True),
            sa.Column("evidence_eligibility", sa.String(), nullable=False),
            sa.Column("evidence_eligibility_reason", sa.Text(), nullable=True),
            sa.Column("evidence_eligibility_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("evidence_eligibility_referential_revision", sa.String(), nullable=True),
            sa.Column("current_referential_revision", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id", "candidate_id", name="uq_candidate_decision_state_candidate"
            ),
        )
        op.create_index("ix_candidate_decision_states_id", "candidate_decision_states", ["id"], unique=False)
        op.create_index("ix_candidate_decision_states_workspace_id", "candidate_decision_states", ["workspace_id"], unique=False)
        op.create_index("ix_candidate_decision_states_candidate_id", "candidate_decision_states", ["candidate_id"], unique=False)

    tables = _tables()
    if "candidate_decision_events" not in tables:
        op.create_table(
            "candidate_decision_events",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("dimension", sa.String(), nullable=False),
            sa.Column("previous_value", sa.String(), nullable=True),
            sa.Column("new_value", sa.String(), nullable=False),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("actor", sa.String(), nullable=True),
            sa.Column("referential_revision", sa.String(), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_candidate_decision_events_id", "candidate_decision_events", ["id"], unique=False)
        op.create_index("ix_candidate_decision_events_workspace_id", "candidate_decision_events", ["workspace_id"], unique=False)
        op.create_index("ix_candidate_decision_events_candidate_id", "candidate_decision_events", ["candidate_id"], unique=False)
        op.create_index("ix_candidate_decision_events_dimension", "candidate_decision_events", ["dimension"], unique=False)

    tables = _tables()
    if "research_cohorts" not in tables:
        op.create_table(
            "research_cohorts",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("referential_revision", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_research_cohorts_workspace_id", "research_cohorts", ["workspace_id"], unique=False)

    tables = _tables()
    if "research_cohort_members" not in tables:
        op.create_table(
            "research_cohort_members",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("cohort_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("added_by", sa.String(), nullable=True),
            sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["cohort_id"], ["research_cohorts.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "cohort_id", "candidate_id", name="uq_research_cohort_member_candidate"
            ),
        )
        op.create_index("ix_research_cohort_members_id", "research_cohort_members", ["id"], unique=False)
        op.create_index("ix_research_cohort_members_cohort_id", "research_cohort_members", ["cohort_id"], unique=False)
        op.create_index("ix_research_cohort_members_candidate_id", "research_cohort_members", ["candidate_id"], unique=False)

    tables = _tables()
    if "frozen_reports" not in tables:
        op.create_table(
            "frozen_reports",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("referential_revision", sa.String(), nullable=True),
            sa.Column("metric", sa.String(), nullable=True),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("sample_hash", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_frozen_reports_workspace_id", "frozen_reports", ["workspace_id"], unique=False)

    tables = _tables()
    if "frozen_report_entries" not in tables:
        op.create_table(
            "frozen_report_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("report_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("included", sa.Boolean(), nullable=False),
            sa.Column("exclusion_reason", sa.Text(), nullable=True),
            sa.Column("candidate_snapshot_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["report_id"], ["frozen_reports.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_frozen_report_entries_id", "frozen_report_entries", ["id"], unique=False)
        op.create_index("ix_frozen_report_entries_report_id", "frozen_report_entries", ["report_id"], unique=False)
        op.create_index("ix_frozen_report_entries_candidate_id", "frozen_report_entries", ["candidate_id"], unique=False)


def _drop_indexes(table_name: str) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {index["name"] for index in inspector.get_indexes(table_name)}
    for index_name in sorted(existing):
        if index_name.startswith(f"ix_{table_name}_"):
            op.drop_index(index_name, table_name=table_name)


def downgrade() -> None:
    tables = _tables()
    if "frozen_report_entries" in tables:
        _drop_indexes("frozen_report_entries")
        op.drop_table("frozen_report_entries")
    tables = _tables()
    if "frozen_reports" in tables:
        _drop_indexes("frozen_reports")
        op.drop_table("frozen_reports")
    tables = _tables()
    if "research_cohort_members" in tables:
        _drop_indexes("research_cohort_members")
        op.drop_table("research_cohort_members")
    tables = _tables()
    if "research_cohorts" in tables:
        _drop_indexes("research_cohorts")
        op.drop_table("research_cohorts")
    tables = _tables()
    if "candidate_decision_events" in tables:
        _drop_indexes("candidate_decision_events")
        op.drop_table("candidate_decision_events")
    tables = _tables()
    if "candidate_decision_states" in tables:
        _drop_indexes("candidate_decision_states")
        op.drop_table("candidate_decision_states")
