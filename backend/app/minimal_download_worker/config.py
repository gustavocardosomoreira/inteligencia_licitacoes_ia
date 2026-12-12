from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from app.minimal_download_worker.runtime import ExportLimits


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    value = default if raw is None or not raw.strip() else int(raw)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


@dataclass(frozen=True, slots=True)
class DownloadWorkerConfig:
    database_url: str
    token: str
    storage_root: Path
    port: int
    limits: ExportLimits

    @classmethod
    def from_env(cls) -> "DownloadWorkerConfig":
        database_url = os.environ.get("DATABASE_URL", "").strip()
        if not database_url:
            raise RuntimeError("DATABASE_URL is required for the download worker")
        token = os.environ.get("DOWNLOAD_WORKER_TOKEN", "").strip()
        if not token:
            raise RuntimeError("DOWNLOAD_WORKER_TOKEN is required for the download worker")
        storage = os.environ.get("DOWNLOAD_EXPORT_STORAGE_DIR", "").strip()
        storage_root = Path(storage) if storage else Path("/app/storage/downloads/document-exports")
        limits = ExportLimits(
            max_document_bytes=_positive_int("DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES", 25 * 1024 * 1024),
            max_package_bytes=_positive_int("DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES", 250 * 1024 * 1024),
            artifact_ttl_seconds=_positive_int("DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS", 7 * 24 * 60 * 60),
            lease_seconds=_positive_int("DOWNLOAD_EXPORT_LEASE_SECONDS", 3 * 60),
        )
        return cls(
            database_url=database_url,
            token=token,
            storage_root=storage_root,
            port=_positive_int("PORT", 8080),
            limits=limits,
        )
