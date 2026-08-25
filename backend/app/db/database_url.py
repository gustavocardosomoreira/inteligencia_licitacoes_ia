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
