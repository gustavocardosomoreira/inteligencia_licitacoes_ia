"""Lightweight AGY persistent-storage configuration helpers.

This module is intentionally independent from the AGY/LLM runtime so startup
and health probes do not import the full agent stack.
"""

import os
import tempfile
from pathlib import Path

from app.core.config import settings


class AgentStorageConfigurationError(ValueError):
    """Production cannot safely resume AGY without shared persistent storage."""


def _configured_sdk_storage_root() -> Path:
    configured_root = settings.AGY_STORAGE_DIR
    if configured_root:
        root = Path(configured_root).expanduser()
        if not root.is_absolute():
            raise AgentStorageConfigurationError(
                "AGY_STORAGE_DIR deve ser um caminho absoluto para garantir a retomada durável."
            )
        return root.resolve()

    database_url = (settings.DATABASE_URL or "").lower()
    if database_url.startswith(("postgresql://", "postgres://", "postgresql+")):
        raise AgentStorageConfigurationError(
            "AGY_STORAGE_DIR deve apontar para um volume persistente compartilhado em produção."
        )
    return (Path(__file__).resolve().parents[2] / "storage" / "agy").resolve()


def default_sdk_storage_path(workspace_id: str) -> str:
    """Return the stable AGY trajectory directory for one workspace."""
    return str((_configured_sdk_storage_root() / workspace_id).resolve())


def default_issued_report_storage_dir(workspace_id: str) -> str:
    """Return the stable directory for emitted report bytes in one workspace."""
    return str((Path(default_sdk_storage_path(workspace_id)) / "_issued_reports").resolve())


def default_agy_app_data_dir() -> str:
    """Return a writable persistent home for the AGY local harness."""
    return str((_configured_sdk_storage_root() / "_app_data").resolve())


def validate_agy_storage_configuration() -> str:
    """Validate and provision the AGY root before accepting traffic."""
    root = _configured_sdk_storage_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise NotADirectoryError(str(root))
        with tempfile.NamedTemporaryFile(
            prefix=".agy-storage-check-", dir=root, delete=True
        ):
            pass
    except (OSError, ValueError) as exc:
        raise AgentStorageConfigurationError(
            "O armazenamento AGY não está disponível para gravação; "
            "configure um volume persistente e gravável em AGY_STORAGE_DIR."
        ) from exc
    return str(root)


def check_agy_storage_readiness() -> str:
    """Check AGY storage without mutating it, for recurring health probes."""
    root = _configured_sdk_storage_root()
    try:
        if not root.is_dir() or not os.access(root, os.W_OK):
            raise OSError(str(root))
    except (OSError, ValueError) as exc:
        raise AgentStorageConfigurationError(
            "O armazenamento AGY não está disponível para gravação."
        ) from exc
    return str(root)
