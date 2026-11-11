from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.entry_preparation.proposal import (
    EntryProposalValidationError,
    validate_entry_proposal,
)


def _proposal():
    return {
        "schema_version": 1,
        "modo_operacao": "pesquisa_precos",
        "titulo_workspace": "Banco",
        "objeto": "Aquisição de banco estofado.",
        "fontes": ["source-a", "source-b"],
        "itens": [{
            "item_key": "banco-1",
            "numero": "1",
            "descricao": "Banco com revestimento em corano.",
            "unidade": "UN",
            "quantidade": 1,
            "source_refs": ["source-a", "source-b"],
            "base_oficial": {
                "sistema": "SINAPI", "codigo": "123", "source_ref": "source-a",
            },
            "incluir_na_pesquisa": False,
        }],
        "termos_busca": ["banco estofado"],
    }


@pytest.mark.parametrize("field", [
    "fontes.1", "itens.0.source_refs.1", "itens.0.base_oficial.source_ref",
])
def test_unknown_source_reports_exact_location_and_valid_ids_without_mutating_proposal(field):
    preparation = SimpleNamespace(mode="pesquisa_precos", sources=[
        SimpleNamespace(source_id=source_id, warning=None, state="ready")
        for source_id in ("source-a", "source-b")
    ])
    payload = _proposal()
    if field == "fontes.1":
        payload["fontes"][1] = "42_2025.pdf"
    elif field == "itens.0.source_refs.1":
        payload["itens"][0]["source_refs"][1] = "42_2025.pdf"
    else:
        payload["itens"][0]["base_oficial"]["source_ref"] = "42_2025.pdf"
    original = deepcopy(payload)

    with pytest.raises(EntryProposalValidationError) as caught:
        validate_entry_proposal(preparation, payload)

    assert caught.value.field_errors == [{
        "field": field,
        "message": "source_ref desconhecido: 42_2025.pdf; source_ids válidos: source-a, source-b",
    }]
    assert payload == original


def test_same_unknown_source_is_reported_at_every_location():
    preparation = SimpleNamespace(mode="pesquisa_precos", sources=[])
    payload = _proposal()
    payload["fontes"] = ["42_2025.pdf"]
    payload["itens"][0]["source_refs"] = ["42_2025.pdf"]
    payload["itens"][0]["base_oficial"]["source_ref"] = "42_2025.pdf"

    with pytest.raises(EntryProposalValidationError) as caught:
        validate_entry_proposal(preparation, payload)

    assert [error["field"] for error in caught.value.field_errors] == [
        "fontes.0", "itens.0.source_refs.0", "itens.0.base_oficial.source_ref",
    ]
    assert all("source_ids válidos: nenhum" in error["message"]
               for error in caught.value.field_errors)


def test_correcting_only_the_reference_preserves_the_description():
    preparation = SimpleNamespace(mode="pesquisa_precos", sources=[
        SimpleNamespace(source_id=source_id, warning=None, state="ready")
        for source_id in ("source-a", "source-b")
    ])
    payload = _proposal()
    payload["itens"][0]["source_refs"][1] = "42_2025.pdf"
    with pytest.raises(EntryProposalValidationError):
        validate_entry_proposal(preparation, payload)

    payload["itens"][0]["source_refs"][1] = "source-b"
    accepted = validate_entry_proposal(preparation, payload)

    assert accepted["itens"][0]["descricao"] == "Banco com revestimento em corano."
    assert accepted["itens"][0]["source_refs"] == ["source-a", "source-b"]
