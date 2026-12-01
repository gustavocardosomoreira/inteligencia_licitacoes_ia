from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional


CONSULTA_BASE_URL = "https://pncp.gov.br/api/consulta/v1"
PNCP_BASE_URL = "https://pncp.gov.br/api/pncp/v1"


def parse_numero_controle_pncp(value: str) -> tuple[Optional[str], Optional[int], Optional[int]]:
    if not value:
        return None, None, None
    match = re.search(r"^(\d{14})-\d+-0*(\d+)/(\d{4})(?:-0*\d+)?$", value.strip())
    if match:
        return match.group(1), int(match.group(3)), int(match.group(2))
    parts = value.strip().split("/")
    if len(parts) == 2 and parts[1].isdigit():
        prefix = parts[0].split("-")
        if len(prefix) >= 3 and prefix[0].isdigit() and len(prefix[0]) == 14:
            try:
                return prefix[0], int(parts[1]), int(prefix[-1])
            except ValueError:
                pass
    return None, None, None


def _provider_error(payload: dict[str, Any]) -> bool:
    try:
        status = int(payload.get("status") or payload.get("statusCode") or 0)
    except (TypeError, ValueError):
        status = 0
    return bool(payload.get("error") or payload.get("errors") or status >= 400)


def _metadata(payload: Any) -> dict[str, Any]:
    error_fields = {"message", "mensagem", "status", "timestamp", "path"}
    if (
        not isinstance(payload, dict)
        or not payload
        or _provider_error(payload)
        or set(payload).issubset(error_fields)
    ):
        raise RuntimeError("PNCP metadata retornou HTTP 200 com objeto ausente ou inválido")
    return payload


def _collection(payload: Any, label: str) -> list[dict[str, Any]]:
    rows = payload
    if isinstance(payload, dict):
        if _provider_error(payload):
            raise ValueError(f"Resposta PNCP 200 inválida para {label}: erro do provedor")
        rows = payload.get("data") if isinstance(payload.get("data"), list) else payload.get("items")
    if not isinstance(rows, list):
        raise ValueError(f"Resposta PNCP 200 inválida para {label}: coleção ausente")
    if not all(isinstance(item, dict) for item in rows):
        raise ValueError(f"Resposta PNCP 200 inválida para {label}: registro inválido")
    return rows


class MinimalPNCPClient:
    """stdlib-only PNCP client preserving the background hydration semantics."""

    def __init__(
        self,
        coordination,
        *,
        timeout: float = 27.0,
        max_attempts: int = 3,
        sleeper=time.sleep,
    ) -> None:
        self.coordination = coordination
        self.timeout = float(timeout)
        self.max_attempts = max(1, int(max_attempts))
        self._sleep = sleeper
        self._headers = {
            "User-Agent": "licinexus-mcp/0.2.1 (+https://github.com/Licinexus/licinexus-mcp)",
            "Accept": "application/json",
        }

    def _request_json(
        self,
        url: str,
        *,
        params: Optional[dict[str, Any]] = None,
    ) -> tuple[int, Any]:
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        last_error: Optional[BaseException] = None
        for attempt in range(self.max_attempts):
            self.coordination.wait_for_provider_cooldown()
            request = urllib.request.Request(url, headers=self._headers, method="GET")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    status = int(response.status)
                    raw = response.read()
                payload = None if not raw else json.loads(raw.decode("utf-8"))
                return status, payload
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                raw = exc.read()
                try:
                    payload = None if not raw else json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    payload = None
                if 400 <= status < 500 and status not in {408, 429}:
                    return status, payload
                last_error = exc
                sleep_seconds = 0.5 * (2**attempt)
                if status == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        if retry_after is not None:
                            sleep_seconds = max(sleep_seconds, float(retry_after))
                    except (TypeError, ValueError):
                        pass
                    self.coordination.extend_provider_cooldown(sleep_seconds)
                if attempt < self.max_attempts - 1:
                    if status == 429:
                        self.coordination.wait_for_provider_cooldown()
                    else:
                        self._sleep(sleep_seconds)
                    continue
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                last_error = exc
                if attempt < self.max_attempts - 1:
                    self._sleep(0.5 * (2**attempt))
                    continue
            break
        raise RuntimeError(f"Falha de transporte PNCP: {type(last_error).__name__}") from last_error

    def fetch(self, numero_controle_pncp: str, kind: str) -> Any:
        if kind == "metadata":
            return self.fetch_metadata(numero_controle_pncp)
        if kind == "items":
            return self.fetch_items(numero_controle_pncp)
        if kind == "contratacao_files":
            return self.fetch_files(numero_controle_pncp)
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            raise ValueError("Número de controle PNCP inválido")
        if kind == "ata_entities":
            return self.fetch_atas(cnpj, ano, sequencial)
        if kind == "contrato_entities":
            return self.fetch_contratos(cnpj, ano, sequencial)
        raise ValueError(f"unsupported hydration resource: {kind}")

    def fetch_metadata(self, numero_controle_pncp: str) -> Optional[dict[str, Any]]:
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        last_error: Optional[BaseException] = None
        if cnpj and ano and sequencial:
            try:
                status, payload = self._request_json(
                    f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}"
                )
                if status == 200:
                    return _metadata(payload)
                if status != 404:
                    raise RuntimeError(f"PNCP metadata retornou HTTP {status}")
            except Exception as exc:
                last_error = exc

        try:
            status, payload = self._request_json(
                f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}"
            )
            if status == 200:
                return _metadata(payload)
            if status == 404:
                if last_error is not None:
                    raise RuntimeError("PNCP metadata indisponível; rota alternativa ausente") from last_error
                return None
            raise RuntimeError(f"PNCP metadata retornou HTTP {status}")
        except Exception as exc:
            if last_error is not None:
                raise RuntimeError("Falha ao buscar metadados PNCP por ambas as rotas") from exc
            raise

    def fetch_items(self, numero_controle_pncp: str) -> list[dict[str, Any]]:
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            raise ValueError("Número de controle PNCP inválido")
        last_error: Optional[BaseException] = None
        try:
            status, payload = self._request_json(
                f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens",
                params={"pagina": 1, "tamanhoPagina": 50},
            )
            if status == 200:
                return _collection(payload, "itens")
            if status == 204:
                return []
            if status != 404:
                raise RuntimeError(f"PNCP itens retornou HTTP {status}")
        except Exception as exc:
            last_error = exc
        try:
            status, payload = self._request_json(
                f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens",
                params={"pagina": 1},
            )
            if status == 200:
                return _collection(payload, "itens")
            if status == 204:
                return []
            if status == 404:
                if last_error is not None:
                    raise RuntimeError("PNCP itens indisponível; rota alternativa ausente") from last_error
                return []
            raise RuntimeError(f"PNCP itens retornou HTTP {status}")
        except Exception as exc:
            if last_error is not None:
                raise RuntimeError("Falha ao buscar itens PNCP por ambas as rotas") from exc
            raise

    def fetch_files(self, numero_controle_pncp: str) -> list[dict[str, Any]]:
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            raise ValueError("Número de controle PNCP inválido")
        status, payload = self._request_json(
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos"
        )
        if status == 200:
            return _collection(payload, "arquivos/contratacao")
        if status in {204, 404}:
            return []
        raise RuntimeError(f"PNCP arquivos (contratacao) retornou HTTP {status}")

    def fetch_atas(self, cnpj: str, ano: int, sequencial: int) -> list[dict[str, Any]]:
        status, payload = self._request_json(
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/atas"
        )
        if status == 200:
            return _collection(payload, "atas")
        if status in {204, 404}:
            return []
        raise RuntimeError(f"PNCP atas retornou HTTP {status}")

    def fetch_contratos(self, cnpj: str, ano: int, sequencial: int) -> list[dict[str, Any]]:
        url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/contratos/contratacao/{ano}/{sequencial}"
        page = 1
        collected: list[dict[str, Any]] = []
        expected_more = False
        advertised_total_pages = 0
        while True:
            status, payload = self._request_json(
                url, params={"pagina": page, "tamanhoPagina": 50}
            )
            if status in {204, 404}:
                if expected_more or (collected and status == 404):
                    raise RuntimeError("PNCP contratos: página subsequente ausente")
                return collected
            if status != 200:
                raise RuntimeError(f"PNCP contratos retornou HTTP {status}")
            items = _collection(payload, "contratos")
            if expected_more and not items:
                raise RuntimeError("PNCP contratos: página anunciada vazia")
            collected.extend(items)
            total_pages = int(payload.get("totalPaginas") or 0) if isinstance(payload, dict) else 0
            has_remaining = isinstance(payload, dict) and "paginasRestantes" in payload
            remaining_pages = int(payload.get("paginasRestantes") or 0) if has_remaining else None
            advertised_total_pages = max(advertised_total_pages, total_pages)
            expected_more = advertised_total_pages > page or (
                remaining_pages is not None and remaining_pages > 0
            )
            if not expected_more and (
                (advertised_total_pages and page >= advertised_total_pages)
                or (remaining_pages is not None and remaining_pages <= 0)
            ):
                break
            if not expected_more and len(items) < 50:
                break
            page += 1
        return collected
