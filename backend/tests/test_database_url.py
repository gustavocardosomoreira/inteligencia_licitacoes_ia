import pytest

from app.db.database_url import (
    postgres_checkpoint_database_url,
    sqlalchemy_database_url,
)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "postgres://user:password@db.internal:5432/app",
            "postgresql+psycopg://user:password@db.internal:5432/app",
        ),
        (
            "postgresql://user:password@db.internal:5432/app?sslmode=require",
            "postgresql+psycopg://user:password@db.internal:5432/app?sslmode=require",
        ),
        (
            "postgresql+psycopg://user:password@db.internal:5432/app",
            "postgresql+psycopg://user:password@db.internal:5432/app",
        ),
        ("sqlite://", "sqlite://"),
    ],
)
def test_sqlalchemy_database_url_selects_psycopg3(source, expected):
    assert sqlalchemy_database_url(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("postgres://user:pass@host:5432/database", "postgresql://user:pass@host:5432/database"),
        ("postgresql://user:pass@host:5432/database", "postgresql://user:pass@host:5432/database"),
        ("sqlite://", None),
    ],
)
def test_postgres_checkpoint_database_url_accepts_both_railway_url_schemes(source, expected):
    assert postgres_checkpoint_database_url(source) == expected
