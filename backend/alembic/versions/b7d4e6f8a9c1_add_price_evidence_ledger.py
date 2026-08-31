"""add immutable price observations and revisioned assessments

Revision ID: b7d4e6f8a9c1
Revises: 7a4c9e2f1b08
Create Date: 2026-08-30

The evidence ledger is additive.  Existing candidate-level estimated values
remain available for legacy UI compatibility but are intentionally not
backfilled as Price Observations.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7d4e6f8a9c1"
down_revision: Union[str, Sequence[str], None] = "7a4c9e2f1b08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if "price_observations" not in tables:
        op.create_table(
            "price_observations",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("source_identity", sa.String(), nullable=False),
            sa.Column("source_kind", sa.String(), nullable=True),
            sa.Column("source_reference", sa.String(), nullable=True),
            sa.Column("source_url", sa.Text(), nullable=True),
            sa.Column("source_document_id", sa.String(), nullable=True),
            sa.Column("source_document_name", sa.String(), nullable=True),
            sa.Column("source_hash", sa.String(length=64), nullable=True),
            sa.Column("observation_level", sa.String(), nullable=False),
            sa.Column("item_key", sa.String(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=True),
            sa.Column("unit", sa.String(), nullable=False),
            sa.Column("unit_price", sa.Float(), nullable=True),
            sa.Column("total_price", sa.Float(), nullable=True),
            sa.Column("observed_at", sa.String(), nullable=True),
            sa.Column("price_basis", sa.String(), nullable=False),
            sa.Column("price_origin", sa.String(), nullable=False),
            sa.Column("evidence_quote", sa.Text(), nullable=False),
            sa.Column("evidence_page", sa.Integer(), nullable=True),
            sa.Column("evidence_locator", sa.String(), nullable=True),
            sa.Column("evidence_pdf_path", sa.Text(), nullable=True),
            sa.Column("verification_state", sa.String(), nullable=False),
            sa.Column("verification_reason", sa.Text(), nullable=True),
            sa.Column("discovery_referential_revision", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_price_observations_id", "price_observations", ["id"], unique=False)
        op.create_index("ix_price_observations_workspace_id", "price_observations", ["workspace_id"], unique=False)
        op.create_index("ix_price_observations_candidate_id", "price_observations", ["candidate_id"], unique=False)
        op.create_index("ix_price_observations_workspace_source", "price_observations", ["workspace_id", "source_identity"], unique=False)
        op.create_index("ix_price_observations_workspace_candidate", "price_observations", ["workspace_id", "candidate_id"], unique=False)
        op.create_index("ix_price_observations_basis", "price_observations", ["workspace_id", "price_basis"], unique=False)

    tables = _tables()
    if "normalization_proposals" not in tables:
        op.create_table(
            "normalization_proposals",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=True),
            sa.Column("input_observation_ids_json", sa.Text(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("source_unit", sa.String(), nullable=False),
            sa.Column("target_unit", sa.String(), nullable=False),
            sa.Column("formula", sa.Text(), nullable=False),
            sa.Column("assumptions", sa.Text(), nullable=False),
            sa.Column("policy_scope", sa.String(), nullable=False),
            sa.Column("before_score", sa.Float(), nullable=True),
            sa.Column("after_score", sa.Float(), nullable=True),
            sa.Column("provenance", sa.Text(), nullable=False),
            sa.Column("approval_state", sa.String(), nullable=False),
            sa.Column("approved_by", sa.String(), nullable=True),
            sa.Column("approval_rationale", sa.Text(), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("supersedes_proposal_id", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_normalization_proposals_id", "normalization_proposals", ["id"], unique=False)
        op.create_index("ix_normalization_proposals_workspace_id", "normalization_proposals", ["workspace_id"], unique=False)
        op.create_index("ix_normalization_proposals_candidate_id", "normalization_proposals", ["candidate_id"], unique=False)
        op.create_index("ix_normalization_proposals_workspace", "normalization_proposals", ["workspace_id"], unique=False)
        op.create_index("ix_normalization_proposals_candidate", "normalization_proposals", ["candidate_id"], unique=False)
        op.create_index("ix_normalization_proposals_supersedes_proposal_id", "normalization_proposals", ["supersedes_proposal_id"], unique=False)

    tables = _tables()
    if "derived_comparable_observations" not in tables:
        op.create_table(
            "derived_comparable_observations",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=True),
            sa.Column("derived_from_observation_ids_json", sa.Text(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("unit", sa.String(), nullable=False),
            sa.Column("price", sa.Float(), nullable=False),
            sa.Column("formula", sa.Text(), nullable=False),
            sa.Column("assumptions", sa.Text(), nullable=False),
            sa.Column("policy_scope", sa.String(), nullable=False),
            sa.Column("approved_by", sa.String(), nullable=False),
            sa.Column("normalization_proposal_id", sa.String(), nullable=True),
            sa.Column("source_unit", sa.String(), nullable=True),
            sa.Column("before_score", sa.Float(), nullable=True),
            sa.Column("after_score", sa.Float(), nullable=True),
            sa.Column("provenance", sa.Text(), nullable=False),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["normalization_proposal_id"], ["normalization_proposals.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_derived_comparable_observations_id", "derived_comparable_observations", ["id"], unique=False)
        op.create_index("ix_derived_observations_workspace", "derived_comparable_observations", ["workspace_id"], unique=False)
        op.create_index("ix_derived_observations_candidate", "derived_comparable_observations", ["candidate_id"], unique=False)
        op.create_index("ix_derived_comparable_observations_normalization_proposal_id", "derived_comparable_observations", ["normalization_proposal_id"], unique=False)

    tables = _tables()
    if "price_comparability_assessments" not in tables:
        op.create_table(
            "price_comparability_assessments",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("observation_id", sa.String(), nullable=True),
            sa.Column("derived_observation_id", sa.String(), nullable=True),
            sa.Column("referential_revision", sa.String(), nullable=False),
            sa.Column("score", sa.Float(), nullable=False),
            sa.Column("comparability_status", sa.String(), nullable=False),
            sa.Column("report_visibility", sa.String(), nullable=False),
            sa.Column("eligible_for_statistics", sa.Boolean(), nullable=False),
            sa.Column("evidence_satisfied", sa.Boolean(), nullable=False),
            sa.Column("unit_understood", sa.Boolean(), nullable=False),
            sa.Column("price_basis_accepted", sa.Boolean(), nullable=False),
            sa.Column("is_derived", sa.Boolean(), nullable=False),
            sa.Column("dimension_scores_json", sa.Text(), nullable=False),
            sa.Column("mismatches_json", sa.Text(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("promotion_actor", sa.String(), nullable=True),
            sa.Column("promotion_rationale", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["observation_id"], ["price_observations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["derived_observation_id"], ["derived_comparable_observations.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_price_comparability_assessments_id", "price_comparability_assessments", ["id"], unique=False)
        op.create_index("ix_price_comparability_assessments_workspace_id", "price_comparability_assessments", ["workspace_id"], unique=False)
        op.create_index("ix_price_comparability_assessments_observation_id", "price_comparability_assessments", ["observation_id"], unique=False)
        op.create_index("ix_price_comparability_assessments_derived_observation_id", "price_comparability_assessments", ["derived_observation_id"], unique=False)
        op.create_index("ix_price_assessments_observation_revision", "price_comparability_assessments", ["observation_id", "referential_revision"], unique=False)
        op.create_index("ix_price_assessments_workspace_revision", "price_comparability_assessments", ["workspace_id", "referential_revision"], unique=False)

    tables = _tables()
    if "frozen_price_observations" not in tables:
        op.create_table(
            "frozen_price_observations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("report_id", sa.String(), nullable=False),
            sa.Column("observation_id", sa.String(), nullable=True),
            sa.Column("assessment_id", sa.String(), nullable=True),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("included", sa.Boolean(), nullable=False),
            sa.Column("exclusion_reason", sa.Text(), nullable=True),
            sa.Column("observation_snapshot_json", sa.Text(), nullable=False),
            sa.Column("assessment_snapshot_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["report_id"], ["frozen_reports.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_frozen_price_observations_id", "frozen_price_observations", ["id"], unique=False)
        op.create_index("ix_frozen_price_observations_report_id", "frozen_price_observations", ["report_id"], unique=False)
        op.create_index("ix_frozen_price_observations_observation_id", "frozen_price_observations", ["observation_id"], unique=False)
        op.create_index("ix_frozen_price_observations_assessment_id", "frozen_price_observations", ["assessment_id"], unique=False)
        op.create_index("ix_frozen_price_observations_report", "frozen_price_observations", ["report_id", "position"], unique=False)

    # Candidate freezes predate price-research metadata.  Keep these columns
    # nullable so upgrading a populated database remains safe; price freezes
    # always populate them through the service.
    if "frozen_reports" in _tables():
        existing_columns = {
            column["name"] for column in sa.inspect(op.get_bind()).get_columns("frozen_reports")
        }
        additions = (
            ("objective", sa.String()),
            ("objective_threshold", sa.Float()),
            ("objective_referential_revision", sa.String()),
            ("limitation", sa.Text()),
            ("sensitivity_analysis_json", sa.Text()),
        )
        missing = [(name, column) for name, column in additions if name not in existing_columns]
        if missing:
            # SQLite needs batch mode for schema changes.  Rebuilding the
            # PostgreSQL table, however, drops its primary-key constraint and
            # breaks the already-existing entry and price-observation foreign
            # keys that depend on it.  These are additive nullable columns, so
            # native ALTER TABLE is both safe and sufficient on PostgreSQL.
            if op.get_bind().dialect.name == "sqlite":
                with op.batch_alter_table("frozen_reports", recreate="always") as batch:
                    for name, column in missing:
                        batch.add_column(sa.Column(name, column, nullable=True))
            else:
                for name, column in missing:
                    op.add_column("frozen_reports", sa.Column(name, column, nullable=True))


def _drop_indexes(table_name: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for index in sorted(inspector.get_indexes(table_name), key=lambda item: item["name"], reverse=True):
        op.drop_index(index["name"], table_name=table_name)


def downgrade() -> None:
    tables = _tables()
    if "frozen_price_observations" in tables:
        _drop_indexes("frozen_price_observations")
        op.drop_table("frozen_price_observations")
    tables = _tables()
    if "price_comparability_assessments" in tables:
        _drop_indexes("price_comparability_assessments")
        op.drop_table("price_comparability_assessments")
    tables = _tables()
    if "derived_comparable_observations" in tables:
        _drop_indexes("derived_comparable_observations")
        op.drop_table("derived_comparable_observations")
    tables = _tables()
    if "normalization_proposals" in tables:
        _drop_indexes("normalization_proposals")
        op.drop_table("normalization_proposals")
    tables = _tables()
    if "price_observations" in tables:
        _drop_indexes("price_observations")
        op.drop_table("price_observations")

    if "frozen_reports" in _tables():
        existing_columns = {
            column["name"] for column in sa.inspect(op.get_bind()).get_columns("frozen_reports")
        }
        columns_to_drop = [
            name
            for name in (
                "sensitivity_analysis_json",
                "limitation",
                "objective_referential_revision",
                "objective_threshold",
                "objective",
            )
            if name in existing_columns
        ]
        if columns_to_drop:
            if op.get_bind().dialect.name == "sqlite":
                with op.batch_alter_table("frozen_reports", recreate="always") as batch:
                    for name in columns_to_drop:
                        batch.drop_column(name)
            else:
                for name in columns_to_drop:
                    op.drop_column("frozen_reports", name)
