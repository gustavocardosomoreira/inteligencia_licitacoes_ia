"""Backend adapter for streaming a worker-owned export artifact."""

from __future__ import annotations

from collections.abc import Iterator

import requests

from app.core.config import settings


class DocumentExportWorkerUnavailable(RuntimeError):
    pass


class DocumentExportArtifactUnavailable(RuntimeError):
    pass


class DocumentExportArtifactClient:
    def __init__(self, *, base_url: str | None = None, token: str | None = None) -> None:
        self._base_url = (base_url if base_url is not None else settings.DOWNLOAD_WORKER_URL) or ""
        self._token = token if token is not None else settings.DOWNLOAD_WORKER_TOKEN

    def open(self, job_id: str) -> requests.Response:
        if not self._base_url.strip():
            raise DocumentExportWorkerUnavailable(
                "DOWNLOAD_WORKER_URL não está configurada para o backend."
            )
        headers = {}
        if self._token:
            headers["X-Download-Worker-Token"] = self._token
        try:
            response = requests.get(
                f"{self._base_url.rstrip('/')}/artifacts/{job_id}",
                headers=headers,
                stream=True,
                timeout=(5, 120),
            )
        except requests.RequestException as exc:
            raise DocumentExportWorkerUnavailable(
                "O worker de exportação não está acessível."
            ) from exc
        if response.status_code in {404, 410}:
            response.close()
            raise DocumentExportArtifactUnavailable(
                "O pacote ZIP expirou ou não está mais disponível."
            )
        if not response.ok:
            response.close()
            raise DocumentExportWorkerUnavailable(
                f"O worker de exportação respondeu com HTTP {response.status_code}."
            )
        return response

    @staticmethod
    def iter_content(response: requests.Response, *, chunk_size: int = 64 * 1024) -> Iterator[bytes]:
        try:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    yield chunk
        finally:
            response.close()
