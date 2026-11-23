"""Lightweight FastAPI dependency for the optional AGY compatibility probe."""


def get_agy_provider_probe_service():
    from app.services.agy_provider_probe import AGYProviderProbeService

    return AGYProviderProbeService()
