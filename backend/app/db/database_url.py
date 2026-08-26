"""Database URL adapters for consumers with different URL dialects."""


def sqlalchemy_database_url(url: str) -> str:
    """Return a SQLAlchemy URL that explicitly selects the Psycopg 3 driver.

    Railway exposes PostgreSQL URLs with a generic ``postgres://`` or
    ``postgresql://`` scheme. SQLAlchemy interprets those schemes as the
    legacy psycopg2 driver, while this application deliberately installs
    Psycopg 3. URLs for SQLite and already-qualified drivers are unchanged.
    """
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def postgres_checkpoint_database_url(url: str) -> str | None:
    """Return a libpq PostgreSQL URL for LangGraph's PostgresSaver.

    Railway may provide either the historical ``postgres://`` form or the
    canonical ``postgresql://`` form.  PostgresSaver uses libpq URLs, so it
    must receive the latter and must never fall back to an in-memory
    checkpointer in production merely because the alias was used.
    """
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        return url
    return None
