"""Legacy split descriptions can be reviewed as one field without rewriting history."""
from copy import deepcopy

import pytest

from tests.test_referential_draft_confirmation_203 import (
    ORIGINAL, _confirm, _get, _local_proposal, client,
)
from tests.test_referential_draft_items_203 import BASE, ITEM, OTHER


LEGACY = {**ITEM, "numero": 1, "descricao": "Água mineral", "especificacao": "Galão de 20 litros"}
LEGACY_BASE = {**BASE, "entry_reference": {**BASE["entry_reference"], "itens": [LEGACY, OTHER]}}
pytestmark = pytest.mark.parametrize("client", [LEGACY_BASE], indirect=True)


def _proposal(description):
    proposal = deepcopy(LEGACY_BASE)
    row = proposal["entry_reference"]["itens"][0]
    row.pop("especificacao")
    row.update(numero="1", descricao=description)
    return proposal


def test_confirm_legacy_item_edit_uses_one_complete_description(client):
    before = _get(client, "/referential-revisions")
    proposal = _proposal("Água mineral sem gás\n\nGalão de 20 litros")
    draft = _local_proposal(ORIGINAL, proposal)
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert history[0] == before[0]
    assert history[0]["criterios"]["entry_reference"]["itens"][0] == LEGACY
    assert history[1]["criterios"] == proposal
    assert _get(client, "/entry-reference")["entry_reference"]["itens"] == proposal["entry_reference"]["itens"]


def test_confirm_equivalent_legacy_description_does_not_create_successor(client):
    history = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    decisions = _get(client, "/candidate/101/decisions")
    draft = _local_proposal(ORIGINAL, _proposal("Água mineral\n\nGalão de 20 litros"))
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-1", "changed": False}
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/entry-reference") == reference
    assert _get(client, "/candidate/101/decisions") == decisions



def test_legacy_description_edit_cannot_change_protected_provenance(client):
    history = _get(client, "/referential-revisions")
    proposal = _proposal("Água mineral sem gás\n\nGalão de 20 litros")
    proposal["entry_reference"]["itens"][0]["source_refs"] = ["foreign"]
    draft = _local_proposal(ORIGINAL, proposal)
    response = _confirm(client, draft)
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-revisions") == history
