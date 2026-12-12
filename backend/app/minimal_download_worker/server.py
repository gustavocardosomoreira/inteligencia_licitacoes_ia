from __future__ import annotations

import hmac
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from typing import Any

from app.minimal_download_worker.runtime import artifact_path


logger = logging.getLogger(__name__)


class DownloadWorkerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address, *, runtime, store, token: str, storage_root: Path):
        self.runtime = runtime
        self.store = store
        self.token = token
        self.storage_root = Path(storage_root)
        super().__init__(server_address, DownloadWorkerHandler)


class DownloadWorkerHandler(BaseHTTPRequestHandler):
    server: DownloadWorkerHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        logger.info("download-worker http: " + format, *args)

    def _authorized(self) -> bool:
        configured = self.server.token
        if not configured:
            return True
        supplied = self.headers.get("X-Download-Worker-Token", "")
        return hmac.compare_digest(supplied, configured)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._json(200, {"status": "ok"})
            return
        match = re.fullmatch(r"/artifacts/([0-9a-fA-F-]{36})", self.path)
        if match is None:
            self._json(404, {"detail": "not found"})
            return
        if not self._authorized():
            self._json(401, {"detail": "unauthorized"})
            return
        job_id = match.group(1)
        try:
            record = self.server.store.get_artifact(job_id)
        except Exception:
            logger.exception("artifact lookup failed for %s", job_id)
            self._json(503, {"detail": "artifact store unavailable"})
            return
        if record is None:
            self._json(404, {"detail": "artifact not available"})
            return
        if record.status == "expired":
            self._json(410, {"detail": "artifact expired"})
            return
        if not record.ready or not record.artifact_key:
            self._json(404, {"detail": "artifact not available"})
            return
        try:
            path = artifact_path(record.artifact_key, storage_root=self.server.storage_root)
        except ValueError:
            self._json(404, {"detail": "artifact not available"})
            return
        if not path.is_file():
            self._json(404, {"detail": "artifact not available"})
            return
        filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", record.filename or "workspace_documentos.zip")
        try:
            size = path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            with path.open("rb") as source:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_POST(self) -> None:
        if self.path != "/wake":
            self._json(404, {"detail": "not found"})
            return
        if not self._authorized():
            self._json(401, {"detail": "unauthorized"})
            return
        content_length = int(self.headers.get("Content-Length") or 0)
        if content_length:
            self.rfile.read(content_length)
        try:
            ack = self.server.runtime.accept_wake()
        except Exception:
            logger.exception("private document-export wake failed")
            self._json(503, {"detail": "wake failed"})
            return
        self._json(200, {"status": ack.status})


def build_server(address, *, runtime, store, token: str, storage_root: Path) -> DownloadWorkerHTTPServer:
    return DownloadWorkerHTTPServer(
        address,
        runtime=runtime,
        store=store,
        token=token,
        storage_root=storage_root,
    )
