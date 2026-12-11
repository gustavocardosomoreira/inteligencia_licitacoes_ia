"""Allow incomplete source facts and revisioned qualitative assessments."""

from alembic import op
import sqlalchemy as sa

revision = "f185d0e1f2a5"
down_revision = "f184d0e1f2a4"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("price_observations") as batch:
        batch.alter_column("unit", existing_type=sa.String(), nullable=True)
        batch.alter_column("candidate_id", existing_type=sa.Integer(), nullable=True)
    with op.batch_alter_table("price_comparability_assessments") as batch:
        batch.alter_column("score", existing_type=sa.Float(), nullable=True)
        batch.add_column(sa.Column("qualitative_json", sa.Text(), nullable=True))
    with op.batch_alter_table("price_basis_transformations") as batch:
        batch.alter_column("candidate_id", existing_type=sa.Integer(), nullable=True)


def downgrade():
    # A downgrade must not silently discard qualitative facts or invent scores.
    with op.batch_alter_table("price_basis_transformations") as batch:
        batch.alter_column("candidate_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("price_comparability_assessments") as batch:
        batch.alter_column("score", existing_type=sa.Float(), nullable=False)
        batch.drop_column("qualitative_json")
    with op.batch_alter_table("price_observations") as batch:
        batch.alter_column("unit", existing_type=sa.String(), nullable=False)
        batch.alter_column("candidate_id", existing_type=sa.Integer(), nullable=False)
