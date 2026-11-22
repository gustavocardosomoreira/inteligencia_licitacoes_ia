"""Huey queue used by Workspace collective document exports."""

from __future__ import annotations

from huey.contrib.sql_huey import SqlHuey

from app.core.config import settings


def _peewee_database_url(database_url: str | None) -> str:
    if not database_url:
        raise RuntimeError("DATABASE_URL is required for the document export queue")
    if database_url.startswith("postgresql+psycopg://"):
        return "psycopg3://" + database_url[len("postgresql+psycopg://") :]
    if database_url.startswith("postgresql://"):
        return "psycopg3://" + database_url[len("postgresql://") :]
    if database_url.startswith("postgres://"):
        return "psycopg3://" + database_url[len("postgres://") :]
    return database_url


huey = SqlHuey(
    "workspace-document-exports",
    database=_peewee_database_url(settings.DATABASE_URL),
    results=False,
    store_none=False,
    utc=True,
)


def enqueue_document_export(job_id: str):
    """Enqueue after the durable SQLAlchemy job row has committed."""
    from app.workers.document_export_tasks import run_document_export

    return run_document_export(job_id)
