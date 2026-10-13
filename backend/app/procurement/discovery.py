"""Mode-neutral PNCP discovery owned by Procurement."""

from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from app.services.ingestion import IngestionService


logger = logging.getLogger(__name__)


class ProcurementDiscovery:
    """Acquire and deduplicate PNCP source candidates without ORM persistence."""

    _FALLBACK_STOP_WORDS = frozenset(
        {
            "compra",
            "contratacao",
            "empresa",
            "especializada",
            "prestacao",
            "servicos",
            "para",
            "festa",
            "cidade",
            "estado",
            "orgao",
            "municipio",
            "aquisicao",
            "projeto",
            "fornecimento",
        }
    )

    def __init__(self, ingestion: IngestionService) -> None:
        self._ingestion = ingestion

    @staticmethod
    def _ata_payload(ata: Any) -> dict[str, Any]:
        return {
            "numero_controle_pncp": ata.numero_controle_pncp_ata,
            "title": f"Ata {ata.numero_ata or ''}",
            "description": ata.objeto,
            "valor_estimado": ata.valor_estimado,
            "valor_homologado": ata.valor_homologado,
            "sigiloso": False,
            "orgao_nome": ata.orgao_nome,
            "uf": ata.uf,
            "data_publicacao": getattr(ata, "data_publicacao_pncp", None),
            "tipo_documento": "ata",
            "permite_adesao": ata.permite_adesao,
            "data_encerramento_proposta": None,
            "tem_resultado": True,
            "situacao": ata.situacao,
        }

    @staticmethod
    def _edital_payload(edital: Any) -> dict[str, Any]:
        return {
            "numero_controle_pncp": edital.numero_controle_pncp,
            "title": edital.title,
            "description": edital.description,
            "valor_estimado": edital.valorTotalEstimado,
            "valor_homologado": edital.valorTotalHomologado,
            "sigiloso": getattr(edital, "sigiloso", False),
            "orgao_nome": edital.orgao_nome,
            "uf": edital.uf,
            "data_publicacao": edital.data_publicacao_pncp,
            "tipo_documento": "edital",
            "permite_adesao": None,
            "data_encerramento_proposta": getattr(
                edital, "data_encerramento_proposta", None
            ),
            "tem_resultado": getattr(edital, "existe_resultado", False),
            "situacao": getattr(edital, "situacao", None),
        }

    def search_contracts(
        self,
        *,
        term: str,
        max_results: int | None,
        status: str | None = None,
        page: int = 1,
        page_size: int | None = None,
    ) -> list[dict[str, Any]]:
        """Acquire contratação source facts without exposing the ingestion service."""
        kwargs: dict[str, Any] = {
            "termo_busca": term,
            "max_resultados": max_results,
        }
        if status is not None:
            kwargs["status"] = status
        if page != 1 or page_size is not None:
            kwargs["pagina"] = page
        if page_size is not None:
            kwargs["tamanho_pagina"] = page_size
        return [
            self._edital_payload(result)
            for result in self._ingestion.buscar_lista_contratacoes(**kwargs)
        ]

    def search_contracts_page(
        self,
        *,
        term: str,
        page: int,
        page_size: int,
        status: str = "todos",
    ) -> tuple[list[dict[str, Any]], int]:
        records, raw_count = self._ingestion.buscar_pagina_contratacoes(
            term,
            pagina=page,
            tamanho_pagina=page_size,
            status=status,
        )
        return [self._edital_payload(record) for record in records], raw_count

    def search_atas(
        self,
        *,
        term: str,
        max_results: int,
        only_current: bool | None = None,
        page: int = 1,
        page_size: int | None = None,
    ) -> list[dict[str, Any]]:
        """Acquire ata source facts without exposing the ingestion service."""
        kwargs: dict[str, Any] = {
            "palavra_chave": term,
            "tamanho_pagina": page_size or max_results,
        }
        if page != 1 or page_size is not None:
            kwargs["pagina"] = page
        if only_current is not None:
            kwargs["somente_vigentes"] = only_current
        return [
            self._ata_payload(result)
            for result in self._ingestion.buscar_atas_rp(**kwargs)
        ]

    def search_atas_page(
        self,
        *,
        term: str,
        page: int,
        page_size: int,
        only_current: bool,
    ) -> tuple[list[dict[str, Any]], int, int]:
        records, raw_count, filtered_count = self._ingestion.buscar_pagina_atas_rp(
            palavra_chave=term,
            pagina=page,
            tamanho_pagina=page_size,
            somente_vigentes=only_current,
        )
        return [self._ata_payload(record) for record in records], raw_count, filtered_count

    def _search_term(
        self,
        raw_by_identity: dict[str, dict[str, Any]],
        *,
        term: str,
        tipo_busca: str,
        limit_per_term: int,
    ) -> None:
        if tipo_busca in ("editais", "ambos"):
            for edital in self.search_contracts(
                term=term, max_results=limit_per_term
            ):
                identity = edital.get("numero_controle_pncp")
                if identity:
                    raw_by_identity.setdefault(identity, edital)
        if tipo_busca in ("atas", "ambos"):
            for ata in self.search_atas(
                term=term, max_results=limit_per_term
            ):
                identity = ata.get("numero_controle_pncp")
                if identity:
                    raw_by_identity.setdefault(identity, ata)

    @classmethod
    def _fallback_keywords(cls, source: str) -> list[str]:
        return [
            word.lower()
            for word in re.findall(
                r"\b[a-zA-ZáéíóúãõâêîôûçÁÉÍÓÚÃÕÂÊÎÔÛÇ]{4,}\b",
                source,
            )
            if word.lower() not in cls._FALLBACK_STOP_WORDS
        ]

    def discover(
        self,
        *,
        search_terms: Sequence[str],
        fallback_source: str,
        max_results: int,
        tipo_busca: str,
    ) -> list[dict[str, Any]]:
        """Return canonical natural-order discoveries, deduplicated by PNCP identity."""
        raw_by_identity: dict[str, dict[str, Any]] = {}
        limit_per_term = min(100, max_results)

        for term in search_terms:
            if len(raw_by_identity) >= max_results:
                break
            try:
                self._search_term(
                    raw_by_identity,
                    term=term,
                    tipo_busca=tipo_busca,
                    limit_per_term=limit_per_term,
                )
            except Exception as exc:
                logger.error("Error searching PNCP for term '%s': %s", term, exc)

        if not raw_by_identity:
            for keyword in self._fallback_keywords(fallback_source):
                try:
                    # Preserve the legacy fallback contract: keyword recovery
                    # searches contratação/editais only.
                    self._search_term(
                        raw_by_identity,
                        term=keyword,
                        tipo_busca="editais",
                        limit_per_term=limit_per_term,
                    )
                    if len(raw_by_identity) >= max_results:
                        break
                except Exception as exc:
                    logger.error(
                        "Error in PNCP keyword fallback '%s': %s", keyword, exc
                    )

        return list(raw_by_identity.values())[:max_results]
