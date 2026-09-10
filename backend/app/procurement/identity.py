from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.integrations.pncp_enums import PNCPFileSource


@dataclass(frozen=True)
class DocumentRef:
    """Canonical identity for one PNCP document attachment."""

    numero_controle_pncp: str
    document_id: int
    source: PNCPFileSource = PNCPFileSource.compra
    source_entity_id: Optional[str] = None
    name: Optional[str] = None
    url: Optional[str] = None

    @property
    def materialization_ncp(self) -> str:
        return self.source_entity_id or self.numero_controle_pncp

    @property
    def source_type(self) -> str:
        """Legacy PNCP client projection."""
        return self.source.value

    @property
    def source_identity(self) -> str:
        """Stable evidence identity, including the related PNCP parent."""
        return (
            f"pncp:{self.numero_controle_pncp}:{self.source.name}:"
            f"{self.materialization_ncp}:{self.document_id}"
        )
