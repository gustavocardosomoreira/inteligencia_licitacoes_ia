from __future__ import annotations

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from app.minimal_hydrator.db import DirectHydrationStore
from app.minimal_hydrator.runtime import MinimalHydrationRuntime


logger = logging.getLogger(__name__)


class HydratorHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address, runtime: MinimalHydrationRuntime, token: str):
        self.runtime = runtime
        self.token = token
        super().__init__(server_address, HydratorRequestHandler)


class HydratorRequestHandler(BaseHTTPRequestHandler):
    server: HydratorHTTPServer

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.info("hydrator-http " + fmt, *args)

    def _write_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not self.server.token:
            return True
        return self.headers.get("Authorization") == f"Bearer {self.server.token}"

    def do_GET(self) -> None:
        if self.path == "/health":
            self._write_json(200, {"status": "ok"})
            return
        if self.path == "/status":
            if not self._authorized():
                self._write_json(401, {"detail": "unauthorized"})
                return
            snapshot = self.server.runtime.snapshot()
            self._write_json(
                200,
                {
                    "lifecycle_state": snapshot.lifecycle,
                    "drain_session_id": snapshot.session_id,
                    "requested_generation": snapshot.requested_generation,
                    "observed_generation": snapshot.observed_generation,
                },
            )
            return
        self._write_json(404, {"detail": "not found"})

    def do_POST(self) -> None:
        if self.path != "/wake":
            self._write_json(404, {"detail": "not found"})
            return
        if not self._authorized():
            self._write_json(401, {"detail": "unauthorized"})
            return
        content_length = int(self.headers.get("Content-Length") or 0)
        if content_length:
            try:
                json.loads(self.rfile.read(content_length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._write_json(400, {"detail": "invalid json"})
                return
        try:
            ack = self.server.runtime.accept_wake()
        except Exception as exc:
            logger.exception("private hydrator wake failed")
            self._write_json(503, {"detail": str(exc)})
            return
        self._write_json(
            200,
            {
                "acknowledgement": ack.acknowledgement,
                "lifecycle_state": ack.lifecycle_state,
                "drain_session_id": ack.drain_session_id,
            },
        )


def run() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required for minimal hydrator")
    port = int(os.environ.get("PORT", "8080"))
    token = os.environ.get("HYDRATION_RUNTIME_TOKEN", "").strip()
    store = DirectHydrationStore(database_url)
    runtime = MinimalHydrationRuntime(store)
    server = HydratorHTTPServer(("0.0.0.0", port), runtime, token)
    runtime.reconcile_startup()
    logger.info("minimal hydrator listening on port %s", port)
    try:
        server.serve_forever(poll_interval=1.0)
    finally:
        server.server_close()

