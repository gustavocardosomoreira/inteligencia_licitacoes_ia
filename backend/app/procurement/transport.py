from __future__ import annotations

import threading
from typing import Any

from app.integrations.pncp import PNCPClient, parse_numero_controle_pncp
from app.procurement.acquisition import ResourceKind, ResourceRef


_default_pncp_client: PNCPClient | None = None
_default_client_lock = threading.Lock()


def get_procurement_pncp_client() -> PNCPClient:
    """Shared default PNCP client so every Procurement remote call honors one cooldown."""
    global _default_pncp_client
    with _default_client_lock:
        if _default_pncp_client is None:
            _default_pncp_client = PNCPClient()
        return _default_pncp_client


class PNCPMetadataTransport:
    """Remote-only Procurement adapter. It never reads or writes local cache state."""

    def __init__(self, client: PNCPClient | None = None):
        self._client = client or get_procurement_pncp_client()

    def fetch(self, numero_controle_pncp: str, ref: ResourceRef) -> Any:
        if ref.kind == ResourceKind.METADATA:
            return self._client.buscar_metadados_contratacao_strict(numero_controle_pncp)
        if ref.kind == ResourceKind.ITEMS:
            return self._client.list_licitacao_itens_strict(numero_controle_pncp)
        if ref.kind == ResourceKind.CONTRATACAO_FILES:
            return self._client.listar_arquivos_strict(numero_controle_pncp, source_type="contratacao")
        if ref.kind in {ResourceKind.ATA_ENTITIES, ResourceKind.CONTRATO_ENTITIES}:
            cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
            if not (cnpj and ano and sequencial):
                raise ValueError(f"Número de controle PNCP inválido: {numero_controle_pncp}")
            if ref.kind == ResourceKind.ATA_ENTITIES:
                return self._client.buscar_atas_por_compra_strict(cnpj, ano, sequencial)
            return self._client.buscar_contratos_por_compra_strict(cnpj, ano, sequencial)
        if ref.kind in {ResourceKind.ATA_FILES, ResourceKind.CONTRATO_FILES}:
            if not ref.entity_id:
                raise ValueError(f"{ref.kind.value} requer entity_id")
            source_type = "ata" if ref.kind == ResourceKind.ATA_FILES else "contrato"
            return self._client.listar_arquivos_strict(ref.entity_id, source_type=source_type)
        raise ValueError(f"Recurso Procurement desconhecido: {ref.kind}")
