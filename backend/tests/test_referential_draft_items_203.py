"""Confirm editable item changes without rewriting prior Referential revisions."""
from copy import deepcopy

import pytest

from tests.test_referential_draft_confirmation_203 import (
    CRITERIA, ORIGINAL, _confirm, _get, _local_proposal, client,
)


ITEM = {
    "item_key": "water-original",
    "numero": "1.2",
    "descricao": "Água mineral, galão de 20 litros",
    "unidade": "galão",
    "quantidade": 10,
    "source_refs": [],
    "base_oficial": None,
    "incluir_na_pesquisa": True,
    "confirmacao_excepcional": False,
}
OTHER = {**ITEM, "item_key": "water-other", "numero": "2"}
BASE = {**CRITERIA, "entry_reference": {
    **CRITERIA["entry_reference"], "itens": [ITEM, OTHER],
}}
pytestmark = pytest.mark.parametrize("client", [BASE], indirect=True)


def _proposal(rows):
    result = deepcopy(BASE)
    result["entry_reference"]["itens"] = rows
    return result


def test_confirm_item_edit_preserves_identity_and_previous_rows(client):
    before = _get(client, "/referential-revisions")
    current = _get(client, "/entry-reference")
    edited = {**ITEM, "numero": "1.3", "descricao": "Água mineral sem gás, 20 litros",
              "unidade": "UN", "quantidade": 24, "incluir_na_pesquisa": False}
    proposal = _proposal([edited, OTHER])
    draft = _local_proposal(ORIGINAL, proposal)
    assert _get(client, "/entry-reference") == current

    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert len(history) == 2
    assert history[0] == before[0]
    assert history[1]["criterios"] == proposal
    assert _get(client, "/entry-reference")["entry_reference"]["itens"] == [edited, OTHER]

    assert _get(client, "/candidate/101/decisions")["state"]["analysis_lifecycle"] == "stale"


def test_confirm_manual_item_inclusion_preserves_existing_rows(client):
    before = _get(client, "/referential-revisions")
    added = {**ITEM, "item_key": "manual-new", "numero": "3", "descricao": "Copo de água 200 ml",
             "unidade": "copo", "quantidade": None}
    proposal = _proposal([ITEM, OTHER, added])
    draft = _local_proposal(ORIGINAL, proposal)
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert history[0] == before[0]
    assert len(history) == 2
    assert history[1]["criterios"] == proposal
    assert _get(client, "/entry-reference")["entry_reference"]["itens"] == [ITEM, OTHER, added]


def test_confirm_item_removal_preserves_historical_item(client):
    before = _get(client, "/referential-revisions")
    proposal = _proposal([OTHER])
    draft = _local_proposal(ORIGINAL, proposal)
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert len(history) == 2
    assert history[0] == before[0]
    assert history[0]["criterios"]["entry_reference"]["itens"] == [ITEM, OTHER]
    assert history[1]["criterios"] == proposal
    assert _get(client, "/entry-reference")["entry_reference"]["itens"] == [OTHER]


@pytest.mark.parametrize("change", [
    {"descricao": ""},
    {"numero": "1..2"},
    {"quantidade": -1},
    {"quantidade": True},
    {"unidade": None},
    {"incluir_na_pesquisa": "false"},
    {"source_refs": ["not-authorized"]},
    {"base_oficial": {"sistema": "SINAPI", "codigo": "123", "source_ref": "foreign"}},
    {"confirmacao_excepcional": True},
])
def test_rejected_item_edit_preserves_confirmed_history(client, change):
    before = _get(client, "/referential-revisions")
    current = _get(client, "/entry-reference")
    draft = _local_proposal(ORIGINAL, _proposal([{**ITEM, **change}, OTHER]))
    response = _confirm(client, draft)
    assert response.status_code == 422, response.text

    assert _get(client, "/referential-revisions") == before
    assert _get(client, "/entry-reference") == current


@pytest.mark.parametrize("row", [
    {**ITEM, "descricao": "Identidade duplicada"},
    {**ITEM, "item_key": "manual-invalid", "source_refs": ["not-authorized"]},
    {**ITEM, "item_key": "manual-invalid", "base_oficial": {
        "sistema": "SINAPI", "codigo": "123", "source_ref": "foreign"},
     "incluir_na_pesquisa": False},
])
def test_invalid_item_inclusion_cannot_change_confirmed_base(client, row):
    before = _get(client, "/referential-revisions")
    current = _get(client, "/entry-reference")
    draft = _local_proposal(ORIGINAL, _proposal([ITEM, OTHER, row]))
    response = _confirm(client, draft)
    assert response.status_code == 422, response.text

    assert _get(client, "/referential-revisions") == before
    assert _get(client, "/entry-reference") == current


def test_confirm_equivalent_item_quantity_does_not_create_successor(client):
    before = _get(client, "/referential-revisions")
    current = _get(client, "/entry-reference")
    decisions = _get(client, "/candidate/101/decisions")
    draft = _local_proposal(ORIGINAL, _proposal([{**ITEM, "quantidade": 10.0}, OTHER]))
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-1", "changed": False}
    assert _get(client, "/referential-revisions") == before
    assert _get(client, "/entry-reference") == current
    assert _get(client, "/candidate/101/decisions") == decisions



def test_confirm_item_reordering_preserves_identity_and_historical_order(client):
    before = _get(client, "/referential-revisions")
    draft = _local_proposal(ORIGINAL, _proposal([OTHER, ITEM]))
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert history[0] == before[0]
    assert history[0]["criterios"]["entry_reference"]["itens"] == [ITEM, OTHER]
    assert _get(client, "/entry-reference")["entry_reference"]["itens"] == [OTHER, ITEM]
