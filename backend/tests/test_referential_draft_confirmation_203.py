"""Explicit confirmation of a persisted Workspace referential draft (#203)."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.candidate_decision_models import CandidateDecisionState
from app.db.models import Base
from app.db.workspace_models import ResearchReferentialRevision, Workspace, WorkspaceCandidate
from tests.test_referential_drafts_203 import (
    _make_app,
    _seed_confirmed_workspace,
    _seed_entry_receipt,
)


ORIGINAL = "Aquisição de água mineral"
PROPOSED = "Aquisição de água mineral sem gás"
ROOT = "/api/workspace/ws-confirm"
CRITERIA = {
    "objeto": ORIGINAL,
    "sinonimos_tecnicos": ["água mineral"],
    "entry_reference": {
        "schema_version": 1,
        "itens": [],
        "fonte_ids": [],
        "source_hashes": {},
        "intencao_inicial": None,
    },
}


@pytest.fixture
def client(tmp_path, request):
    criteria = getattr(request, "param", CRITERIA)
    engine = create_engine(f"sqlite:///{tmp_path / 'confirm.db'}")
    sessions = sessionmaker(bind=engine)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, "ws-confirm", ORIGINAL, json.dumps(criteria))
            _seed_entry_receipt(db, "ws-confirm")
            db.add(WorkspaceCandidate(
                id=101, workspace_id="ws-confirm", numero_controle_pncp="candidate-101",
            ))
            db.flush()
            db.add(CandidateDecisionState(
                workspace_id="ws-confirm", candidate_id=101,
                current_referential_revision="rev-1",
                analysis_lifecycle="completed",
                analysis_lifecycle_referential_revision="rev-1",
                evidence_eligibility="eligible",
                evidence_eligibility_referential_revision="rev-1",
                user_disposition="prioritized",
                disposition_referential_revision="rev-1",
            ))
            db.commit()
        with TestClient(_make_app(sessions)) as http:
            yield http
    finally:
        engine.dispose()


def _get(client, path):
    response = client.get(ROOT + path)
    assert response.status_code == 200, response.text
    return response.json()


def _stage(client, description, criteria):
    response = client.put(ROOT + "/referential-draft", json={
        "base_revision": "rev-1",
        "draft_version": None,
        "descricao_necessidade": description,
        "criterios": criteria,
    })
    assert response.status_code == 200, response.text
    return response.json()["draft"]


def _confirm(client, draft, command_id="confirm-1"):
    return client.post(ROOT + "/referential-draft/confirm", json={
        "base_revision": draft["base_revision"],
        "draft_id": draft["draft_id"],
        "draft_version": draft["version"],
        "command_id": command_id,
    })


def test_confirm_formal_draft_activates_successor_and_preserves_prior_revision(client):
    history = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    decisions = _get(client, "/candidate/101/decisions")
    proposal = {**CRITERIA, "objeto": PROPOSED}
    draft = _stage(client, PROPOSED, proposal)

    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True, "draft": None}
    assert _get(client, "/referential-draft") == {"draft": None}
    after = _get(client, "/referential-revisions")
    assert len(after) == 2
    assert after[0] == history[0]
    assert after[1]["revision_id"] == "rev-2"
    assert after[1]["sequence"] == 2
    assert after[1]["descricao_necessidade"] == PROPOSED
    assert after[1]["criterios"] == proposal
    assert _get(client, "/entry-reference") == {
        **reference, "referential_revision": "rev-2", "objeto": PROPOSED,
    }
    updated = _get(client, "/candidate/101/decisions")
    assert updated["state"]["current_referential_revision"] == "rev-2"
    assert updated["state"]["analysis_lifecycle"] == "stale"
    assert updated["state"]["evidence_eligibility"] == "unknown"
    assert updated["state"]["user_disposition"] == decisions["state"]["user_disposition"]
    assert updated["state"]["disposition_referential_revision"] == "rev-1"
    assert updated["events"][:len(decisions["events"])] == decisions["events"]
    assert any(event["dimension"] == "referential_revision" and
               event["previous_value"] == "rev-1" and event["new_value"] == "rev-2"
               for event in updated["events"])



def test_confirm_unchanged_formal_draft_closes_edit_without_new_revision(client):
    history = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    decisions = _get(client, "/candidate/101/decisions")
    draft = _stage(client, ORIGINAL, CRITERIA)

    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-1", "changed": False, "draft": None}
    assert _get(client, "/referential-draft") == {"draft": None}
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/entry-reference") == reference
    assert _get(client, "/candidate/101/decisions") == decisions



def test_confirm_draft_cannot_replace_unvalidated_source_provenance(client):
    history = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    proposal = {
        **CRITERIA,
        "objeto": PROPOSED,
        "entry_reference": {**CRITERIA["entry_reference"], "fonte_ids": ["not-authorized"]},
    }
    draft = _stage(client, PROPOSED, proposal)

    response = _confirm(client, draft)
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-draft") == {"draft": draft}
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/entry-reference") == reference



# The initial receipt can predate source_hashes. The existing reader permits
# that initial snapshot, but cannot establish the source binding of a successor.
LEGACY_CRITERIA = {
    **CRITERIA,
    "entry_reference": {
        key: value for key, value in CRITERIA["entry_reference"].items()
        if key != "source_hashes"
    },
}


@pytest.mark.parametrize("client", [LEGACY_CRITERIA], indirect=True)
def test_confirm_draft_keeps_legacy_base_when_successor_source_binding_is_unverifiable(client):
    history = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    draft = _stage(client, PROPOSED, {**LEGACY_CRITERIA, "objeto": PROPOSED})

    response = _confirm(client, draft)
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-draft") == {"draft": draft}
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/entry-reference") == reference


def test_confirm_command_replays_original_result_without_new_revision(client):
    draft = _stage(client, PROPOSED, {**CRITERIA, "objeto": PROPOSED})
    first = _confirm(client, draft)
    assert first.status_code == 200, first.text
    assert first.json() == {"revision_id": "rev-2", "changed": True, "draft": None}
    history = _get(client, "/referential-revisions")
    decisions = _get(client, "/candidate/101/decisions")

    # Each HTTP request uses a fresh DB session; a lost response is retryable.
    replay = _confirm(client, draft)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/candidate/101/decisions") == decisions
    assert _get(client, "/referential-draft") == {"draft": None}


def test_noop_confirmation_can_be_replayed_without_revision(client):
    draft = _stage(client, ORIGINAL, CRITERIA)
    history = _get(client, "/referential-revisions")
    first = _confirm(client, draft)
    assert first.status_code == 200, first.text
    assert first.json() == {"revision_id": "rev-1", "changed": False, "draft": None}
    replay = _confirm(client, draft)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert _get(client, "/referential-revisions") == history
    assert _get(client, "/referential-draft") == {"draft": None}


def test_confirm_command_cannot_be_reused_for_another_draft(client):
    first_draft = _stage(client, ORIGINAL, CRITERIA)
    first = _confirm(client, first_draft)
    assert first.status_code == 200, first.text
    second_draft = _stage(client, PROPOSED, {**CRITERIA, "objeto": PROPOSED})
    history = _get(client, "/referential-revisions")

    conflict = _confirm(client, second_draft)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json() == {"detail": {"code": "command_conflict"}}
    replay = _confirm(client, first_draft)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert _get(client, "/referential-draft") == {"draft": second_draft}
    assert _get(client, "/referential-revisions") == history
    fresh = _confirm(client, second_draft, command_id="confirm-2")
    assert fresh.status_code == 200, fresh.text
    assert fresh.json() == {"revision_id": "rev-2", "changed": True, "draft": None}


def test_confirmation_command_is_scoped_to_workspace(client, tmp_path):
    draft = _stage(client, ORIGINAL, CRITERIA)
    assert _confirm(client, draft).status_code == 200
    engine = create_engine(f"sqlite:///{tmp_path / 'confirm.db'}")
    try:
        with sessionmaker(bind=engine)() as db:
            _seed_confirmed_workspace(db, "ws-other", ORIGINAL, json.dumps(CRITERIA))
            db.commit()
    finally:
        engine.dispose()
    other = "/api/workspace/ws-other/referential-draft"
    staged = client.put(other, json={
        "base_revision": "rev-1", "draft_version": None,
        "descricao_necessidade": PROPOSED, "criterios": {**CRITERIA, "objeto": PROPOSED},
    })
    assert staged.status_code == 200, staged.text
    saved = staged.json()["draft"]
    foreign = client.post(other + "/confirm", json={
        "base_revision": "rev-1", "draft_id": draft["draft_id"],
        "draft_version": draft["version"], "command_id": "confirm-1",
    })
    assert foreign.status_code == 409, foreign.text
    assert foreign.json() == {"detail": {"code": "draft_changed"}}
    assert client.get(other).json() == {"draft": saved}
    own = client.post(other + "/confirm", json={
        "base_revision": "rev-1", "draft_id": saved["draft_id"],
        "draft_version": saved["version"], "command_id": "confirm-1",
    })
    assert own.status_code == 200, own.text
    assert own.json() == {"revision_id": "rev-2", "changed": True, "draft": None}
    assert _get(client, "/referential-draft") == {"draft": None}
    assert len(_get(client, "/referential-revisions")) == 1


def test_confirmation_requires_command_identity(client):
    draft = _stage(client, ORIGINAL, CRITERIA)
    response = client.post(ROOT + "/referential-draft/confirm", json={
        "base_revision": "rev-1", "draft_id": draft["draft_id"],
        "draft_version": draft["version"],
    })
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-draft") == {"draft": draft}
    assert len(_get(client, "/referential-revisions")) == 1


def test_confirm_stale_draft_version_preserves_latest_edit(client):
    draft = _stage(client, ORIGINAL, CRITERIA)
    response = client.put(ROOT + "/referential-draft", json={
        "base_revision": "rev-1", "draft_id": draft["draft_id"],
        "draft_version": draft["version"], "descricao_necessidade": PROPOSED,
        "criterios": {**CRITERIA, "objeto": PROPOSED},
    })
    assert response.status_code == 200, response.text
    latest = response.json()["draft"]
    history = _get(client, "/referential-revisions")
    stale = _confirm(client, draft)
    assert stale.status_code == 409, stale.text
    assert stale.json() == {"detail": {"code": "draft_changed"}}
    assert _get(client, "/referential-draft") == {"draft": latest}
    assert _get(client, "/referential-revisions") == history


def test_confirm_superseded_base_preserves_pending_edit(client, tmp_path):
    draft = _stage(client, PROPOSED, {**CRITERIA, "objeto": PROPOSED})
    # Arrange a revision committed elsewhere, independent of legacy mutation routes.
    engine = create_engine(f"sqlite:///{tmp_path / 'confirm.db'}")
    try:
        with sessionmaker(bind=engine)() as db:
            workspace = db.get(Workspace, "ws-confirm")
            description = "Aquisição de água potável"
            criteria = json.dumps({**CRITERIA, "objeto": description})
            workspace.descricao_necessidade = description
            workspace.criterios_json = criteria
            workspace.active_referential_revision = "rev-2"
            db.add(ResearchReferentialRevision(
                workspace_id="ws-confirm", revision_id="rev-2", sequence=2,
                descricao_necessidade=description, criterios_json=criteria, confirmed_by="fixture",
            ))
            db.commit()
    finally:
        engine.dispose()
    history = _get(client, "/referential-revisions")
    rejected = _confirm(client, draft)
    assert rejected.status_code == 409, rejected.text
    assert rejected.json() == {"detail": {"code": "base_revision_changed"}}
    assert _get(client, "/referential-draft") == {"draft": draft}
    assert _get(client, "/referential-revisions") == history


def test_confirmation_receipt_failure_rolls_back_revision_and_preserves_draft(client, tmp_path):
    history = _get(client, "/referential-revisions")
    decisions = _get(client, "/candidate/101/decisions")
    reference = _get(client, "/entry-reference")
    draft = _stage(client, PROPOSED, {**CRITERIA, "objeto": PROPOSED})
    engine = create_engine(f"sqlite:///{tmp_path / 'confirm.db'}")
    try:
        with engine.begin() as connection:
            connection.execute(text("""
                CREATE TRIGGER reject_confirmation_receipt
                BEFORE INSERT ON referential_confirmation_receipts
                BEGIN SELECT RAISE(ABORT, 'receipt storage unavailable'); END
            """))
        # TestClient propagates the real database failure from the HTTP handler.
        with pytest.raises(IntegrityError, match="receipt storage unavailable"):
            _confirm(client, draft)
        assert _get(client, "/referential-draft") == {"draft": draft}
        assert _get(client, "/referential-revisions") == history
        assert _get(client, "/entry-reference") == reference
        assert _get(client, "/candidate/101/decisions") == decisions
        with engine.begin() as connection:
            connection.execute(text("DROP TRIGGER reject_confirmation_receipt"))
        # Same command can succeed after recovery; a failed transaction has no receipt.
        retry = _confirm(client, draft)
        assert retry.status_code == 200, retry.text
        assert retry.json() == {"revision_id": "rev-2", "changed": True, "draft": None}
        assert _get(client, "/referential-draft") == {"draft": None}
        assert len(_get(client, "/referential-revisions")) == 2
    finally:
        engine.dispose()
