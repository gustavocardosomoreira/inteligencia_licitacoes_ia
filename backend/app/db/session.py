"""
Database session module — PostgreSQL-only production engine.

Production reads DATABASE_URL from settings (Railway auto-provides this).
Tests inject their own in-memory SQLite engine via fixtures.
"""

import logging

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.db.models import Base
import app.db.workspace_models  # noqa: F401 — register models with Base
import app.db.candidate_decision_models  # noqa: F401 — register decision projections with Base
import app.db.price_evidence_models  # noqa: F401 — register auditable price evidence with Base
import app.db.workspace_document_export_models  # noqa: F401 — register asynchronous document exports with Base
import app.investigation.persistence  # noqa: F401 — register durable Investigation state with Base
from app.core.config import settings
from app.db.database_url import sqlalchemy_database_url

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

DATABASE_URL = settings.DATABASE_URL

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. "
        "Set it to a PostgreSQL connection string, e.g. "
        "postgresql://user:pass@host:5432/dbname"
    )

# Keep DATABASE_URL in Railway/Psycopg format for non-SQLAlchemy consumers
# (notably LangGraph's PostgresSaver). Only SQLAlchemy receives its explicit
# Psycopg 3 dialect URL.
SQLALCHEMY_DATABASE_URL = sqlalchemy_database_url(DATABASE_URL)

# Test seam: SQLite in-memory databases need StaticPool so every session sees
# the same connection. File-backed SQLite must keep a real connection pool;
# sharing one StaticPool connection across FastAPI worker threads is unsafe.
# Production always uses PostgreSQL with connection pooling.
# This branching is the ONLY place SQLite is referenced — no business logic
# branches on the database driver.
if SQLALCHEMY_DATABASE_URL in {"sqlite://", "sqlite:///:memory:"}:
    from sqlalchemy.pool import StaticPool
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
elif SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
else:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
    )

# ---------------------------------------------------------------------------
# Session factory
# ---------------------------------------------------------------------------

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ---------------------------------------------------------------------------
# Database initialization (called once at startup)
# ---------------------------------------------------------------------------


def inicializar_banco():
    """
    Create all tables if they do not exist and seed default LLM providers.

    Schema migrations are handled by Alembic (``alembic upgrade head``),
    which runs before this function in the startup sequence.
    Base.metadata.create_all is kept as a safety net for fresh databases
    where Alembic has not yet been initialised.
    """
    Base.metadata.create_all(bind=engine)

    _seed_default_providers()


def _seed_default_providers():
    """Insert default LLM providers if the table is empty."""
    from app.db.models import LLMProvider

    db: Session = SessionLocal()
    try:
        if db.query(LLMProvider).count() == 0:
            default_providers = [
                LLMProvider(
                    name="Xiaomi MiMo (mimo-v2.5)",
                    model="xiaomi_mimo/mimo-v2.5",
                    api_key="",
                    enabled=True,
                    priority=0,
                    timeout=30,
                    retries=1,
                ),
                LLMProvider(
                    name="xAI (Grok)",
                    model="xai/grok-4.5",
                    api_key="mock-grok-key",
                    enabled=True,
                    priority=1,
                    timeout=30,
                    retries=1,
                ),
                LLMProvider(
                    name="Google AI Studio (Gemini Flash)",
                    model="gemini/gemini-1.5-flash",
                    api_key="",
                    enabled=True,
                    priority=2,
                    timeout=30,
                    retries=1,
                ),
                LLMProvider(
                    name="OpenRouter Qwen (Free)",
                    model="openrouter/qwen/qwen-2.5-72b-instruct:free",
                    api_key="",
                    enabled=True,
                    priority=3,
                    timeout=30,
                    retries=1,
                ),
                LLMProvider(
                    name="Ollama Local (llama3)",
                    model="ollama/llama3",
                    api_base="http://localhost:11434",
                    enabled=True,
                    priority=4,
                    timeout=30,
                    retries=1,
                ),
            ]
            db.bulk_save_objects(default_providers)
            db.commit()
            logger.info("Seeded %d default LLM providers.", len(default_providers))
    except Exception as e:
        db.rollback()
        logger.error("Error seeding default providers: %s", e)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------


def get_db():
    """
    Yield a database session for each API request and close it afterwards.
    """
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()

