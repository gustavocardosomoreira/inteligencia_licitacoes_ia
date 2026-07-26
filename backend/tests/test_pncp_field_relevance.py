import pytest
from unittest.mock import MagicMock, patch
from app.integrations.pncp import (
    PNCPClient,
    analisar_posicao_match,
    avaliar_relevancia_campos_resultado,
    SEARCH_BASE_URL,
)


def test_analisar_posicao_match_categories():
    """Testa a categorização de correspondência de termos nos campos de um item."""
    # Both Title and Description
    item_both = {
        "title": "Aviso de Licitação para aquisição de Notebook Dell",
        "description": "Especificação técnica de Notebook para uso escolar"
    }
    assert analisar_posicao_match(item_both, "notebook") == "BOTH_TITLE_DESC"

    # Title Only
    item_title = {
        "title": "Aquisição de Pavimentação Asfáltica",
        "description": "Contratação de empresa especializada em recapeamento"
    }
    assert analisar_posicao_match(item_title, "pavimentação") == "TITLE"

    # Description Only
    item_desc = {
        "title": "Edital de Licitação nº 10/2026",
        "description": "Fornecimento de merenda escolar e suprimentos"
    }
    assert analisar_posicao_match(item_desc, "merenda") == "DESCRIPTION"

    # Annex Only (Term not in title nor description)
    item_annex = {
        "title": "Edital de Licitação nº 45/2026",
        "description": "Serviços gerais de apoio administrativo"
    }
    assert analisar_posicao_match(item_annex, "microcomputador") == "ANNEX_ONLY"

    # Invalid / Empty inputs
    assert analisar_posicao_match({}, "notebook") == "NO_MATCH"
    assert analisar_posicao_match(item_both, "") == "NO_MATCH"


def test_avaliar_relevancia_campos_resultado_stats():
    """Testa a agregação de estatísticas de relevância sobre um lote de resultados."""
    items = [
        {"title": "Notebook Dell", "description": "Notebook i7 16GB"},              # BOTH (Rank 1)
        {"title": "Compra de Notebook", "description": "Computadores portáteis"},   # TITLE (Rank 2)
        {"title": "Edital 01/2026", "description": "Suporte a Notebook corporativo"}, # DESC (Rank 3)
        {"title": "Edital 02/2026", "description": "Serviços de Tecnologia"},      # ANNEX_ONLY (Rank 4)
        {"title": "Edital 03/2026", "description": "Locação de Infraestrutura"},    # ANNEX_ONLY (Rank 5)
    ]

    stats = avaliar_relevancia_campos_resultado(items, "notebook")

    assert stats["total"] == 5
    assert stats["both_title_desc_matches"] == 1
    assert stats["title_matches"] == 1
    assert stats["description_matches"] == 1
    assert stats["annex_only_matches"] == 2
    assert stats["pct_title_or_desc"] == 60.0
    assert stats["pct_annex_only"] == 40.0
    # Ranks: Title/Desc = (1 + 2 + 3) / 3 = 2.0; Annex = (4 + 5) / 2 = 4.5
    assert stats["avg_rank_title_desc"] == 2.0
    assert stats["avg_rank_annex_only"] == 4.5


def test_pncp_client_defaults_to_relevancia_sorting():
    """Garante que buscar_contratacoes_por_texto envia ordenacao='relevancia' por padrão."""
    client = PNCPClient()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"items": [], "total": 0}

    with patch.object(client, "_request_with_retry", return_value=mock_response) as mock_req:
        client.buscar_contratacoes_por_texto("pavimentação")

        mock_req.assert_called_once()
        params = mock_req.call_args[1]["params"]
        assert params["q"] == "pavimentação"
        assert params["ordenacao"] == "relevancia"


def test_pncp_client_custom_sorting():
    """Garante que o parâmetro ordenacao pode ser customizado para '-data'."""
    client = PNCPClient()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"items": [], "total": 0}

    with patch.object(client, "_request_with_retry", return_value=mock_response) as mock_req:
        client.buscar_contratacoes_por_texto("notebook", ordenacao="-data")

        params = mock_req.call_args[1]["params"]
        assert params["ordenacao"] == "-data"


@pytest.mark.integration
def test_live_pncp_field_relevance_benchmark():
    """
    Teste de integração real com a API do PNCP para avaliar o peso de relevância
    entre Título/Descrição vs Arquivos Anexos.
    """
    client = PNCPClient()
    termo = "notebook"
    res = client.buscar_contratacoes_por_texto(termo, ordenacao="relevancia", tamanho_pagina=20)
    
    # Se a API ao vivo estiver inacessível ou sem retorno, pula suavemente
    if "error" in res or not res.get("items"):
        pytest.skip(f"API do PNCP indisponível para benchmark ao vivo: {res.get('error')}")

    items = res["items"]
    stats = avaliar_relevancia_campos_resultado(items, termo)

    # Asserções empíricas do benchmark PNCP:
    # Quando ordenado por relevância, a maioria dos primeiros resultados deve ter match no Título/Descrição.
    assert stats["total"] > 0
    assert stats["pct_title_or_desc"] >= 50.0, (
        f"Esperado que >= 50% dos resultados ordenados por relevância tenham o termo '{termo}' "
        f"no Título/Descrição. Obtido: {stats['pct_title_or_desc']}% (stats: {stats})"
    )
