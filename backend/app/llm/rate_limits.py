"""Lightweight rate-limit configuration helpers shared by status and router code."""

from typing import Dict


def get_rate_limit_config(model_name: str) -> Dict[str, int]:
    from app.core.config import settings

    model_lower = model_name.lower()
    for key, limits in settings.LLM_RATE_LIMITS.items():
        if key == "default":
            continue
        if key.lower() in model_lower or model_lower in key.lower():
            return limits
    return settings.LLM_RATE_LIMITS.get("default", {"RPM": 60, "RPD": 10000})
