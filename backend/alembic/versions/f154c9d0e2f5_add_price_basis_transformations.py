"""replace unused normalization models with price-basis transformations

Revision ID: f154c9d0e2f5
Revises: f153b8c9d1e4
Create Date: 2026-09-19
"""

from alembic import op
import sqlalchemy as sa


revision = "f154c9d0e2f5"
down_revision = "f153b8c9d1e4"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    return {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns(table_name)
    }


def upgrade() -> None:
    # The superseded derived-observation path was never a production data
    # contract.  Remove any such interpretation rows before making the factual
    # observation reference mandatory.
    op.execute(
        sa.text(
            "DELETE FROM price_comparability_assessments "
            "WHERE observation_id IS NULL"
        )
    )

    assessment_columns = _columns("price_comparability_assessments")
    assessment_indexes = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(
            "price_comparability_assessments"
        )
    }
    if "ix_price_comparability_assessments_derived_observation_id" in assessment_indexes:
        op.drop_index(
            "ix_price_comparability_assessments_derived_observation_id",
            table_name="price_comparability_assessments",
        )
    with op.batch_alter_table(
        "price_comparability_assessments",
        recreate="always" if op.get_bind().dialect.name == "sqlite" else "auto",
    ) as batch:
        if "price_basis_relation" not in assessment_columns:
            batch.add_column(
                sa.Column(
                    "price_basis_relation",
                    sa.String(),
                    nullable=False,
                    server_default="same_basis",
                )
            )
        if "derived_observation_id" in assessment_columns:
            batch.drop_column("derived_observation_id")
        if "is_derived" in assessment_columns:
            batch.drop_column("is_derived")
        batch.alter_column(
            "observation_id",
            existing_type=sa.String(),
            nullable=False,
        )

    if "transformation_snapshot_json" not in _columns("frozen_price_observations"):
        with op.batch_alter_table(
            "frozen_price_observations",
            recreate="always" if op.get_bind().dialect.name == "sqlite" else "auto",
        ) as batch:
            batch.add_column(
                sa.Column("transformation_snapshot_json", sa.Text(), nullable=True)
            )

    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "price_basis_transformations" not in tables:
        op.create_table(
            "price_basis_transformations",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("observation_id", sa.String(), nullable=False),
            sa.Column("assessment_id", sa.String(), nullable=False),
            sa.Column("referential_revision", sa.String(), nullable=False),
            sa.Column("relation", sa.String(), nullable=False),
            sa.Column("source_basis", sa.String(), nullable=False),
            sa.Column("target_basis", sa.String(), nullable=False),
            sa.Column("source_value_field", sa.String(), nullable=False),
            sa.Column("source_value", sa.Float(), nullable=False),
            sa.Column("divisors_json", sa.Text(), nullable=False),
            sa.Column("formula", sa.Text(), nullable=False),
            sa.Column("result", sa.Float(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("evidence_json", sa.Text(), nullable=False),
            sa.Column("provenance", sa.Text(), nullable=False),
            sa.Column("statistical_admission_state", sa.String(), nullable=False),
            sa.Column("accepted_by", sa.String(), nullable=True),
            sa.Column("acceptance_rationale", sa.Text(), nullable=True),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["observation_id"], ["price_observations.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["assessment_id"],
                ["price_comparability_assessments.id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_price_basis_transformations_workspace_id",
            "price_basis_transformations",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            "ix_price_basis_transformations_candidate_id",
            "price_basis_transformations",
            ["candidate_id"],
            unique=False,
        )
        op.create_index(
            "ix_price_basis_transformations_observation_id",
            "price_basis_transformations",
            ["observation_id"],
            unique=False,
        )
        op.create_index(
            "ix_price_basis_transformations_assessment_id",
            "price_basis_transformations",
            ["assessment_id"],
            unique=False,
        )
        op.create_index(
            "ix_price_basis_transformations_observation_revision",
            "price_basis_transformations",
            ["observation_id", "referential_revision"],
            unique=False,
        )

    # The old models were intentionally unused and are superseded rather than
    # migrated.  Drop the dependent table first.
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "derived_comparable_observations" in tables:
        op.drop_table("derived_comparable_observations")
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "normalization_proposals" in tables:
        op.drop_table("normalization_proposals")


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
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
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    tables = set(sa.inspect(op.get_bind()).get_table_names())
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
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["normalization_proposal_id"],
                ["normalization_proposals.id"],
                ondelete="RESTRICT",
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    assessment_columns = _columns("price_comparability_assessments")
    with op.batch_alter_table(
        "price_comparability_assessments",
        recreate="always" if op.get_bind().dialect.name == "sqlite" else "auto",
    ) as batch:
        if "derived_observation_id" not in assessment_columns:
            batch.add_column(
                sa.Column("derived_observation_id", sa.String(), nullable=True)
            )
            batch.create_foreign_key(
                "fk_price_assessment_derived_observation",
                "derived_comparable_observations",
                ["derived_observation_id"],
                ["id"],
                ondelete="CASCADE",
            )
            batch.create_index(
                "ix_price_comparability_assessments_derived_observation_id",
                ["derived_observation_id"],
                unique=False,
            )
        if "is_derived" not in assessment_columns:
            batch.add_column(
                sa.Column(
                    "is_derived",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "price_basis_relation" in assessment_columns:
            batch.drop_column("price_basis_relation")
        batch.alter_column(
            "observation_id",
            existing_type=sa.String(),
            nullable=True,
        )

    if "transformation_snapshot_json" in _columns("frozen_price_observations"):
        with op.batch_alter_table(
            "frozen_price_observations",
            recreate="always" if op.get_bind().dialect.name == "sqlite" else "auto",
        ) as batch:
            batch.drop_column("transformation_snapshot_json")

    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "price_basis_transformations" in tables:
        op.drop_table("price_basis_transformations")
