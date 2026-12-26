"""Formal referential confirmation and projection boundaries."""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from tests.test_referential_drafts_203 import (
    _make_app, _seed_confirmed_workspace, _seed_entry_receipt,
)
from tests.test_referential_draft_sources_203 import client as source_client


def item(key, official=False, active=True):
    return {
        "item_key": key, "numero": "1", "descricao": key, "unidade": "un",
        "quantidade": 1, "source_refs": ["source-a"] if official else [],
        "base_oficial": {"sistema": "SINAPI", "codigo": "123", "source_ref": "source-a"} if official else None,
        "incluir_na_pesquisa": active, "confirmacao_excepcional": official and active,
    }


@pytest.fixture
def boundary(tmp_path, request):
    engine = create_engine(f"sqlite:///{tmp_path / 'participation.db'}")
    sessions = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)
    criteria = {"objeto": "Objeto distinto", "entry_reference": {
        "schema_version": 1, "fonte_ids": [],
        "itens": [item("A"), item("B", True, False)], "source_hashes": {},
    }}
    if getattr(request, "param", False):
        legacy = criteria["entry_reference"]["itens"][1]
        legacy["pesquisar"] = legacy.pop("incluir_na_pesquisa")
    with sessions() as db:
        _seed_confirmed_workspace(db, "ws-204", "Necessidade integral", json.dumps(criteria))
        db.get(Workspace, "ws-204").display_title = "Título curto"
        _seed_entry_receipt(db, "ws-204")
        db.commit()
    try:
        with TestClient(_make_app(sessions)) as client:
            yield client, "/api/workspace/ws-204"
    finally:
        engine.dispose()


def read(client, root, path):
    response = client.get(root + path)
    assert response.status_code == 200, response.text
    return response.json()


def confirm(client, root, base, rows, command):
    criteria = deepcopy(base["criterios"])
    criteria["entry_reference"]["itens"] = rows
    return client.post(root + "/referential-revisions/confirm", json={
        "command_id": command, "base_revision": base["revision_id"],
        "descricao_necessidade": base["descricao_necessidade"], "criterios": criteria,
    })


@pytest.mark.parametrize("boundary", [False, True], indirect=True, ids=["current", "legacy"])
def test_official_participation_requires_explicit_exception_and_revokes_it(boundary):
    client, root = boundary
    original = read(client, root, "/referential-revisions")[0]
    rows = deepcopy(original["criterios"]["entry_reference"]["itens"])
    rows[1]["incluir_na_pesquisa"] = True
    assert confirm(client, root, original, rows, "missing-exception").status_code == 422
    rows[1]["confirmacao_excepcional"] = True
    response = confirm(client, root, original, rows, "activate")
    assert response.status_code == 200, response.text
    assert confirm(client, root, original, rows, "activate").json() == response.json()
    history = read(client, root, "/referential-revisions")
    assert history[0] == original
    rows[1]["incluir_na_pesquisa"] = False
    assert confirm(client, root, history[-1], rows, "unrevoked").status_code == 422
    rows[1]["confirmacao_excepcional"] = False
    response = confirm(client, root, history[-1], rows, "deactivate")
    assert response.status_code == 200, response.text
    history = read(client, root, "/referential-revisions")
    rows[1]["descricao"] = "B editado"
    assert confirm(client, root, history[-1], rows, "edit-disabled").status_code == 200
    history = read(client, root, "/referential-revisions")
    rows[1].update(incluir_na_pesquisa=True, confirmacao_excepcional=True)
    assert confirm(client, root, history[-1], rows, "reactivate").status_code == 200
    assert read(client, root, "/referential-revisions")[0] == original


def test_projection_exposes_canonical_need_separately_from_object(boundary):
    client, root = boundary
    projection = read(client, root, "/entry-reference")
    assert projection["descricao_necessidade"] == "Necessidade integral"
    assert projection["objeto"] == "Objeto distinto"


def test_price_mode_requires_active_items_but_benchmarking_accepts_none(boundary):
    client, root = boundary
    base = read(client, root, "/referential-revisions")[0]
    rows = deepcopy(base["criterios"]["entry_reference"]["itens"])
    rows[0]["incluir_na_pesquisa"] = False
    assert confirm(client, root, base, rows, "disable-all").status_code == 422
    assert client.patch(root + "/capability", json={"modo_operacao": "benchmarking"}).status_code == 200
    response = confirm(client, root, base, rows, "disable-all-benchmark")
    assert response.status_code == 200, response.text
    assert read(client, root, "/referential-revisions")[0] == base
    assert client.patch(root + "/capability", json={"modo_operacao": "pesquisa_precos"}).status_code == 200
    # An already accepted command still replays after a capability change.
    assert confirm(client, root, base, rows, "disable-all-benchmark").json() == response.json()


@pytest.mark.parametrize("change", [
    {"confirmacao_excepcional": True},
    {"base_oficial": {"sistema": "SICRO", "codigo": "123", "source_ref": "source-a"}},
    {"source_refs": ["foreign"]},
])
def test_item_provenance_and_exception_cannot_be_forged(boundary, change):
    client, root = boundary
    base = read(client, root, "/referential-revisions")[0]
    rows = deepcopy(base["criterios"]["entry_reference"]["itens"])
    rows[0].update(change)
    assert confirm(client, root, base, rows, "forged").status_code == 422
    assert read(client, root, "/referential-revisions") == [base]


@pytest.mark.parametrize("suffix", ["/entry-reference", "/referential-edit/sources", "/entry-sources/source-a"])
@pytest.mark.parametrize("scope", [None, "other"])
def test_source_http_requires_exact_workspace_scope(boundary, suffix, scope):
    from app.api.execution_dependencies import get_execution_context
    from app.workspace_core.execution import ExecutionContext

    client, root = boundary
    client.app.dependency_overrides[get_execution_context] = lambda: ExecutionContext.http(scope)
    try:
        assert client.get(root + suffix).status_code == 422
    finally:
        client.app.dependency_overrides.pop(get_execution_context)


@pytest.mark.parametrize("suffix", ["/entry-reference", "/referential-edit/sources", "/entry-sources/source-a"])
def test_source_http_policy_denies_before_lookup(boundary, suffix):
    from app.api.execution_dependencies import get_authorization_policy
    from app.workspace_core.execution import AuthorizationDenied

    class Deny:
        def authorize(self, context, *, action, workspace_id=None, **kwargs):
            assert action == "workspace.referential.read"
            raise AuthorizationDenied("denied")

    client, root = boundary
    client.app.dependency_overrides[get_authorization_policy] = Deny
    try:
        assert client.get(root + suffix).status_code == 403
    finally:
        client.app.dependency_overrides.pop(get_authorization_policy)


def test_removed_source_keeps_item_provenance_and_historical_download(source_client, tmp_path):
    from app.db.workspace_models import ResearchReferentialRevision

    engine = create_engine(f"sqlite:///{tmp_path / 'sources.db'}")
    try:
        with sessionmaker(bind=engine)() as db:
            workspace = db.get(Workspace, "ws-confirm")
            revision = db.query(ResearchReferentialRevision).filter_by(
                workspace_id="ws-confirm", revision_id="rev-1",
            ).one()
            criteria = json.loads(revision.criterios_json)
            criteria["entry_reference"]["itens"] = [item("B", True, True)]
            workspace.criterios_json = revision.criterios_json = json.dumps(criteria)
            db.commit()
    finally:
        engine.dispose()
    root = "/api/workspace/ws-confirm"
    base = read(source_client, root, "/referential-revisions")[0]
    proposal = deepcopy(base["criterios"])
    proposal["entry_reference"]["selected_source_ids"] = ["source-b"]
    response = source_client.post(root + "/referential-revisions/confirm", json={
        "command_id": "remove-source", "base_revision": "rev-1",
        "descricao_necessidade": base["descricao_necessidade"], "criterios": proposal,
    })
    assert response.status_code == 200, response.text
    current = read(source_client, root, "/entry-reference")
    assert current["entry_reference"]["itens"] == [item("B", True, True)]
    assert source_client.get(root + "/entry-sources/source-a").status_code == 404
    historical = source_client.get(root + "/entry-sources/source-a?referential_revision=rev-1")
    assert historical.status_code == 200
    assert historical.content == b"Original requirement A"
    assert read(source_client, root, "/entry-reference") == current


def test_source_download_rejects_changed_file(source_client, tmp_path):
    source = tmp_path / "entry-references" / "ws-confirm" / "source-a.txt"
    source.write_bytes(b"changed")
    response = source_client.get("/api/workspace/ws-confirm/entry-sources/source-a")
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "entry_source_invalid"
