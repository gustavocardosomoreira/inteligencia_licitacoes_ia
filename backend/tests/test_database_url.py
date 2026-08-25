import pytest

from app.db.database_url import sqlalchemy_database_url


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
