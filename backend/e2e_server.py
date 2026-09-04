"""Local deterministic backend entrypoint used by Playwright."""

from __future__ import annotations

import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'e2e-browser.db').as_posix()}")
os.environ.setdefault("E2E_TEST_MODE", "true")
os.environ.setdefault("E2E_TEST_TOKEN", "local-e2e-token")
os.environ.setdefault("RAILWAY_ENVIRONMENT_NAME", "development")
os.environ.setdefault("APP_COMMIT_SHA", "local")
os.environ.setdefault("AGY_STORAGE_DIR", str(ROOT / ".e2e-agy-storage"))

import uvicorn


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, log_level="warning")
