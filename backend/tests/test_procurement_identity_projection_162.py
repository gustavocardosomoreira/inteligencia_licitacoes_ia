from app.procurement import ProcurementIdentityProjection


def test_procurement_identity_projection_owns_parent_validation_and_pncp_links():
    projection = ProcurementIdentityProjection()
    parent = "00394411000109-1-000041/2026"
    other_parent = "00394411000109-1-000099/2026"
    ata_id = f"{parent}-000007"

    assert projection.metadata_matches_parent(
        parent,
        {"numeroControlePNCP": parent},
    ) is True
    assert projection.metadata_matches_parent(parent, {}) is False
    assert projection.metadata_matches_parent(
        parent,
        {"numeroControlePNCP": other_parent},
    ) is False

    assert projection.ata_identity(
        {"numeroControlePNCPAta": ata_id}
    ) == ata_id
    assert projection.ata_belongs_to_parent(
        ata_id,
        parent,
        {"numeroControlePncpCompra": parent},
    ) is True
    assert projection.ata_belongs_to_parent(ata_id, parent) is True
    assert projection.ata_belongs_to_parent(ata_id, other_parent) is False

    assert projection.edital_url(parent) == (
        "https://pncp.gov.br/app/editais/00394411000109/2026/41"
    )
    assert projection.ata_url(ata_id) == (
        "https://pncp.gov.br/atas/00394411000109/2026/41/7"
    )
