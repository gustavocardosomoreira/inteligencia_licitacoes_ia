"""Legacy Workspace mutation routes must not bypass explicit confirmation (#203)."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from tests.test_referential_drafts_203 import _make_app, _seed_confirmed_workspace


ORIGINAL = "Aquisição de água mineral"
PROPOSAL = "Aquisição de água mineral sem gás"
ROOT = "/api/workspace/ws-legacy"
DRIFT = "/api/workspace/ws-drift"
INITIAL = "/api/workspace/ws-initial"


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    sessions = sessionmaker(bind=engine)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            original = json.dumps({"objeto": ORIGINAL})
            _seed_confirmed_workspace(db, "ws-legacy", ORIGINAL, original)
            _seed_confirmed_workspace(db, "ws-drift", ORIGINAL, original)
            # Simulate an existing pending edit from the old PATCH contract,
            # including a historical snapshot without an explicit active pointer.
            drift = db.get(Workspace, "ws-drift")
            drift.criterios_json = json.dumps({"objeto": "Edição legada pendente"})
            drift.active_referential_revision = None
            db.add(Workspace(id="ws-initial", descricao_necessidade=ORIGINAL,
                             criterios_json=original))
            db.commit()
        with TestClient(_make_app(sessions)) as http:
            yield http
    finally:
        engine.dispose()


def _read(client, root, suffix):
    response = client.get(root + suffix)
    assert response.status_code == 200, response.text
    return response.json()


def _proposal():
    return {"base_revision": "rev-1", "descricao_necessidade": PROPOSAL, "criterios": {"objeto": PROPOSAL}}


def test_legacy_criteria_update_cannot_bypass_formal_draft(client):
    history = _read(client, ROOT, "/referential-revisions")
    draft = _proposal()
    response = client.patch(ROOT + "/criteria", json={"criterios": {"objeto": "Edição direta"}})
    assert response.status_code == 409, response.text
    assert response.json() == {"detail": {"code": "formal_draft_required"}}
    assert _read(client, ROOT, "/referential-revisions") == history
    assert _read(client, ROOT, "/referential-edit")["projection_conflict"] is False

    # The legitimate proposal remains confirmable: the rejected PATCH did not
    # mutate the Workspace projection behind its immutable revision.
    confirmed = client.post(ROOT + "/referential-revisions/confirm", json={
        **draft, "command_id": "after-legacy-patch",
    })
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json() == {"revision_id": "rev-2", "changed": True}


def test_legacy_successor_cannot_activate_preexisting_unconfirmed_snapshot(client):
    history = _read(client, DRIFT, "/referential-revisions")
    pending = _read(client, DRIFT, "/referential-edit")
    response = client.post(DRIFT + "/referential-revisions/confirm-successor")
    assert response.status_code == 409, response.text
    assert response.json() == {"detail": {"code": "formal_draft_required"}}
    assert _read(client, DRIFT, "/referential-revisions") == history
    assert _read(client, DRIFT, "/referential-edit") == pending


def test_legacy_candidate_revision_cannot_activate_preexisting_unconfirmed_snapshot(client):
    history = _read(client, DRIFT, "/referential-revisions")
    pending = _read(client, DRIFT, "/referential-edit")
    decisions = _read(client, DRIFT, "/candidate-decisions")
    response = client.post(DRIFT + "/candidate-decisions/referential-revision", json={
        "referential_revision": "rev-2",
    })
    assert response.status_code == 409, response.text
    assert response.json() == {"detail": {"code": "formal_draft_required"}}
    assert _read(client, DRIFT, "/referential-revisions") == history
    assert _read(client, DRIFT, "/referential-edit") == pending
    assert _read(client, DRIFT, "/candidate-decisions") == decisions


def test_legacy_initial_revision_remains_available_before_confirmation(client):
    assert _read(client, INITIAL, "/referential-revisions") == []
    criteria = {"objeto": "Preparação inicial"}
    edited = client.patch(INITIAL + "/criteria", json={"criterios": criteria})
    assert edited.status_code == 200, edited.text
    assert json.loads(edited.json()["criterios_json"]) == criteria
    initial = client.post(INITIAL + "/candidate-decisions/referential-revision", json={
        "referential_revision": "rev-1",
    })
    assert initial.status_code == 200, initial.text
    history = _read(client, INITIAL, "/referential-revisions")
    assert len(history) == 1
    assert history[0]["revision_id"] == "rev-1"
    assert history[0]["criterios"] == criteria
    replay = client.post(INITIAL + "/candidate-decisions/referential-revision", json={
        "referential_revision": "rev-1",
    })
    assert replay.status_code == 200, replay.text
    assert _read(client, INITIAL, "/referential-revisions") == history


def test_analysis_criteria_remain_independent_of_formal_draft(client):
    history = _read(client, ROOT, "/referential-revisions")
    draft = _proposal()
    saved = client.put(ROOT + "/analysis-criteria", json={
        "text": "Conferir equivalência técnica.", "expected_version": 0,
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1
    assert saved.json()["referential_revision"] == "rev-1"
    assert saved.json()["text"] == "Conferir equivalência técnica."
    assert _read(client, ROOT, "/analysis-criteria") == saved.json()
    assert _read(client, ROOT, "/referential-revisions") == history
    assert _read(client, ROOT, "/referential-edit")["projection_conflict"] is False


def test_legacy_patch_rejects_confirmed_revision_with_missing_active_pointer(client):
    history = _read(client, DRIFT, "/referential-revisions")
    response = client.patch(DRIFT + "/criteria", json={"criterios": {"objeto": "Edição direta"}})
    assert response.status_code == 409, response.text
    assert response.json() == {"detail": {"code": "formal_draft_required"}}
    assert _read(client, DRIFT, "/referential-revisions") == history


def test_projection_conflict_cannot_be_resolved_by_confirmation(client):
    history = _read(client, DRIFT, "/referential-revisions")
    path = DRIFT + "/referential-revisions/confirm"
    # The formerly valid recovery command is no longer part of this API.
    recovery = {"base_revision": "rev-1", "command_id": "obsolete-recovery",
                "descricao_necessidade": "Edição legada pendente",
                "criterios": {"objeto": "Edição legada pendente"},
                "expected_legacy_fingerprint": "60d907df4b6d3340fe5ba3739bc7e1ec4d74c336af450ae45e49d7dfe1fc9ba2"}
    obsolete = client.post(path, json=recovery)
    assert obsolete.status_code == 422, obsolete.text
    base = _read(client, DRIFT, "/referential-edit")
    assert base == {"base_revision": "rev-1", "descricao_necessidade": ORIGINAL,
                    "criterios": {"objeto": ORIGINAL}, "projection_conflict": True}
    for proposal in ({**_proposal(), "command_id": "changed"},
                     {"base_revision": "rev-1", "command_id": "noop",
                      "descricao_necessidade": ORIGINAL, "criterios": {"objeto": ORIGINAL}}):
        rejected = client.post(path, json=proposal)
        assert rejected.status_code == 409, rejected.text
        assert rejected.json() == {"detail": {"code": "workspace_snapshot_changed"}}
        assert _read(client, DRIFT, "/referential-edit") == base
        assert _read(client, DRIFT, "/referential-revisions") == history


def test_projection_change_after_edit_context_is_not_overwritten(client, tmp_path):
    base = _read(client, ROOT, "/referential-edit")
    history = _read(client, ROOT, "/referential-revisions")
    assert base["projection_conflict"] is False
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    try:
        with sessionmaker(bind=engine)() as db:
            db.get(Workspace, "ws-legacy").criterios_json = json.dumps({"objeto": "Alteração concorrente"})
            db.commit()
    finally:
        engine.dispose()
    rejected = client.post(ROOT + "/referential-revisions/confirm", json={**_proposal(), "command_id": "late-drift"})
    assert rejected.status_code == 409, rejected.text
    assert rejected.json() == {"detail": {"code": "workspace_snapshot_changed"}}
    assert _read(client, ROOT, "/referential-edit")["projection_conflict"] is True
    assert _read(client, ROOT, "/referential-revisions") == history

def test_retired_successor_transport_preserves_scope_and_public_errors(client):
    from app.api.execution_dependencies import get_authorization_policy
    from app.workspace_core import AuthorizationDenied

    suffix = "/referential-revisions/confirm-successor"
    assert client.post("/api/workspace/missing" + suffix).status_code == 404
    initial = client.post(INITIAL + suffix)
    assert initial.status_code == 422
    assert initial.json() == {"detail": "Referencial ainda não possui revisão ativa"}
    history = _read(client, ROOT, "/referential-revisions")
    response = client.post(ROOT + suffix)
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "formal_draft_required"}}

    class DenyConfirmation:
        def authorize(self, context, *, action, workspace_id=None, **scope):
            assert context.workspace_id == workspace_id == "ws-legacy"
            if action == "workspace.referential.confirm":
                raise AuthorizationDenied("Confirmação não autorizada")

    client.app.dependency_overrides[get_authorization_policy] = lambda: DenyConfirmation()
    denied = client.post(ROOT + suffix)
    assert denied.status_code == 403
    client.app.dependency_overrides.pop(get_authorization_policy)
    assert _read(client, ROOT, "/referential-revisions") == history
