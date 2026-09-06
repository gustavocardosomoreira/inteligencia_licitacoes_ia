"""
Unit tests for check_model_rate_limit and get_rate_limit_config in app.llm.router.
Uses an in-memory SQLite database to avoid needing a real DB or environment.
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# Helpers to build a lightweight in-memory SQLite environment
# ---------------------------------------------------------------------------
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture(scope="function")
def in_memory_db():
    """Creates an isolated in-memory SQLite database per test."""
    from app.db.models import Base, LLMCallLog
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    yield db, LLMCallLog
    db.close()


def insert_log(db, LLMCallLog, model, status, timestamp, error=None):
    """Helper to insert a log entry with a given timestamp."""
    entry = LLMCallLog(
        thread_id="test-thread",
        model=model,
        attempt=1,
        status=status,
        error=error,
        timestamp=timestamp,
    )
    db.add(entry)
    db.commit()
    return entry


def patch_session(db):
    """
    Patches the SessionLocal imported *inside* check_model_rate_limit.
    Since the function does `from app.db.session import SessionLocal`, we patch
    the source at `app.db.session.SessionLocal`.
    """
    return patch("app.db.session.SessionLocal", return_value=db)


# ---------------------------------------------------------------------------
# Tests for get_rate_limit_config
# ---------------------------------------------------------------------------

class TestGetRateLimitConfig:
    def test_exact_match_openrouter(self):
        from app.llm.router import get_rate_limit_config
        limits = get_rate_limit_config("openrouter/qwen/qwen-2.5-72b-instruct:free")
        assert limits["RPM"] == 20
        assert limits["RPD"] == 50

    def test_exact_match_gemini_flash(self):
        from app.llm.router import get_rate_limit_config
        limits = get_rate_limit_config("gemini/gemini-1.5-flash")
        assert limits["RPM"] == 15

    def test_unknown_model_returns_default(self):
        from app.llm.router import get_rate_limit_config
        limits = get_rate_limit_config("some/unknown-model-xyz")
        assert limits["RPM"] == 60
        assert limits["RPD"] == 10000

    def test_case_insensitive_match(self):
        from app.llm.router import get_rate_limit_config
        # Upper-cased variant should still find the gemini flash config
        limits = get_rate_limit_config("GEMINI/GEMINI-1.5-FLASH")
        assert limits["RPM"] == 15


# ---------------------------------------------------------------------------
# Tests for check_model_rate_limit
# ---------------------------------------------------------------------------

class TestCheckModelRateLimit:

    def test_no_logs_not_limited(self, in_memory_db):
        db, LLMCallLog = in_memory_db
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is False
        assert reason is None
        assert remaining is None

    def test_hard_429_within_60s_triggers_cooldown(self, in_memory_db):
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "failed",
                   now - timedelta(seconds=30), error="RateLimitError: 429")
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is True
        assert reason is not None
        assert 0 < remaining <= 60

    def test_hard_429_with_timezone_aware_timestamp_triggers_cooldown(self):
        """Postgres returns timezone-aware timestamps; cooldown arithmetic must accept them."""
        from app.llm.router import check_model_rate_limit

        hard_rate_limit = MagicMock()
        hard_rate_limit.timestamp = datetime.now(timezone.utc) - timedelta(seconds=30)

        query = MagicMock()
        query.filter.return_value = query
        query.order_by.return_value = query
        query.first.return_value = hard_rate_limit

        db = MagicMock()
        db.query.return_value = query

        with patch("app.db.session.SessionLocal", return_value=db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")

        assert is_limited is True
        assert reason is not None
        assert 0 < remaining <= 60

    def test_hard_429_older_than_60s_no_cooldown(self, in_memory_db):
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "failed",
                   now - timedelta(seconds=90), error="RateLimitError: 429")
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is False

    def test_rpm_limit_reached_triggers_cooldown(self, in_memory_db):
        """Insert RPM-limit (15) successful requests within the last 60 seconds."""
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        rpm_limit = 15  # configured limit for gemini-1.5-flash
        for i in range(rpm_limit):
            insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "success",
                       now - timedelta(seconds=50 - i))
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is True
        assert "RPM" in reason
        assert remaining > 0

    def test_rpm_limit_not_reached_no_cooldown(self, in_memory_db):
        """Insert fewer than RPM-limit requests — should not trigger cooldown."""
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        for i in range(5):
            insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "success",
                       now - timedelta(seconds=50 - i))
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is False

    def test_skipped_statuses_not_counted_toward_rpm(self, in_memory_db):
        """Skipped and skipped_rate_limit entries should not count toward RPM."""
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        # Insert a mix of skipped entries (should NOT count) and success entries below threshold
        for i in range(20):
            insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "skipped_rate_limit",
                       now - timedelta(seconds=i))
        for i in range(5):
            insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "success",
                       now - timedelta(seconds=50 - i))
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is False

    def test_different_model_not_affected_by_other_models_logs(self, in_memory_db):
        """Rate limits for model A should not affect model B."""
        db, LLMCallLog = in_memory_db
        now = datetime.utcnow()
        # Flood model A
        for i in range(20):
            insert_log(db, LLMCallLog, "gemini/gemini-1.5-flash", "success",
                       now - timedelta(seconds=i))
        from app.llm.router import check_model_rate_limit
        with patch_session(db):
            is_limited, reason, remaining = check_model_rate_limit("ollama/llama3")
        assert is_limited is False

    def test_db_error_returns_not_limited(self):
        """If the DB is unavailable, fail-open (not limited) to avoid blocking all traffic."""
        from app.llm.router import check_model_rate_limit
        with patch("app.db.session.SessionLocal", side_effect=Exception("DB connection error")):
            is_limited, reason, remaining = check_model_rate_limit("gemini/gemini-1.5-flash")
        assert is_limited is False
        assert reason is None
