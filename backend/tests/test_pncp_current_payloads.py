from unittest.mock import MagicMock, patch

from app.integrations.pncp import PNCPClient
from app.services.ingestion import _parse_ata_item, _parse_search_item


def test_parse_current_edital_search_payload_preserves_zero_and_false():
    parsed = _parse_search_item(
        {
            "numero_controle_pncp": "24779565000187-1-000025/2025",
            "modalidade_licitacao_id": 0,
            "modalidade_licitacao_nome": "Pregão - Eletrônico",
            "valor_total_estimado": 0,
            "valor_total_homologado": 0,
            "orgao_nome": "Órgão atual",
            "unidade_nome": "Unidade atual",
            "esfera_nome": "Federal",
            "municipio_nome": "Brasília",
            "uf": "DF",
            "title": "Aquisição atual",
            "data_publicacao_pncp": "2025-05-20T12:00:00",
            "data_atualizacao_pncp": "2025-05-21T13:00:00",
            "srp": True,
            "tem_resultado": False,
            "indicador_orcamento_sigiloso": False,
            "situacao_nome": "Divulgada no PNCP",
        }
    )

    assert parsed.modalidade_id == 0
    assert parsed.modalidade_nome == "Pregão - Eletrônico"
    assert parsed.municipio == "Brasília"
    assert parsed.data_atualizacao_pncp == "2025-05-21T13:00:00"
    assert parsed.srp is True
    assert parsed.valorTotalEstimado == 0
    assert parsed.valorTotalHomologado == 0
    assert parsed.existe_resultado is False
    assert parsed.sigiloso is False
    assert parsed.situacao == "Divulgada no PNCP"


def test_parse_current_ata_search_payload_exposes_parent_purchase():
    parsed = _parse_ata_item(
        {
            "numero_controle_pncp": "63025530000104-1-004720/2025-000001",
            "numero_sequencial": "1",
            "numero_sequencial_compra_ata": "4720",
            "orgao_cnpj": "63025530000104",
            "orgao_nome": "Órgão da ata",
            "modalidade_licitacao_nome": "Pregão - Eletrônico",
            "description": "Registro de preços de computadores",
            "data_assinatura": "2025-07-01",
            "data_atualizacao_pncp": "2025-07-03T09:00:00",
            "data_inicio_vigencia": "2025-07-02",
            "data_fim_vigencia": "2026-07-02",
            "permite_adesao": False,
            "cancelado": False,
        }
    )

    assert parsed.numero_controle_pncp_ata == (
        "63025530000104-1-004720/2025-000001"
    )
    assert parsed.numero_controle_pncp_compra == "63025530000104-1-004720/2025"
    assert parsed.sequencial_compra == 4720
    assert parsed.sequencial_ata == 1
    assert parsed.modalidade_nome == "Pregão - Eletrônico"
    assert parsed.data_atualizacao == "2025-07-03T09:00:00"
    assert parsed.permite_adesao is False
    assert parsed.cancelado is False


def test_parse_current_ata_rest_payload_aliases():
    parsed = _parse_ata_item(
        {
            "numeroControlePNCP": "00394411000109-1-000042/2026-000017",
            "numeroControlePncpCompra": "00394411000109-1-000042/2026",
            "sequencialCompra": 42,
            "sequencialAta": 17,
            "numeroAtaRegistroPreco": "17/2026",
            "objetoCompra": "Aquisição de equipamentos",
            "dataAssinatura": "2026-02-01",
            "dataVigenciaInicio": "2026-02-02",
            "dataVigenciaFim": "2027-02-02",
            "dataPublicacaoPncp": "2026-02-03T10:30:00",
            "dataAtualizacao": "2026-02-04T11:00:00",
            "possibilidadeAdesao": True,
            "cancelado": False,
            "orgaoEntidade": {
                "cnpj": "00394411000109",
                "razaoSocial": "PRESIDENCIA DA REPUBLICA",
            },
        }
    )

    assert parsed.numero_controle_pncp_compra == "00394411000109-1-000042/2026"
    assert parsed.objeto == "Aquisição de equipamentos"
    assert parsed.vigencia_inicio == "2026-02-02"
    assert parsed.vigencia_fim == "2027-02-02"
    assert parsed.data_publicacao_pncp_ata == "2026-02-03T10:30:00"
    assert parsed.data_atualizacao == "2026-02-04T11:00:00"
    assert parsed.permite_adesao is True
    assert parsed.data_publicacao_pncp == "2026-02-03T10:30:00"


def test_ata_search_preserves_raw_page_count_when_local_filter_shrinks_items():
    client = PNCPClient()
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "items": [
            {
                "numero_controle_pncp": "00394411000109-1-000001/2026-000001",
                "cancelado": False,
                "data_fim_vigencia": "2099-12-31",
            },
            {
                "numero_controle_pncp": "00394411000109-1-000002/2026-000001",
                "cancelado": True,
                "data_fim_vigencia": "2099-12-31",
            },
        ],
        "total": 4,
    }

    with patch.object(client, "_request_with_retry", return_value=response):
        result = client.search_atas_rp(
            palavra_chave="objeto",
            pagina=1,
            tamanho_pagina=2,
            somente_vigentes=True,
        )

    assert len(result["items"]) == 1
    assert result["raw_count"] == 2
    assert result["total"] == 4
    assert result["page_size"] == 2
