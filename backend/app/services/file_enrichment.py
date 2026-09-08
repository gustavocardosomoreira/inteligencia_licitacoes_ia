"""
FileEnrichmentService — deep module for unified file enrichment.

Single responsibility: given a WorkspaceCandidate, return a merged,
deduplicated list of all files (edital, atas, contratos) annotated with
tipo_documento_nome.

Design decisions:
- ADR-001: Returns raw data with tipo_documento_nome — no agent-specific flags.
- ADR-002: Uses pncp_enums.get_tipo_documento_nome() for enum resolution.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.integrations.pncp import PNCPClient, parse_numero_controle_pncp
from app.integrations.pncp_enums import PNCPFileSource, get_tipo_documento_nome


class FileEnrichmentService:
    """Unified file enrichment for workspace candidates.

    Hides cache check, PNCP fallback, merge, and tipo_documento_nome
    derivation behind a single public method.
    """

    def __init__(self, pncp_client: PNCPClient, db: Session) -> None:
        self._pncp = pncp_client
        self._db = db

    def enrich_candidate_files(self, candidate) -> List[Dict[str, Any]]:
        """Return unified file list for *candidate*, enriched with tipo_documento_nome.

        1. Reads arquivos_json (edital/TR files)
        2. Reads atas_json (ata files) — fetches from PNCP if cache empty
        3. Reads contratos_json (contrato files) — fetches from PNCP if cache empty
        4. Merges all files into unified list, deduplicates by ``id``
        5. Annotates each file with ``tipo_documento_nome``
        """
        arquivos = self._read_cache(candidate.arquivos_json)
        atas = self._read_cache(candidate.atas_json)
        contratos = self._read_cache(candidate.contratos_json)

        # PNCP fallback: fetch atas/contratos when cache is empty
        if candidate.tem_resultado:
            atas = self._fetch_and_cache_type(
                candidate, atas, "atas", source_type="ata"
            )
            contratos = self._fetch_and_cache_type(
                candidate, contratos, "contratos", source_type="contrato"
            )

        # Merge all three lists with source annotation
        # Strip agent-internal tags per ADR-001 before merging
        # Generate composite IDs to prevent collisions across sources
        all_files = []
        all_files.extend(self._tag_and_prefix(arquivos, PNCPFileSource.compra))
        all_files.extend(self._tag_and_prefix(atas, PNCPFileSource.ata))
        all_files.extend(self._tag_and_prefix(contratos, PNCPFileSource.contrato))

        # Deduplicate by composite id (first occurrence wins)
        seen_ids: set = set()
        deduplicated: List[Dict[str, Any]] = []
        for f in all_files:
            fid = f.get("id")
            if fid not in seen_ids:
                seen_ids.add(fid)
                deduplicated.append(f)

        # Enrich with tipo_documento_nome
        for f in deduplicated:
            f["tipo_documento_nome"] = get_tipo_documento_nome(
                f.get("tipo_documento_id")
                if f.get("tipo_documento_id") is not None
                else f.get("tipoDocumentoId")
            )

        return deduplicated

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _read_cache(raw_json: Optional[str]) -> List[Dict[str, Any]]:
        """Deserialize a JSON cache column, returning [] on None/empty."""
        if not raw_json:
            return []
        try:
            data = json.loads(raw_json)
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    def _fetch_and_cache_type(
        self,
        candidate,
        cached_files: List[Dict[str, Any]],
        field_prefix: str,
        source_type: str,
    ) -> List[Dict[str, Any]]:
        """Fetch files from PNCP if cache is empty, write back to DB.

        Args:
            candidate: The WorkspaceCandidate to fetch for.
            cached_files: Currently cached file list (may be empty).
            field_prefix: 'atas' or 'contratos' — maps to *_json and *_fetched_at columns.
            source_type: PNCP source_type parameter ('ata' or 'contrato').
        """
        # Check if cache has data (not None means it was populated, even if empty)
        json_attr = f"{field_prefix}_json"
        if getattr(candidate, json_attr) is not None:
            return cached_files

        cnpj, ano, sequencial = parse_numero_controle_pncp(
            candidate.numero_controle_pncp
        )
        if not all([cnpj, ano, sequencial]):
            return []

        # Discover parent items (atas or contratos)
        if source_type == "ata":
            items_ncp = self._pncp.buscar_atas_por_compra(cnpj, ano, sequencial)
        else:
            items_ncp = self._pncp.buscar_contratos_por_compra(
                cnpj, ano, sequencial
            )
        if not items_ncp:
            # Cache empty result to avoid repeated calls
            setattr(candidate, json_attr, "[]")
            setattr(candidate, f"{field_prefix}_fetched_at", datetime.now(timezone.utc))
            self._db.commit()
            return []

        # Collect files from all items
        all_files: List[Dict[str, Any]] = []
        for item in items_ncp:
            ncp = item.get("numeroControlePNCP")
            if ncp:
                files = self._pncp.listar_arquivos(ncp, source_type=source_type)
                all_files.extend(files)

        # Always cache (even if empty) to avoid repeated calls
        setattr(candidate, json_attr, json.dumps(all_files))
        setattr(candidate, f"{field_prefix}_fetched_at", datetime.now(timezone.utc))
        self._db.commit()

        return all_files

    @staticmethod
    def _tag_and_prefix(
        files: List[Dict[str, Any]], source: PNCPFileSource
    ) -> List[Dict[str, Any]]:
        """Annotate a file list with source type and composite IDs.

        Strips agent-internal 'tag' field per ADR-001 before merging.
        """
        result = []
        for f in files:
            f.pop("tag", None)
            f["source"] = source.name
            document_id = f.get("id")
            if document_id is None:
                document_id = (
                    f.get("sequencial_documento")
                    or f.get("sequencialDocumento")
                    or f.get("document_id")
                    or f.get("idDocumento")
                )
            f["id"] = f"{source.name}__{document_id}"
            result.append(f)
        return result
