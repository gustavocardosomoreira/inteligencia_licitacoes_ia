from datetime import datetime, timedelta

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db.models import Base, LLMCallLog
from app.llm.telemetry import load_provider_telemetry


def test_telemetry_batches_models_preserving_usage_limits_and_latest_call(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 10, 17, 12)
    monkeypatch.setattr("app.llm.telemetry.get_rate_limit_config",
                        lambda model: {"RPM": 2, "RPD": 10})
    with Session(engine) as db:
        for model in ("a", "b", "c", "d"):
            db.add_all([
                LLMCallLog(model=model, attempt=1, status="success",
                    timestamp=now - timedelta(seconds=20), prompt_tokens=10,
                    completion_tokens=5, estimated_cost=0.01),
                LLMCallLog(model=model, attempt=1, status="success",
                    timestamp=now - timedelta(days=2), prompt_tokens=20,
                    completion_tokens=10, estimated_cost=0.02),
                LLMCallLog(model=model, attempt=1, status="skipped_rate_limit",
                    timestamp=now - timedelta(seconds=10)),
            ])
        db.add(LLMCallLog(model="b", attempt=1, status="failed",
            timestamp=now - timedelta(seconds=5), error="RateLimitError"))
        db.add(LLMCallLog(model="c", attempt=1, status="pending",
            timestamp=now - timedelta(seconds=5)))
        db.commit()
        queries = []
        event.listen(engine, "before_cursor_execute", lambda *args: queries.append(args[2]))
        result = load_provider_telemetry(db, {"a", "b", "c", "d", "empty"}, now)
        assert len(queries) == 3
        assert result["a"]["usage"]["today"]["total_tokens"] == 15
        assert result["a"]["usage"]["week"]["total_tokens"] == 45
        assert result["a"]["usage"]["month"]["estimated_cost"] == 0.03
        assert result["a"]["rate"] == (False, None, None)
        assert result["b"]["rate"] == (True, "HTTP 429 Rate Limit recebido do provedor", 55)
        assert result["c"]["rate"] == (True, "Limite de RPM atingido (2 req/min)", 40)
        assert result["c"]["last_call"]["status"] == "pending"
        assert result["empty"]["last_call"] is None
        assert result["empty"]["usage"]["today"]["total_tokens"] == 0
    engine.dispose()
