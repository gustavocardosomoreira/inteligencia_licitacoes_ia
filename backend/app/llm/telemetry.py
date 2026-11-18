"""Batch status reads so remote database latency does not multiply per provider."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func

from app.db.models import LLMCallLog
from app.llm.rate_limits import get_rate_limit_config


def _naive_utc(value):
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def load_provider_telemetry(db, models, now):
    if not models:
        return {}
    periods = {
        "today": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "week": now - timedelta(days=7),
        "month": now - timedelta(days=30),
    }
    usage_columns = []
    for since in periods.values():
        successful = and_(LLMCallLog.status == "success", LLMCallLog.timestamp >= since)
        for column in (LLMCallLog.prompt_tokens, LLMCallLog.completion_tokens,
                       LLMCallLog.estimated_cost):
            usage_columns.append(func.coalesce(func.sum(case((successful, column), else_=0)), 0))
        usage_columns.append(func.sum(case((successful, 1), else_=0)))
    usage_rows = db.query(LLMCallLog.model, *usage_columns).filter(
        LLMCallLog.model.in_(models), LLMCallLog.timestamp >= periods["month"],
    ).group_by(LLMCallLog.model).all()
    usage_by_model = {}
    for row in usage_rows:
        usage = {}
        for index, period in enumerate(periods):
            prompt, completion, cost, count = row[1 + index * 4:5 + index * 4]
            usage[period] = dict(prompt_tokens=int(prompt), completion_tokens=int(completion),
                                 total_tokens=int(prompt + completion),
                                 estimated_cost=round(float(cost), 6), call_count=int(count))
        usage_by_model[row[0]] = usage

    minute = now - timedelta(minutes=1)
    day = now - timedelta(days=1)
    counted = LLMCallLog.status.notin_(("skipped", "skipped_rate_limit"))
    rpm = and_(counted, LLMCallLog.timestamp >= minute)
    hard_limit = and_(LLMCallLog.status == "failed", LLMCallLog.error.ilike("%ratelimit%"),
                      LLMCallLog.timestamp >= minute)
    rates = db.query(
        LLMCallLog.model,
        func.max(case((hard_limit, LLMCallLog.timestamp))),
        func.sum(case((rpm, 1), else_=0)),
        func.min(case((rpm, LLMCallLog.timestamp))),
        func.sum(case((counted, 1), else_=0)),
        func.min(case((counted, LLMCallLog.timestamp))),
    ).filter(LLMCallLog.model.in_(models), LLMCallLog.timestamp >= day).group_by(LLMCallLog.model).all()
    rate_by_model = {}
    for model, hard_at, rpm_count, rpm_at, rpd_count, rpd_at in rates:
        limits = get_rate_limit_config(model)
        candidates = [
            (hard_at is not None, hard_at, 60, "HTTP 429 Rate Limit recebido do provedor"),
            (rpm_count >= limits.get("RPM", 60), rpm_at, 60,
             f"Limite de RPM atingido ({limits.get('RPM', 60)} req/min)"),
            (rpd_count >= limits.get("RPD", 10000), rpd_at, 86400,
             f"Limite de RPD atingido ({limits.get('RPD', 10000)} req/dia)"),
        ]
        rate_by_model[model] = (False, None, None)
        for applies, timestamp, window, reason in candidates:
            if applies and timestamp is not None:
                remaining = max(0.0, window - (now - _naive_utc(timestamp)).total_seconds())
                if remaining > 0:
                    rate_by_model[model] = (True, reason, remaining)
                    break

    ranked = db.query(
        LLMCallLog.model, LLMCallLog.status, LLMCallLog.latency,
        LLMCallLog.timestamp, LLMCallLog.error,
        func.row_number().over(partition_by=LLMCallLog.model,
            order_by=(LLMCallLog.timestamp.desc(), LLMCallLog.id.desc())).label("rank"),
    ).filter(LLMCallLog.model.in_(models)).subquery()
    last_by_model = {row.model: dict(status=row.status,
        latency=round(row.latency, 2) if row.latency is not None else None,
        timestamp=row.timestamp.isoformat(), error=row.error)
        for row in db.query(ranked).filter(ranked.c.rank == 1).all()}
    return {model: {
        "usage": usage_by_model.get(model, {period: dict(prompt_tokens=0,
            completion_tokens=0, total_tokens=0, estimated_cost=0.0, call_count=0)
            for period in periods}),
        "rate": rate_by_model.get(model, (False, None, None)),
        "last_call": last_by_model.get(model),
    } for model in models}
