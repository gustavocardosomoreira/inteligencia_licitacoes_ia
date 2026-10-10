from app.integrations.pncp import (
    build_pncp_ata_url,
    build_pncp_edital_url,
    canonicalizar_numero_controle_compra,
    parse_numero_controle_ata_pncp,
    parse_numero_controle_pncp,
)


def test_parse_numero_controle_pncp():
    cnpj, ano, sequencial = parse_numero_controle_pncp("91553966000101-1-000052/2026")
    assert cnpj == "91553966000101"
    assert ano == 2026
    assert sequencial == 52


def test_parse_numero_controle_pncp_uses_parent_purchase_for_ata_identity():
    ata_id = "00394411000109-1-000042/2026-000017"

    assert parse_numero_controle_pncp(ata_id) == ("00394411000109", 2026, 42)
    assert parse_numero_controle_ata_pncp(ata_id) == (
        "00394411000109",
        2026,
        42,
        17,
    )
    assert canonicalizar_numero_controle_compra(ata_id) == (
        "00394411000109-1-000042/2026"
    )


def test_parse_numero_controle_ata_rejects_purchase_without_ata_suffix():
    assert parse_numero_controle_ata_pncp("00394411000109-1-000042/2026") == (
        None,
        None,
        None,
        None,
    )


def test_build_pncp_edital_url():
    url = build_pncp_edital_url("91553966000101-1-000052/2026")
    assert url == "https://pncp.gov.br/app/editais/91553966000101/2026/52"

    url2 = build_pncp_edital_url("04629697000115-1-000125/2025")
    assert url2 == "https://pncp.gov.br/app/editais/04629697000115/2025/125"

    assert build_pncp_edital_url(None) is None


def test_build_pncp_ata_url_uses_current_portal_route():
    assert build_pncp_ata_url("00394411000109-1-000042/2026-000017") == (
        "https://pncp.gov.br/atas/00394411000109/2026/42/17"
    )
    assert build_pncp_ata_url("00394411000109-1-000042/2026") is None
