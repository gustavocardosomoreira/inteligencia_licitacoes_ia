from __future__ import annotations

from typing import Any, Mapping, Optional

from app.integrations.pncp import (
    build_pncp_ata_url,
    build_pncp_edital_url,
    canonicalizar_numero_controle_compra,
)


class ProcurementIdentityProjection:
    """Project PNCP identities and portal links for application-layer callers."""

    @staticmethod
    def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
        for key in keys:
            value = mapping.get(key)
            if value is not None and value != "":
                return value
        return None

    @staticmethod
    def _text(value: Any) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def metadata_matches_parent(
        self,
        parent_identity: str,
        metadata: Mapping[str, Any],
    ) -> bool:
        source_identity = self._first(
            metadata,
            "numeroControlePNCP",
            "numero_controle_pncp",
        )
        if source_identity is None:
            return False
        return canonicalizar_numero_controle_compra(str(source_identity)) == (
            canonicalizar_numero_controle_compra(str(parent_identity))
        )

    def ata_identity(self, entity: Mapping[str, Any]) -> Optional[str]:
        return self._text(
            self._first(
                entity,
                "ata_pncp_id",
                "numeroControlePNCP",
                "numeroControlePNCPAta",
                "numero_controle_pncp_ata",
                "numero_controle_pncp",
            )
        )

    def ata_belongs_to_parent(
        self,
        ata_identity: str,
        parent_identity: str,
        entity: Mapping[str, Any] | None = None,
    ) -> bool:
        entity = entity or {}
        explicit_parent = self._text(
            self._first(
                entity,
                "numeroControlePncpCompra",
                "numeroControlePNCPCompra",
                "numero_controle_pncp_compra",
            )
        )
        candidate_parent = explicit_parent or ata_identity
        return canonicalizar_numero_controle_compra(candidate_parent) == (
            canonicalizar_numero_controle_compra(parent_identity)
        )

    @staticmethod
    def edital_url(parent_identity: str) -> Optional[str]:
        return build_pncp_edital_url(parent_identity)

    @staticmethod
    def ata_url(ata_identity: str) -> Optional[str]:
        return build_pncp_ata_url(ata_identity)
