"""Revision-specific selection from the immutable, Workspace-owned entry archive."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import workspace_endpoints
from app.db.models import Base
from app.db.workspace_models import EntryConfirmationReceipt
from app.workspace_core import referential_sources
from tests.test_referential_draft_confirmation_203 import CRITERIA, ORIGINAL, ROOT, _confirm, _get
from tests.test_referential_drafts_203 import _make_app, _seed_confirmed_workspace, _seed_entry_receipt


DOCUMENTS = {"source-a": b"Original requirement A", "source-b": b"Original requirement B",
             "item-import": b"Imported rows"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'sources.db'}")
    sessions = sessionmaker(bind=engine)
    root = tmp_path / "entry-references"
    folder = root / "ws-confirm"
    folder.mkdir(parents=True)
    monkeypatch.setattr(workspace_endpoints, "ENTRY_REFERENCE_STORAGE_ROOT", root)
    monkeypatch.setattr(referential_sources, "ENTRY_REFERENCE_STORAGE_ROOT", root)
    manifest = []
    for source_id, content in DOCUMENTS.items():
        filename = f"{source_id}.txt"
        (folder / filename).write_bytes(content)
        manifest.append({"source_id": source_id, "name": filename, "type": "text",
                         "role": "items" if source_id == "item-import" else "reference",
                         "relative_path": f"ws-confirm/{filename}", "size_bytes": len(content),
                         "sha256": sha256(content).hexdigest()})
    criteria = deepcopy(CRITERIA)
    criteria["entry_reference"].update(
        fonte_ids=["source-a"],
        source_hashes={entry["source_id"]: entry["sha256"] for entry in manifest},
    )
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, "ws-confirm", ORIGINAL, json.dumps(criteria))
            _seed_entry_receipt(db, "ws-confirm")
            db.flush()
            db.query(EntryConfirmationReceipt).one().source_manifest_json = json.dumps(manifest)
            db.commit()
        with TestClient(_make_app(sessions)) as http:
            yield http
    finally:
        engine.dispose()


def _stage_selection(client, selection):
    history = _get(client, "/referential-revisions")
    base = history[-1]
    proposal = deepcopy(base["criterios"])
    proposal["entry_reference"]["selected_source_ids"] = selection
    return {"base_revision": base["revision_id"], "descricao_necessidade": ORIGINAL, "criterios": proposal}


def _selected(client):
    return [source["source_id"] for source in _get(client, "/entry-reference")["sources"]]


def test_confirm_source_removal_preserves_archive_and_historical_binding(client):
    before = _get(client, "/referential-revisions")
    assert _selected(client) == ["source-a", "source-b"]
    draft = _stage_selection(client, ["source-b"])
    assert _selected(client) == ["source-a", "source-b"]
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-2", "changed": True}
    history = _get(client, "/referential-revisions")
    assert history[0] == before[0]
    assert history[1]["criterios"]["entry_reference"] == {
        **before[0]["criterios"]["entry_reference"], "selected_source_ids": ["source-b"],
    }
    assert _selected(client) == ["source-b"]
    assert client.get(ROOT + "/entry-sources/source-a").status_code == 404
    assert client.get(ROOT + "/entry-sources/source-b").content == DOCUMENTS["source-b"]


def test_confirm_equivalent_source_selection_does_not_create_successor(client):
    before = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    draft = _stage_selection(client, ["source-b", "source-a"])
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-1", "changed": False}
    assert _get(client, "/referential-revisions") == before
    assert _get(client, "/entry-reference") == reference


def test_source_editor_catalog_lists_archived_sources_and_current_selection(client):
    draft = _stage_selection(client, ["source-b"])
    assert _confirm(client, draft).status_code == 200
    catalog = _get(client, "/referential-edit/sources")
    assert catalog["referential_revision"] == "rev-2"
    assert [(entry["source_id"], entry["selected"]) for entry in catalog["sources"]] == [
        ("source-a", False), ("source-b", True),
    ]
    assert all("relative_path" not in entry for entry in catalog["sources"])
    draft = _stage_selection(client, ["source-a", "source-b"])
    response = _confirm(client, draft, command_id="confirm-reselect")
    assert response.status_code == 200, response.text
    assert response.json() == {"revision_id": "rev-3", "changed": True}
    assert _selected(client) == ["source-a", "source-b"]
    assert client.get(ROOT + "/entry-sources/source-a").content == DOCUMENTS["source-a"]


def test_source_removed_from_current_revision_can_be_downloaded_from_history(client):
    draft = _stage_selection(client, ["source-b"])
    assert _confirm(client, draft).status_code == 200
    assert client.get(ROOT + "/entry-sources/source-a").status_code == 404
    historical = client.get(ROOT + "/entry-sources/source-a", params={"referential_revision": "rev-1"})
    assert historical.status_code == 200, historical.text
    assert historical.content == DOCUMENTS["source-a"]
    assert client.get(ROOT + "/entry-sources/source-a", params={"referential_revision": "unknown"}).status_code != 200


@pytest.mark.parametrize("selection", [["foreign"], ["item-import"], ["source-a", "source-a"], "source-a", [True]])
def test_invalid_source_selection_preserves_confirmed_history(client, selection):
    before = _get(client, "/referential-revisions")
    reference = _get(client, "/entry-reference")
    draft = _stage_selection(client, selection)
    response = _confirm(client, draft)
    assert response.status_code == 422, response.text
    assert _get(client, "/referential-revisions") == before
    assert _get(client, "/entry-reference") == reference



def test_removing_all_sources_does_not_delete_archive(client):
    draft = _stage_selection(client, [])
    response = _confirm(client, draft)
    assert response.status_code == 200, response.text
    assert _selected(client) == []
    catalog = _get(client, "/referential-edit/sources")
    assert len(catalog["sources"]) == 2
    assert not any(entry["selected"] for entry in catalog["sources"])
    assert client.get(ROOT + "/entry-sources/source-a", params={"referential_revision": "rev-1"}).content == DOCUMENTS["source-a"]


def test_source_selection_cannot_replace_original_hash_binding(client):
    before = _get(client, "/referential-revisions")
    proposal = deepcopy(before[0]["criterios"])
    proposal["entry_reference"]["selected_source_ids"] = ["source-b"]
    proposal["entry_reference"]["source_hashes"]["source-a"] = "0" * 64
    draft = {"base_revision": "rev-1", "descricao_necessidade": ORIGINAL, "criterios": proposal}
    assert _confirm(client, draft).status_code == 422
    assert _get(client, "/referential-revisions") == before

def test_reads_selected_historical_entry_projection_without_rebinding_workspace(client):
    original = _get(client, "/entry-reference")
    proposal = _stage_selection(client, ["source-b"])
    proposal["descricao_necessidade"] = "Aquisição de água mineral sem gás"
    proposal["criterios"]["objeto"] = proposal["descricao_necessidade"]
    assert _confirm(client, proposal).status_code == 200
    current = _get(client, "/entry-reference")
    assert current["referential_revision"] == "rev-2"
    assert current["objeto"] == "Aquisição de água mineral sem gás"
    assert [source["source_id"] for source in current["sources"]] == ["source-b"]
    historical = _get(client, "/entry-reference?referential_revision=rev-1")
    assert historical == original
    catalog = _get(client, "/referential-edit/sources?referential_revision=rev-1")
    assert catalog["referential_revision"] == "rev-1"
    assert [(source["source_id"], source["selected"]) for source in catalog["sources"]] == [("source-a", True), ("source-b", True)]
    assert client.get(ROOT + "/entry-reference?referential_revision=unknown").status_code == 404
    assert client.get(ROOT + "/entry-sources/source-a?referential_revision=rev-1").content == DOCUMENTS["source-a"]
    assert client.get(ROOT + "/entry-sources/source-a").status_code == 404
    assert _get(client, "/entry-reference") == current

def test_historical_projection_preserves_items_when_source_binding_is_unknown(tmp_path):
    from app.db.workspace_models import ResearchReferentialRevision

    engine = create_engine(f"sqlite:///{tmp_path / 'historical.db'}")
    sessions = sessionmaker(bind=engine)
    criteria = deepcopy(CRITERIA)
    criteria["entry_reference"].pop("source_hashes", None)
    criteria["entry_reference"].pop("selected_source_ids", None)
    criteria["entry_reference"]["itens"] = [{
        "item_key": "historical-item", "numero": "1", "descricao": "Água mineral",
        "unidade": "GL", "quantidade": 2, "source_refs": [], "base_oficial": None,
        "incluir_na_pesquisa": True, "confirmacao_excepcional": False,
    }]
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, "ws-confirm", ORIGINAL, json.dumps(criteria))
            _seed_entry_receipt(db, "ws-confirm")
            db.add(ResearchReferentialRevision(workspace_id="ws-confirm", revision_id="rev-2", sequence=2,
                descricao_necessidade=ORIGINAL, criterios_json=json.dumps(criteria), confirmed_by="fixture"))
            db.commit()
        with TestClient(_make_app(sessions)) as http:
            before = _get(http, "/referential-revisions")
            response = http.get(ROOT + "/entry-reference", params={"referential_revision": "rev-2"})
            assert response.status_code == 200, response.text
            result = response.json()
            assert result["referential_revision"] == "rev-2"
            assert result["objeto"] == ORIGINAL
            assert result["entry_reference"]["itens"][0]["item_key"] == criteria["entry_reference"]["itens"][0]["item_key"]
            assert result["sources"] == []
            assert result["sources_unavailable"] is True
            assert _get(http, "/referential-revisions") == before
            assert _get(http, "/entry-reference")["referential_revision"] == "rev-1"
    finally:
        engine.dispose()
