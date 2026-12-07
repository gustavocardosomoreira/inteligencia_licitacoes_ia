"""Run Huey consumer and private artifact server in one Railway worker service."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

from app.core.config import settings
from app.workers.document_export_tasks import cleanup_expired_artifacts, reconcile_document_exports


def _terminate(processes: list[subprocess.Popen]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + 10
    for process in processes:
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        if process.poll() is None:
            process.kill()


def main() -> int:
    workers = max(1, int(settings.DOWNLOAD_EXPORT_WORKERS or 1))
    port = os.environ.get("PORT", "8080")
    # Recover durable work before the consumer starts. Duplicate Huey messages are
    # harmless because the durable queued->running claim is fenced by run_token.
    reconcile_document_exports(startup=True)
    cleanup_expired_artifacts()
    processes = [
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "huey.bin.huey_consumer",
                "app.workers.document_export_tasks.huey",
                "-w",
                str(workers),
                "-k",
                "thread",
                "-g",
                "TERM",
            ]
        ),
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.workers.document_export_http:app",
                "--host",
                "0.0.0.0",
                "--port",
                str(port),
            ]
        ),
    ]

    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        _terminate(processes)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        while not stopping:
            for process in processes:
                code = process.poll()
                if code is not None:
                    _terminate(processes)
                    return int(code)
            time.sleep(0.5)
    finally:
        _terminate(processes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
