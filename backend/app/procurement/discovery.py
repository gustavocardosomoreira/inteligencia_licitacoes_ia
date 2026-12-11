"""Mode-neutral PNCP discovery owned by Procurement."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from app.integrations.pncp import canonicalizar_numero_controle_compra
from app.services.ingestion import IngestionService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DiscoveryPage:
    records: list[dict[str, Any]]
    raw_count: int
    filtered_count: int
    has_more: bool | None


class ProcurementDiscovery:
    """Acquire and deduplicate PNCP source candidates without ORM persistence."""

    MAX_RESULTS_PER_SOURCE = 200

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
        ata_identity = ata.numero_controle_pncp_ata
        parent_identity = getattr(ata, "numero_controle_pncp_compra", None)
        if not parent_identity:
            parent_identity = canonicalizar_numero_controle_compra(ata_identity)
        municipio = str(getattr(ata, "municipio", None) or "").strip()
        uf = str(getattr(ata, "uf", None) or "").strip()
        local = "/".join(part for part in (municipio, uf) if part) or None
        source_payload = {
            "numero_ata": getattr(ata, "numero_ata", None),
            "ata_pncp_id": ata_identity,
            "data_atualizacao": (
                getattr(ata, "data_atualizacao", None)
                or getattr(ata, "data_publicacao_pncp_ata", None)
                or getattr(ata, "data_publicacao_pncp", None)
            ),
            "orgao_nome": getattr(ata, "orgao_nome", None),
            "local": local,
            "permite_adesao": getattr(ata, "permite_adesao", None),
            "objeto": getattr(ata, "objeto", None),
        }
        modalidade = getattr(ata, "modalidade_nome", None)
        if modalidade:
            source_payload["modalidade"] = modalidade
        return {
            "numero_controle_pncp": parent_identity,
            "source_type": "ata",
            "source_entity_id": ata_identity,
            # Ata discovery establishes the canonical parent identity, but the
            # parent's own metadata must come from contratação/editais data.
            "title": f"Contratação {parent_identity}",
            "description": None,
            "valor_estimado": None,
            "valor_homologado": None,
            "sigiloso": False,
            "orgao_nome": None,
            "uf": None,
            "data_publicacao": None,
            # Candidate type remains the canonical contratação. Discovery
            # provenance is represented separately by source_type.
            "tipo_documento": "edital",
            "permite_adesao": None,
            "data_encerramento_proposta": None,
            "tem_resultado": False,
            "situacao": None,
            "_source_payload": source_payload,
        }

    @staticmethod
    def _edital_payload(edital: Any) -> dict[str, Any]:
        municipio = str(getattr(edital, "municipio", None) or "").strip()
        uf = str(getattr(edital, "uf", None) or "").strip()
        local = "/".join(part for part in (municipio, uf) if part) or None
        return {
            "numero_controle_pncp": edital.numero_controle_pncp,
            "source_type": "edital",
            "source_entity_id": edital.numero_controle_pncp,
            "title": edital.title,
            "description": edital.description,
            "valor_estimado": edital.valorTotalEstimado,
            "valor_homologado": edital.valorTotalHomologado,
            "sigiloso": getattr(edital, "sigiloso", False),
            "orgao_nome": edital.orgao_nome,
            "uf": edital.uf,
            "local": local,
            "modalidade": getattr(edital, "modalidade_nome", None),
            "srp": getattr(edital, "srp", None),
            "data_atualizacao": (
                getattr(edital, "data_atualizacao_pncp", None)
                or edital.data_publicacao_pncp
            ),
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
        result = self.contracts_page(term=term, page=page, page_size=page_size, status=status)
        return result.records, result.raw_count

    def contracts_page(
        self,
        *,
        term: str,
        page: int,
        page_size: int,
        status: str = "todos",
    ) -> DiscoveryPage:
        result = self._ingestion.buscar_pagina_contratacoes(
            term,
            pagina=page,
            tamanho_pagina=page_size,
            status=status,
        )
        if not isinstance(result, dict):
            records, raw_count = result
            result = {"items": records, "raw_count": raw_count}
        projected, raw_count, _ = self._project_page_result(
            result, projector=self._edital_payload, source_type="edital",
        )
        rows = [
            self._payload_with_occurrence(
                payload, term=term,
                source_rank=(page - 1) * page_size + raw_position,
                status=status,
            )
            for payload, raw_position in projected
        ]
        return DiscoveryPage(rows, raw_count, raw_count, self._expansion_continuation(result, raw_count))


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
        result = self.atas_page(term=term, page=page, page_size=page_size, only_current=only_current)
        return result.records, result.raw_count, result.filtered_count

    def atas_page(
        self,
        *,
        term: str,
        page: int,
        page_size: int,
        only_current: bool,
    ) -> DiscoveryPage:
        result = self._ingestion.buscar_pagina_atas_rp(
            palavra_chave=term,
            pagina=page,
            tamanho_pagina=page_size,
            somente_vigentes=only_current,
        )
        if not isinstance(result, dict):
            records, raw_count, filtered_count = result
            result = {"items": records, "raw_count": raw_count, "filtered_count": filtered_count}
        projected, raw_count, _ = self._project_page_result(
            result, projector=self._ata_payload, source_type="ata",
        )
        filtered_count = int(result.get("filtered_count", len(result.get("items", []))))
        rows = [
            self._payload_with_occurrence(
                payload, term=term,
                source_rank=(page - 1) * int(result.get("page_size", page_size)) + raw_position,
                status="vigentes" if only_current else "todos",
            )
            for payload, raw_position in projected
        ]
        return DiscoveryPage(rows, raw_count, filtered_count, self._expansion_continuation(result, raw_count))

    @staticmethod
    def _expansion_continuation(result: dict[str, Any], raw_count: int) -> bool | None:
        """A short nonempty page without a provider total has unknown coverage."""
        has_more = result.get("has_more")
        if has_more is False and result.get("total") is None and raw_count:
            return None
        return has_more


    @staticmethod
    def _record_occurrence(
        raw_by_identity: dict[str, dict[str, Any]],
        payload: dict[str, Any],
        *,
        term: str,
        source_rank: int,
    ) -> None:
        identity = payload.get("numero_controle_pncp")
        source_type = payload.get("source_type")
        source_entity_id = payload.get("source_entity_id")
        if not identity or not source_type or not source_entity_id:
            return

        source_payload = payload.get("_source_payload")
        if not isinstance(source_payload, dict):
            source_payload = {
                key: value
                for key, value in payload.items()
                if key not in {"discovery_occurrences", "_source_payload"}
            }
        occurrence = {
            "source_type": source_type,
            "source_entity_id": source_entity_id,
            "query_text": term,
            "source_rank": source_rank,
            "criteria": {
                "document_type": source_type,
                "status": "vigentes" if source_type == "ata" else "todos",
            },
            "source_payload": source_payload,
        }
        existing = raw_by_identity.get(identity)
        if existing is None:
            candidate = dict(payload)
            candidate.pop("_source_payload", None)
            candidate["discovery_occurrences"] = [occurrence]
            raw_by_identity[identity] = candidate
            return

        occurrence_key = (
            source_type,
            source_entity_id,
            term,
        )
        known_keys = {
            (
                row.get("source_type"),
                row.get("source_entity_id"),
                row.get("query_text"),
            )
            for row in existing.get("discovery_occurrences", [])
        }
        if occurrence_key not in known_keys:
            existing.setdefault("discovery_occurrences", []).append(occurrence)

        # The edital hit is the best lightweight projection of the canonical
        # contratação. Keep accumulated provenance while preferring its fields.
        if source_type == "edital" and existing.get("source_type") != "edital":
            occurrences = existing["discovery_occurrences"]
            existing.update(payload)
            existing.pop("_source_payload", None)
            existing["discovery_occurrences"] = occurrences

    def _payload_with_occurrence(
        self,
        payload: dict[str, Any],
        *,
        term: str,
        source_rank: int,
        status: str,
    ) -> dict[str, Any]:
        by_identity: dict[str, dict[str, Any]] = {}
        self._record_occurrence(
            by_identity,
            payload,
            term=term,
            source_rank=source_rank,
        )
        candidate = by_identity[payload["numero_controle_pncp"]]
        candidate["discovery_occurrences"][0]["criteria"]["status"] = status
        return candidate

    def _search_page(
        self,
        *,
        source_type: str,
        term: str,
        page: int,
        page_size: int,
    ) -> tuple[list[tuple[dict[str, Any], int]], int, bool]:
        if source_type == "edital":
            page_fetcher = self._page_fetcher(
                page_method="buscar_pagina_contratacoes",
                legacy_method="buscar_lista_contratacoes",
            )
            if page_fetcher is not None:
                result = page_fetcher(
                    termo_busca=term,
                    pagina=page,
                    tamanho_pagina=page_size,
                )
                return self._project_page_result(
                    result,
                    projector=self._edital_payload,
                    source_type="edital",
                )
            results = self.search_contracts(
                term=term,
                max_results=page_size,
                page=page,
                page_size=page_size,
            )
        else:
            page_fetcher = self._page_fetcher(
                page_method="buscar_pagina_atas_rp",
                legacy_method="buscar_atas_rp",
            )
            if page_fetcher is not None:
                result = page_fetcher(
                    palavra_chave=term,
                    pagina=page,
                    tamanho_pagina=page_size,
                )
                return self._project_page_result(
                    result,
                    projector=self._ata_payload,
                    source_type="ata",
                )
            results = self.search_atas(
                term=term,
                max_results=page_size,
                page=page,
            )
        return (
            [(payload, position) for position, payload in enumerate(results, start=1)],
            len(results),
            len(results) >= page_size,
        )

    @staticmethod
    def _project_page_result(
        result: dict[str, Any],
        *,
        projector: Callable[[Any], dict[str, Any]],
        source_type: str,
    ) -> tuple[list[tuple[dict[str, Any], int]], int, bool]:
        """Normalize one PNCP search page while preserving raw hit positions."""
        items = result.get("items", [])
        positions = result.get("item_positions")
        if not isinstance(positions, list) or len(positions) != len(items):
            positions = list(range(1, len(items) + 1))
        parsed: list[tuple[dict[str, Any], int]] = []
        for item, raw_position in zip(items, positions):
            try:
                parsed.append((projector(item), int(raw_position)))
            except Exception as exc:
                logger.warning(
                    "Discarding %s discovery hit at raw position %s: %s",
                    source_type,
                    raw_position,
                    exc,
                )
        return (
            parsed,
            int(result.get("raw_count", len(items))),
            bool(result.get("has_more")),
        )

    def _page_fetcher(self, *, page_method: str, legacy_method: str):
        """Prefer page metadata without bypassing an explicitly overridden seam."""
        fetcher = getattr(self._ingestion, page_method, None)
        if fetcher is None:
            return None

        instance_overrides = vars(self._ingestion)
        if page_method in instance_overrides:
            return fetcher
        if legacy_method in instance_overrides:
            return None

        ingestion_type = type(self._ingestion)
        page_impl = getattr(ingestion_type, page_method, None)
        legacy_impl = getattr(ingestion_type, legacy_method, None)
        standard_page = getattr(IngestionService, page_method, None)
        standard_legacy = getattr(IngestionService, legacy_method, None)
        if page_impl is not standard_page:
            return fetcher
        if legacy_impl is not standard_legacy:
            return None
        return fetcher

    def _search_source(
        self,
        raw_by_identity: dict[str, dict[str, Any]],
        *,
        source_type: str,
        terms: Sequence[str],
        source_budget: int,
    ) -> int:
        """Consume an independent, paginated hit budget for one PNCP source."""
        consumed = 0
        for term in terms:
            if consumed >= source_budget:
                break
            page = 1
            page_size = min(50, source_budget - consumed)
            while consumed < source_budget:
                results, raw_count, has_more = self._search_page(
                    source_type=source_type,
                    term=term,
                    page=page,
                    page_size=page_size,
                )
                remaining = source_budget - consumed
                consumed_from_page = min(max(raw_count, 0), remaining)
                page_rank_offset = (page - 1) * page_size
                for payload, raw_position in results:
                    if raw_position < 1 or raw_position > consumed_from_page:
                        continue
                    self._record_occurrence(
                        raw_by_identity,
                        payload,
                        term=term,
                        source_rank=page_rank_offset + raw_position,
                    )
                consumed += consumed_from_page
                if consumed >= source_budget or not has_more or raw_count <= 0:
                    break
                page += 1
        return consumed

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
        source_budget = max(
            0,
            min(int(max_results), self.MAX_RESULTS_PER_SOURCE),
        )
        consumed_by_source = {"edital": 0, "ata": 0}

        for source_type, enabled in (
            ("edital", tipo_busca in ("editais", "ambos")),
            ("ata", tipo_busca in ("atas", "ambos")),
        ):
            if not enabled:
                continue
            try:
                consumed_by_source[source_type] = self._search_source(
                    raw_by_identity,
                    source_type=source_type,
                    terms=search_terms,
                    source_budget=source_budget,
                )
            except Exception as exc:
                logger.error("Error searching PNCP source '%s': %s", source_type, exc)

        if not raw_by_identity:
            for keyword in self._fallback_keywords(fallback_source):
                remaining = source_budget - consumed_by_source["edital"]
                if remaining <= 0:
                    break
                try:
                    # Preserve the legacy fallback contract: keyword recovery
                    # searches contratação/editais only.
                    consumed_by_source["edital"] += self._search_source(
                        raw_by_identity,
                        source_type="edital",
                        terms=[keyword],
                        source_budget=remaining,
                    )
                    if raw_by_identity:
                        break
                except Exception as exc:
                    logger.error(
                        "Error in PNCP keyword fallback '%s': %s", keyword, exc
                    )

        return list(raw_by_identity.values())
