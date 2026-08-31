"""persist safe parent/child trajectory envelopes for AGY turns

Revision ID: 7a4c9e2f1b08
Revises: 8c9e1f4a7b2d
Create Date: 2026-08-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7a4c9e2f1b08"
down_revision: Union[str, Sequence[str], None] = "8c9e1f4a7b2d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("workspace_turns")}

    additions = (
        ("parent_turn_id", sa.String(), True),
        ("trajectory_id", sa.String(), True),
        ("trajectory_kind", sa.String(), True),
        ("sdk_trajectory_id", sa.String(), True),
        ("trajectory_label", sa.String(), True),
    )
    foreign_keys = {
        (fk["constrained_columns"][0], fk["referred_table"], fk["referred_columns"][0])
        for fk in inspector.get_foreign_keys("workspace_turns")
        if fk.get("constrained_columns") and fk.get("referred_columns")
    }
    needs_fk = ("parent_turn_id", "workspace_turns", "id") not in foreign_keys
    missing_columns = [
        (name, column_type, nullable)
        for name, column_type, nullable in additions
        if name not in columns
    ]
    if missing_columns or needs_fk:
        if bind.dialect.name == "sqlite":
            # SQLite cannot ALTER TABLE to add a foreign key. Batch mode
            # performs the necessary copy-and-move only on that dialect.
            with op.batch_alter_table("workspace_turns", recreate="always") as batch:
                for name, column_type, nullable in missing_columns:
                    batch.add_column(sa.Column(name, column_type, nullable=nullable))
                if needs_fk:
                    batch.create_foreign_key(
                        "fk_workspace_turns_parent_turn",
                        "workspace_turns",
                        ["parent_turn_id"],
                        ["id"],
                    )
        else:
            for name, column_type, nullable in missing_columns:
                op.add_column("workspace_turns", sa.Column(name, column_type, nullable=nullable))
            if needs_fk:
                op.create_foreign_key(
                    "fk_workspace_turns_parent_turn",
                    "workspace_turns",
                    "workspace_turns",
                    ["parent_turn_id"],
                    ["id"],
                )

    indexes = {index["name"] for index in inspector.get_indexes("workspace_turns")}
    for name, fields in (
        ("ix_workspace_turns_parent_turn", ["parent_turn_id"]),
        ("ix_workspace_turns_trajectory", ["trajectory_id"]),
        ("ix_workspace_turns_sdk_trajectory", ["parent_turn_id", "sdk_trajectory_id"]),
    ):
        if name not in indexes:
            op.create_index(name, "workspace_turns", fields, unique=False)
    if "uq_workspace_turns_parent_sdk_trajectory" not in indexes:
        op.create_index(
            "uq_workspace_turns_parent_sdk_trajectory",
            "workspace_turns",
            ["parent_turn_id", "sdk_trajectory_id"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workspace_turns" not in inspector.get_table_names():
        return

    indexes = {index["name"] for index in inspector.get_indexes("workspace_turns")}
    for name in (
        "ix_workspace_turns_sdk_trajectory",
        "ix_workspace_turns_trajectory",
        "ix_workspace_turns_parent_turn",
        "uq_workspace_turns_parent_sdk_trajectory",
    ):
        if name in indexes:
            op.drop_index(name, table_name="workspace_turns")

    foreign_keys = {
        fk.get("name") for fk in inspector.get_foreign_keys("workspace_turns")
    }

    columns = {column["name"] for column in inspector.get_columns("workspace_turns")}
    columns_to_drop = [
        name
        for name in (
            "trajectory_label",
            "sdk_trajectory_id",
            "trajectory_kind",
            "trajectory_id",
            "parent_turn_id",
        )
        if name in columns
    ]
    if columns_to_drop or "fk_workspace_turns_parent_turn" in foreign_keys:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("workspace_turns", recreate="always") as batch:
                if "fk_workspace_turns_parent_turn" in foreign_keys:
                    batch.drop_constraint("fk_workspace_turns_parent_turn", type_="foreignkey")
                for name in columns_to_drop:
                    batch.drop_column(name)
        else:
            if "fk_workspace_turns_parent_turn" in foreign_keys:
                op.drop_constraint(
                    "fk_workspace_turns_parent_turn",
                    "workspace_turns",
                    type_="foreignkey",
                )
            for name in columns_to_drop:
                op.drop_column("workspace_turns", name)
