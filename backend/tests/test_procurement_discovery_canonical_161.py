from types import SimpleNamespace

from app.procurement.discovery import ProcurementDiscovery


PARENT = "00394411000109-1-000042/2026"
ATA = f"{PARENT}-000001"


class SamePurchaseIngestion:
    def buscar_lista_contratacoes(self, **_kwargs):
        return [
            SimpleNamespace(
                numero_controle_pncp=PARENT,
                title="Edital 42/2026",
                description="Aquisição de equipamentos",
                valorTotalEstimado=100,
                valorTotalHomologado=90,
                sigiloso=False,
                orgao_nome="Órgão",
                uf="DF",
                data_publicacao_pncp="2026-01-01",
                data_encerramento_proposta=None,
                existe_resultado=True,
                situacao="encerrada",
            )
        ]

    def buscar_atas_rp(self, **_kwargs):
        return [
            SimpleNamespace(
                numero_controle_pncp_ata=ATA,
                numero_controle_pncp_compra=PARENT,
                sequencial_compra=42,
                sequencial_ata=1,
                numero_ata="1/2026",
                objeto="Registro de preços de equipamentos",
                valor_estimado=100,
                valor_homologado=90,
                orgao_nome="Órgão",
                uf="DF",
                municipio="Brasília",
                permite_adesao=True,
                situacao="vigente",
                data_publicacao_pncp="2026-02-01",
                data_atualizacao="2026-02-03T12:00:00Z",
            )
        ]


def test_edital_and_ata_converge_to_one_candidate_with_both_occurrences():
    discovered = ProcurementDiscovery(SamePurchaseIngestion()).discover(
        search_terms=["equipamentos"],
        fallback_source="equipamentos",
        max_results=200,
        tipo_busca="ambos",
    )

    assert len(discovered) == 1
    candidate = discovered[0]
    assert candidate["numero_controle_pncp"] == PARENT
    assert candidate["title"] == "Edital 42/2026"
    assert [
        (row["source_type"], row["source_entity_id"], row["query_text"])
        for row in candidate["discovery_occurrences"]
    ] == [
        ("edital", PARENT, "equipamentos"),
        ("ata", ATA, "equipamentos"),
    ]
    assert [row["source_rank"] for row in candidate["discovery_occurrences"]] == [
        1,
        1,
    ]
    assert candidate["discovery_occurrences"][1]["criteria"] == {
        "document_type": "ata",
        "status": "vigentes",
    }


def test_ata_only_discovery_keeps_safe_ata_snapshot_without_promoting_ata_values_to_parent():
    discovered = ProcurementDiscovery(SamePurchaseIngestion()).discover(
        search_terms=["equipamentos"],
        fallback_source="equipamentos",
        max_results=200,
        tipo_busca="atas",
    )

    assert len(discovered) == 1
    parent = discovered[0]
    assert parent["numero_controle_pncp"] == PARENT
    assert parent["title"] == f"Contratação {PARENT}"
    assert parent["description"] is None
    assert parent["valor_estimado"] is None
    assert parent["valor_homologado"] is None
    assert parent["orgao_nome"] is None
    assert parent["uf"] is None
    assert parent["permite_adesao"] is None
    assert parent["tem_resultado"] is False

    occurrence = parent["discovery_occurrences"][0]
    assert occurrence["source_payload"] == {
        "numero_ata": "1/2026",
        "ata_pncp_id": ATA,
        "data_atualizacao": "2026-02-03T12:00:00Z",
        "orgao_nome": "Órgão",
        "local": "Brasília/DF",
        "permite_adesao": True,
        "objeto": "Registro de preços de equipamentos",
    }


class IndependentQuotaIngestion:
    def __init__(self):
        self.calls = []

    def buscar_lista_contratacoes(self, **kwargs):
        self.calls.append(("edital", kwargs))
        page = int(kwargs.get("pagina", 1))
        page_size = int(kwargs["tamanho_pagina"])
        start = (page - 1) * page_size + 1
        return [
            SimpleNamespace(
                numero_controle_pncp=f"00000000000191-1-{index:06d}/2026",
                title=f"Edital {index}",
                description="Objeto",
                valorTotalEstimado=None,
                valorTotalHomologado=None,
                orgao_nome="Órgão",
                uf="SP",
                data_publicacao_pncp="2026-01-01",
            )
            for index in range(start, start + page_size)
        ]

    def buscar_atas_rp(self, **kwargs):
        self.calls.append(("ata", kwargs))
        page = int(kwargs.get("pagina", 1))
        page_size = int(kwargs["tamanho_pagina"])
        start = (page - 1) * page_size + 1
        return [
            SimpleNamespace(
                numero_controle_pncp_ata=(
                    f"00000000000272-1-{index:06d}/2026-000001"
                ),
                numero_controle_pncp_compra=(
                    f"00000000000272-1-{index:06d}/2026"
                ),
                numero_ata=f"{index}/2026",
                objeto="Objeto",
                valor_estimado=None,
                valor_homologado=None,
                orgao_nome="Órgão",
                uf="SP",
                permite_adesao=None,
                situacao="vigente",
            )
            for index in range(start, start + page_size)
        ]


def test_discovery_applies_independent_per_source_quotas():
    ingestion = IndependentQuotaIngestion()
    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["objeto"],
        fallback_source="objeto",
        max_results=2,
        tipo_busca="ambos",
    )

    assert len(discovered) == 4
    assert [(source, call["tamanho_pagina"]) for source, call in ingestion.calls] == [
        ("edital", 2),
        ("ata", 2),
    ]


def test_discovery_caps_each_source_at_200_even_if_caller_requests_more():
    ingestion = IndependentQuotaIngestion()

    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["objeto"],
        fallback_source="objeto",
        max_results=400,
        tipo_busca="ambos",
    )

    assert len(discovered) == 400
    assert sum(
        call["tamanho_pagina"] for source, call in ingestion.calls if source == "edital"
    ) == 200
    assert sum(
        call["tamanho_pagina"] for source, call in ingestion.calls if source == "ata"
    ) == 200


def _edital(index: int, *, prefix: str = "00000000000353"):
    return SimpleNamespace(
        numero_controle_pncp=f"{prefix}-1-{index:06d}/2026",
        title=f"Edital {index}",
        description="Objeto",
        valorTotalEstimado=None,
        valorTotalHomologado=None,
        orgao_nome="Órgão",
        uf="SP",
        data_publicacao_pncp="2026-01-01",
    )


class StableNumberedPageIngestion:
    def __init__(self):
        self.calls = []

    def buscar_lista_contratacoes(self, **kwargs):
        page = int(kwargs.get("pagina", 1))
        page_size = int(kwargs["tamanho_pagina"])
        self.calls.append((page, page_size))
        start = (page - 1) * page_size + 1
        return [_edital(index) for index in range(start, start + page_size)]


def test_numbered_pages_keep_one_page_size_for_the_query():
    ingestion = StableNumberedPageIngestion()

    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["objeto"],
        fallback_source="objeto",
        max_results=120,
        tipo_busca="editais",
    )

    assert ingestion.calls == [(1, 50), (2, 50), (3, 50)]
    assert len(discovered) == 120


class PerQueryRankIngestion:
    def buscar_lista_contratacoes(self, **kwargs):
        term = kwargs["termo_busca"]
        index = 1 if term == "primeira" else 2
        return [_edital(index, prefix="00000000000434")]


def test_source_rank_restarts_for_each_query_term():
    discovered = ProcurementDiscovery(PerQueryRankIngestion()).discover(
        search_terms=["primeira", "segunda"],
        fallback_source="objeto",
        max_results=2,
        tipo_busca="editais",
    )

    occurrences = [
        candidate["discovery_occurrences"][0]
        for candidate in discovered
    ]
    assert [(row["query_text"], row["source_rank"]) for row in occurrences] == [
        ("primeira", 1),
        ("segunda", 1),
    ]


class FilteredPageMetadataIngestion:
    def __init__(self):
        self.page_calls = []

    def buscar_atas_rp(self, **kwargs):
        page = int(kwargs.get("pagina", 1))
        return [self._ata(page)]

    def buscar_pagina_atas_rp(self, **kwargs):
        page = int(kwargs.get("pagina", 1))
        page_size = int(kwargs["tamanho_pagina"])
        self.page_calls.append((page, page_size))
        return {
            "items": [self._ata(page)],
            "item_positions": [2],
            "page": page,
            "page_size": page_size,
            "raw_count": page_size,
            "total": page_size * 2,
            "has_more": page == 1,
        }

    @staticmethod
    def _ata(page: int):
        return SimpleNamespace(
            numero_controle_pncp_ata=(
                f"00000000000515-1-{page:06d}/2026-000001"
            ),
            numero_controle_pncp_compra=(
                f"00000000000515-1-{page:06d}/2026"
            ),
            numero_ata=f"{page}/2026",
            objeto="Objeto",
            valor_estimado=None,
            valor_homologado=None,
            orgao_nome="Órgão",
            uf="SP",
            permite_adesao=None,
            situacao="vigente",
        )


def test_raw_hit_quota_does_not_compensate_for_locally_filtered_results():
    ingestion = FilteredPageMetadataIngestion()

    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["objeto"],
        fallback_source="objeto",
        max_results=2,
        tipo_busca="atas",
    )

    assert ingestion.page_calls == [(1, 2)]
    assert len(discovered) == 1
    assert discovered[0]["discovery_occurrences"][0]["source_rank"] == 2


class ProjectionErrorPageIngestion:
    def __init__(self):
        self.calls = []

    def buscar_pagina_contratacoes(self, **kwargs):
        self.calls.append((kwargs["pagina"], kwargs["tamanho_pagina"]))
        return {
            "items": [SimpleNamespace(), _edital(77)],
            "item_positions": [1, 2],
            "page": kwargs["pagina"],
            "page_size": kwargs["tamanho_pagina"],
            "raw_count": 2,
            "total": 10,
            "has_more": True,
        }


def test_projection_error_preserves_raw_rank_and_still_consumes_quota():
    ingestion = ProjectionErrorPageIngestion()

    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["objeto"],
        fallback_source="objeto",
        max_results=2,
        tipo_busca="editais",
    )

    assert ingestion.calls == [(1, 2)]
    assert len(discovered) == 1
    occurrence = discovered[0]["discovery_occurrences"][0]
    assert occurrence["source_rank"] == 2
    assert occurrence["query_text"] == "objeto"


class ExhaustedFallbackQuotaIngestion:
    def __init__(self):
        self.calls = []

    def buscar_pagina_contratacoes(self, **kwargs):
        self.calls.append((kwargs["termo_busca"], kwargs["pagina"], kwargs["tamanho_pagina"]))
        return {
            "items": [SimpleNamespace(), SimpleNamespace()],
            "item_positions": [1, 2],
            "page": kwargs["pagina"],
            "page_size": kwargs["tamanho_pagina"],
            "raw_count": 2,
            "total": 2,
            "has_more": False,
        }


def test_keyword_fallback_does_not_reset_consumed_edital_quota():
    ingestion = ExhaustedFallbackQuotaIngestion()

    discovered = ProcurementDiscovery(ingestion).discover(
        search_terms=["expressao sem resultado projetavel"],
        fallback_source="computadores equipamentos",
        max_results=2,
        tipo_busca="editais",
    )

    assert discovered == []
    assert ingestion.calls == [("expressao sem resultado projetavel", 1, 2)]
