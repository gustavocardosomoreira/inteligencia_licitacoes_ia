from __future__ import annotations

import hashlib
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Iterable, Mapping

from app.minimal_hydrator.pncp_http import (
    PNCP_BASE_URL,
    MinimalPNCPClient,
    _collection,
    parse_numero_controle_pncp,
)


def parse_numero_controle_ata_pncp(value: str) -> tuple[str | None, int | None, int | None, int | None]:
    if not value:
        return None, None, None, None
    text = value.strip()
    try:
        prefix, ata_part = text.rsplit("-", 1)
        cnpj, ano, compra = parse_numero_controle_pncp(prefix)
        ata = int(ata_part)
    except (TypeError, ValueError):
        return None, None, None, None
    if not (cnpj and ano and compra and ata):
        return None, None, None, None
    return cnpj, ano, compra, ata


def _entity_id(entity: Any, source_type: str) -> str | None:
    if not isinstance(entity, Mapping):
        return None
    keys = (
        (
            "numeroControlePNCPAta",
            "numeroControlePNCP",
            "numero_controle_pncp_ata",
            "numero_controle_pncp",
        )
        if source_type == "ata"
        else (
            "numeroControlePNCP",
            "numero_controle_pncp",
            "numeroControlePNCPContrato",
        )
    )
    for key in keys:
        value = entity.get(key)
        if value:
            return str(value)
    return None


def _document_id(item: Mapping[str, Any]) -> int | None:
    value = (
        item.get("pncp_document_id")
        or item.get("sequencial_documento")
        or item.get("sequencialDocumento")
        or item.get("id_documento")
        or item.get("idDocumento")
        or item.get("id")
    )
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class MinimalExportPNCPClient(MinimalPNCPClient):
    """Minimal PNCP client extended only for collective export needs."""

    def fetch_entity_files(self, entity_id: str, source_type: str) -> list[dict[str, Any]]:
        if source_type == "ata":
            cnpj, ano, compra, ata = parse_numero_controle_ata_pncp(entity_id)
            if not (cnpj and ano and compra and ata):
                raise ValueError("Número de controle da ata inválido")
            url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{compra}/atas/{ata}/arquivos"
        elif source_type == "contrato":
            cnpj, ano, sequencial = parse_numero_controle_pncp(entity_id)
            if not (cnpj and ano and sequencial):
                raise ValueError("Número de controle do contrato inválido")
            url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/contratos/{ano}/{sequencial}/arquivos"
        else:
            raise ValueError(f"unsupported export source: {source_type}")
        status, payload = self._request_json(url)
        if status == 200:
            return _collection(payload, f"arquivos/{source_type}")
        if status in {204, 404}:
            return []
        raise RuntimeError(f"PNCP arquivos ({source_type}) retornou HTTP {status}")

    def fetch_contracts_for_ata(self, ata_id: str) -> list[dict[str, Any]]:
        cnpj, ano, compra, ata = parse_numero_controle_ata_pncp(ata_id)
        if not (cnpj and ano and compra and ata):
            raise ValueError("Número de controle da ata inválido")
        status, payload = self._request_json(
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{compra}/atas/{ata}/contratos"
        )
        if status == 200:
            return _collection(payload, "contratos/ata")
        if status in {204, 404}:
            return []
        raise RuntimeError(f"PNCP contratos da ata retornou HTTP {status}")

    def stream_document(
        self,
        numero_controle_pncp: str,
        item: Mapping[str, Any],
        *,
        chunk_size: int = 64 * 1024,
    ) -> Iterable[bytes]:
        document_id = _document_id(item)
        if document_id is None:
            raise ValueError("Documento PNCP sem identificador materializável")
        source_type = str(item.get("source_type") or "contratacao")
        source_entity_id = item.get("source_entity_id")
        materialization_id = str(source_entity_id or numero_controle_pncp)
        direct_url = item.get("url") or item.get("uri") or item.get("download_url")
        targets: list[str] = [str(direct_url)] if direct_url else []
        if source_type == "ata":
            cnpj, ano, compra, ata = parse_numero_controle_ata_pncp(materialization_id)
            if cnpj and ano and compra and ata:
                targets.append(
                    f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{compra}/atas/{ata}/arquivos/{document_id}"
                )
        elif source_type == "contrato":
            cnpj, ano, sequencial = parse_numero_controle_pncp(materialization_id)
            if cnpj and ano and sequencial:
                targets.append(
                    f"{PNCP_BASE_URL}/orgaos/{cnpj}/contratos/{ano}/{sequencial}/arquivos/{document_id}"
                )
        else:
            cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
            if cnpj and ano and sequencial:
                targets.append(
                    f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos/{document_id}"
                )
            targets.append(
                f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}/documentos/{document_id}/download"
            )

        last_error: BaseException | None = None
        for url in dict.fromkeys(targets):
            for attempt in range(self.max_attempts):
                self.coordination.wait_for_provider_cooldown()
                request = urllib.request.Request(url, headers=self._headers, method="GET")
                try:
                    response = urllib.request.urlopen(request, timeout=self.timeout)
                except urllib.error.HTTPError as exc:
                    status = int(exc.code)
                    if status in {204, 404}:
                        last_error = None
                        break
                    last_error = exc
                    delay = 0.5 * (2**attempt)
                    if status == 429:
                        retry_after = exc.headers.get("Retry-After") if exc.headers else None
                        try:
                            if retry_after is not None:
                                delay = max(delay, float(retry_after))
                        except (TypeError, ValueError):
                            pass
                        self.coordination.extend_provider_cooldown(delay)
                    if attempt < self.max_attempts - 1:
                        time.sleep(delay)
                        continue
                    break
                except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                    last_error = exc
                    if attempt < self.max_attempts - 1:
                        time.sleep(0.5 * (2**attempt))
                        continue
                    break
                try:
                    status = int(getattr(response, "status", 200))
                    if status in {204, 404}:
                        last_error = None
                        break
                    if status != 200:
                        last_error = RuntimeError(
                            f"PNCP arquivo retornou HTTP {status}"
                        )
                        break
                    while True:
                        chunk = response.read(chunk_size)
                        if not chunk:
                            return
                        yield chunk
                    return
                finally:
                    response.close()
        if last_error is not None:
            raise RuntimeError(f"Falha ao baixar arquivo PNCP: {type(last_error).__name__}") from last_error


class MinimalExportSource:
    """Discover the same purchase/ata/contract document scope without ORM imports."""

    def __init__(self, client) -> None:
        self.client = client

    @staticmethod
    def _normalize(raw_files: list[Any], source_type: str, entity_id: str | None) -> list[dict[str, Any]]:
        source_name = "compra" if source_type == "contratacao" else source_type
        normalized = []
        for raw in raw_files:
            if not isinstance(raw, Mapping):
                continue
            document_id = _document_id(raw)
            if document_id is None:
                continue
            item = dict(raw)
            item["source"] = source_name
            item["source_type"] = source_type
            item["source_entity_id"] = entity_id
            item["pncp_document_id"] = document_id
            normalized.append(item)
        return normalized

    @staticmethod
    def _assign_ids(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[str, str | None, int]] = set()
        result = []
        for item in files:
            key = (
                str(item["source_type"]),
                str(item["source_entity_id"]) if item.get("source_entity_id") else None,
                int(item["pncp_document_id"]),
            )
            if key in seen:
                continue
            seen.add(key)
            entity = item.get("source_entity_id")
            if entity:
                suffix = hashlib.sha1(str(entity).encode("utf-8")).hexdigest()[:8]
                public_id = f"{item['source']}__{suffix}__{item['pncp_document_id']}"
            else:
                public_id = f"{item['source']}__{item['pncp_document_id']}"
            item = dict(item)
            item["id"] = public_id
            result.append(item)
        return result

    def discover(self, numero_controle_pncp: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
        errors: dict[str, str] = {}
        collected: list[dict[str, Any]] = []

        try:
            collected.extend(self._normalize(
                self.client.fetch_files(numero_controle_pncp),
                "contratacao",
                None,
            ))
        except Exception as exc:
            errors["contratacao_files"] = type(exc).__name__

        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            errors["related_entities"] = "invalid_numero_controle_pncp"
            return self._assign_ids(collected), errors

        atas: list[dict[str, Any]] = []
        try:
            atas = self.client.fetch_atas(cnpj, ano, sequencial)
        except Exception as exc:
            errors["ata_entities"] = type(exc).__name__

        contract_ids: list[str] = []
        seen_contract_ids: set[str] = set()

        def add_contracts(values: Any) -> None:
            if not isinstance(values, list):
                return
            for entity in values:
                contract_id = _entity_id(entity, "contrato")
                if contract_id and contract_id not in seen_contract_ids:
                    seen_contract_ids.add(contract_id)
                    contract_ids.append(contract_id)

        for ata in atas:
            ata_id = _entity_id(ata, "ata")
            if not ata_id:
                continue
            try:
                collected.extend(self._normalize(
                    self.client.fetch_entity_files(ata_id, "ata"),
                    "ata",
                    ata_id,
                ))
            except Exception as exc:
                errors[f"ata_files:{ata_id}"] = type(exc).__name__
            try:
                add_contracts(self.client.fetch_contracts_for_ata(ata_id))
            except Exception as exc:
                errors[f"ata_contracts:{ata_id}"] = type(exc).__name__

        try:
            add_contracts(self.client.fetch_contratos(cnpj, ano, sequencial))
        except Exception as exc:
            errors["contrato_entities"] = type(exc).__name__

        for contract_id in contract_ids:
            try:
                collected.extend(self._normalize(
                    self.client.fetch_entity_files(contract_id, "contrato"),
                    "contrato",
                    contract_id,
                ))
            except Exception as exc:
                errors[f"contrato_files:{contract_id}"] = type(exc).__name__

        return self._assign_ids(collected), errors

    def stream(self, numero_controle_pncp: str, item: Mapping[str, Any]) -> Iterable[bytes]:
        yield from self.client.stream_document(numero_controle_pncp, item)
