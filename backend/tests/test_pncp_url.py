from app.integrations.pncp import build_pncp_edital_url, parse_numero_controle_pncp


def test_parse_numero_controle_pncp():
    cnpj, ano, sequencial = parse_numero_controle_pncp("91553966000101-1-000052/2026")
    assert cnpj == "91553966000101"
    assert ano == 2026
    assert sequencial == 52


def test_build_pncp_edital_url():
    url = build_pncp_edital_url("91553966000101-1-000052/2026")
    assert url == "https://pncp.gov.br/app/editais/91553966000101/2026/52"

    url2 = build_pncp_edital_url("04629697000115-1-000125/2025")
    assert url2 == "https://pncp.gov.br/app/editais/04629697000115/2025/125"

    assert build_pncp_edital_url(None) is None
