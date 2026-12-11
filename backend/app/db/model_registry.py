"""Explicit SQLAlchemy model registration for schema tooling/bootstrap.

Normal PostgreSQL runtime imports do not need every ORM model resident. Alembic
and SQLite/local bootstrap call register_all_models explicitly.
"""


def register_all_models() -> None:
    import app.db.models  # noqa: F401
    import app.db.workspace_models  # noqa: F401
    import app.db.candidate_decision_models  # noqa: F401
    import app.db.price_evidence_models  # noqa: F401
    import app.db.workspace_document_export_models  # noqa: F401
    import app.db.issued_report_models  # noqa: F401
    import app.investigation.persistence  # noqa: F401
    import app.investigation.progress_persistence  # noqa: F401
