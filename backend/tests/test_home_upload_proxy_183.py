"""Opt-in Nginx -> real upload API test, isolated from running application servers.

Run with RUN_NGINX_UPLOAD_TEST=1; requires Docker and nginx:alpine.
No database, inference, application lifespan or existing server is used.
"""

from io import BytesIO
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
import uuid

from fastapi import FastAPI
import httpx
import pytest
from reportlab.pdfgen import canvas
import uvicorn

from app.api.entry_preparation_endpoints import router, get_entry_preparation_store
from app.entry_preparation import EntryPreparationStore


@pytest.mark.skipif(
    os.environ.get("RUN_NGINX_UPLOAD_TEST") != "1",
    reason="opt-in Docker proxy integration",
)
def test_nginx_upload_file_envelope_and_session_limits(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_entry_preparation_store] = lambda: store

    @app.middleware("http")
    async def mark_backend(request, call_next):
        response = await call_next(request)
        response.headers["X-Issue183-Backend"] = "reached"
        return response

    listener = socket.socket()
    listener.bind(("0.0.0.0", 0))
    port = listener.getsockname()[1]
    listener.listen(128)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    worker = threading.Thread(
        target=server.run,
        kwargs={"sockets": [listener]},
        daemon=True,
    )
    worker.start()
    name = "issue183-upload-" + uuid.uuid4().hex[:10]
    label = "codex.repo=inteligencia_licitacoes_ia"

    def docker(*args):
        result = subprocess.run(
            ["docker", *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
        return result.stdout.strip()

    try:
        deadline = time.monotonic() + 20
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        host = docker(
            "run",
            "--rm",
            "--label",
            label,
            "nginx:alpine",
            "getent",
            "hosts",
            "host.docker.internal",
        ).split()[0]
        if ":" in host:
            host = f"[{host}]"
        template = (
            Path(__file__).resolve().parents[2] / "frontend/nginx.conf.template"
        ).read_text(encoding="utf-8")
        config = (
            template.replace("${BACKEND_URL}", host)
            .replace("${BACKEND_PORT}", str(port))
            .replace("${DNS_RESOLVER}", "127.0.0.11")
        )
        config_path = tmp_path / "nginx.conf"
        config_path.write_text(config, encoding="utf-8")
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--label",
            label,
            "--label",
            "codex.issue=183",
            "-p",
            "127.0.0.1::8080",
            "-v",
            f"{config_path.resolve()}:/etc/nginx/nginx.conf:ro",
            "nginx:alpine",
        )
        mapped_port = docker("port", name, "8080/tcp").rsplit(":", 1)[1]
        client = httpx.Client(
            base_url=f"http://127.0.0.1:{mapped_port}",
            timeout=60,
        )
        deadline = time.monotonic() + 20
        while True:
            try:
                response = client.get("/api/entry-preparations/not-found")
                if response.headers.get("X-Issue183-Backend"):
                    break
            except httpx.TransportError:
                pass
            assert time.monotonic() < deadline, docker("logs", name)
            time.sleep(0.1)

        buffer = BytesIO()
        pdf = canvas.Canvas(buffer)
        pdf.drawString(
            30,
            740,
            "Synthetic procurement source: black steel bench, 95 cm, capacity 150 kg.",
        )
        pdf.save()
        minimal = buffer.getvalue()

        def preparation():
            response = client.post(
                "/api/entry-preparations",
                json={"modo_operacao": "pesquisa_precos", "texto": ""},
            )
            assert response.status_code == 201, response.text + docker("logs", name)
            return response.json()

        def upload(session, size):
            content = minimal + b" " * (size - len(minimal))
            return client.post(
                f"/api/entry-preparations/{session['preparation_id']}/files",
                headers={"X-Preparation-Token": session["token"]},
                files={"files": ("source.pdf", content, "application/pdf")},
            )

        session = preparation()
        for size in (1_104_735, 25 * 1024 * 1024):
            response = upload(session, size)
            assert response.status_code == 201, response.text + docker("logs", name)
            assert response.headers["X-Issue183-Backend"] == "reached"
            assert response.json()["sources"][0]["size_bytes"] == size
            assert response.json()["sources"][0]["state"] == "ready"
        response = upload(session, 25 * 1024 * 1024 + 1)
        assert response.status_code == 413
        assert response.headers.get("X-Issue183-Backend") == "reached"
        assert response.json()["detail"]["code"] == "file_too_large"
        response = upload(session, 26 * 1024 * 1024 + 1)
        assert response.status_code == 413
        assert "X-Issue183-Backend" not in response.headers
        assert "html" in response.headers["content-type"]
        response = client.post(
            "/api/entry-preparations",
            content=b"x" * (2 * 1024 * 1024),
        )
        assert response.status_code == 413
        assert "X-Issue183-Backend" not in response.headers
        session = preparation()
        for _ in range(4):
            assert upload(session, 25 * 1024 * 1024).status_code == 201
        response = upload(session, len(minimal))
        assert response.status_code == 413
        assert response.json()["detail"]["code"] == "session_too_large"
        session = preparation()
        for _ in range(20):
            assert upload(session, len(minimal)).status_code == 201
        response = upload(session, len(minimal))
        assert response.status_code == 413
        assert response.json()["detail"]["code"] == "too_many_files"
        client.close()
    finally:
        subprocess.run(
            ["docker", "rm", "-f", name],
            capture_output=True,
            timeout=30,
        )
        server.should_exit = True
        worker.join(10)
        listener.close()
        store.close()
