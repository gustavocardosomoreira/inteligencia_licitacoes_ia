"""The public confirmation command consumes an ephemeral client proposal."""
from tests.test_referential_draft_confirmation_203 import CRITERIA, PROPOSED, ROOT, _get, client


def test_confirm_proposal_without_persisting_draft(client):
    before = _get(client, "/referential-revisions")
    response = client.post(ROOT + "/referential-revisions/confirm", json={
        "base_revision": "rev-1", "command_id": "direct-confirm",
        "descricao_necessidade": PROPOSED, "criterios": {**CRITERIA, "objeto": PROPOSED},
    })
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert history[:1] == before
    assert len(history) == 2
    assert history[1]["descricao_necessidade"] == PROPOSED


def test_confirmation_replay_after_later_revision_returns_original_result(client):
    first = {"base_revision": "rev-1", "command_id": "first", "descricao_necessidade": PROPOSED,
             "criterios": {**CRITERIA, "objeto": PROPOSED}}
    path = ROOT + "/referential-revisions/confirm"
    assert client.post(path, json=first).json() == {"revision_id": "rev-2", "changed": True}
    second = {**first, "base_revision": "rev-2", "command_id": "second",
              "descricao_necessidade": "Aquisição de água em galões",
              "criterios": {**CRITERIA, "objeto": "Aquisição de água em galões"}}
    assert client.post(path, json=second).json() == {"revision_id": "rev-3", "changed": True}
    history = _get(client, "/referential-revisions")
    assert client.post(path, json=first).json() == {"revision_id": "rev-2", "changed": True}
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/referential-edit")["base_revision"] == "rev-3"


def test_invalid_description_does_not_change_confirmed_referential(client):
    before = _get(client, "/referential-revisions")
    response = client.post(ROOT + "/referential-revisions/confirm", json={
        "base_revision": "rev-1", "command_id": "invalid", "descricao_necessidade": "  ",
        "criterios": {**CRITERIA, "objeto": ""},
    })
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-revisions") == before
