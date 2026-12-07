"""Add lightweight Procurement cache state projection.

Revision ID: f180a7b8c9d0
Revises: f179f6a7b8c9
"""

import json
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "f180a7b8c9d0"
down_revision = "f179f6a7b8c9"
branch_labels = None
depends_on = None


_CACHE_MARKER = "_procurement_cache_version"
_CACHE_VERSION = 1
_VALID_STATES = {"success", "stale", "failed"}
_BACKFILL_BATCH = 500


def _parse_dt(value):
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _backfill_projection():
    connection = op.get_bind()
    last_id = 0
    select_rows = sa.text(
        "SELECT id, dados_json FROM cache_contratacoes "
        "WHERE id > :last_id AND source_type LIKE 'procurement:v1:%' "
        "AND cache_version IS NULL ORDER BY id LIMIT :batch_size"
    )
    update_row = sa.text(
        "UPDATE cache_contratacoes SET "
        "cache_version = :cache_version, cache_state = :cache_state, "
        "cache_fetched_at = :cache_fetched_at, "
        "cache_attempted_at = :cache_attempted_at, "
        "cache_is_empty = :cache_is_empty WHERE id = :id"
    )

    while True:
        rows = connection.execute(
            select_rows,
            {"last_id": last_id, "batch_size": _BACKFILL_BATCH},
        ).mappings().all()
        if not rows:
            return
        updates = []
        for row in rows:
            last_id = max(last_id, int(row["id"]))
            try:
                payload = json.loads(row["dados_json"])
            except (TypeError, ValueError):
                continue
            if (
                not isinstance(payload, dict)
                or payload.get(_CACHE_MARKER) != _CACHE_VERSION
                or payload.get("state") not in _VALID_STATES
            ):
                continue
            data = payload.get("data")
            updates.append(
                {
                    "id": row["id"],
                    "cache_version": _CACHE_VERSION,
                    "cache_state": payload["state"],
                    "cache_fetched_at": _parse_dt(payload.get("fetched_at")),
                    "cache_attempted_at": _parse_dt(payload.get("attempted_at")),
                    "cache_is_empty": data is None or data == [] or data == {},
                }
            )
        if updates:
            connection.execute(update_row, updates)


def upgrade():
    op.add_column("cache_contratacoes", sa.Column("cache_version", sa.Integer(), nullable=True))
    op.add_column("cache_contratacoes", sa.Column("cache_state", sa.String(), nullable=True))
    op.add_column("cache_contratacoes", sa.Column("cache_fetched_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cache_contratacoes", sa.Column("cache_attempted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cache_contratacoes", sa.Column("cache_is_empty", sa.Boolean(), nullable=True))
    _backfill_projection()


def downgrade():
    op.drop_column("cache_contratacoes", "cache_is_empty")
    op.drop_column("cache_contratacoes", "cache_attempted_at")
    op.drop_column("cache_contratacoes", "cache_fetched_at")
    op.drop_column("cache_contratacoes", "cache_state")
    op.drop_column("cache_contratacoes", "cache_version")
