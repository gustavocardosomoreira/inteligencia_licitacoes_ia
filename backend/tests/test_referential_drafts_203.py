"""Public Workspace contract for formal Referential drafts (#203)."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.workspace_endpoints import router
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)


def _make_app(sessions):
    app = FastAPI()
    app.include_router(router)

    def db_dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_dependency
    return app


def _seed_confirmed_workspace(db, workspace_id, description, serialized):
    db.add(Workspace(
        id=workspace_id,
        descricao_necessidade=description,
        criterios_json=serialized,
        active_referential_revision="rev-1",
        modo_operacao="pesquisa_precos",
    ))
    db.flush()
    db.add(ResearchReferentialRevision(
        workspace_id=workspace_id,
        revision_id="rev-1",
        sequence=1,
        descricao_necessidade=description,
        criterios_json=serialized,
        confirmed_by="fixture",
    ))


def _seed_entry_receipt(db, workspace_id):
    db.add(EntryConfirmationReceipt(
        preparation_id="p" * 32,
        idempotency_key_hash="1" * 64,
        token_hash="2" * 64,
        command_hash="3" * 64,
        snapshot_hash="4" * 64,
        workspace_id=workspace_id,
        referential_revision="rev-1",
        source_manifest_json="[]",
        discovery_plan_json=json.dumps({
            "schema_version": 1,
            "termos_busca": ["água mineral"],
            "tipo_busca": "ambos",
            "somente_vigentes": False,
            "max_hits_por_fonte": 200,
        }),
        discovery_status="pending",
    ))


def test_staging_formal_draft_leaves_confirmed_referential_unchanged(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'referential.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    root = "/api/workspace/ws-draft"
    original_object = "Aquisição de água mineral"
    proposed_object = "Aquisição de água mineral sem gás"
    criteria = {
        "objeto": original_object,
        "sinonimos_tecnicos": ["água galão 20l"],
        "entry_reference": {
            "schema_version": 1,
            "itens": [{
                "item_key": "agua-20l",
                "numero": 1,
                "descricao": "Água mineral 20 litros",
                "unidade": "galão",
                "quantidade": 10,
                "source_refs": [],
                "base_oficial": None,
                "incluir_na_pesquisa": True,
                "confirmacao_excepcional": False,
            }],
            "fonte_ids": [],
            "source_hashes": {},
            "intencao_inicial": None,
        },
    }
    serialized = json.dumps(criteria, ensure_ascii=False)
    try:
        with sessions() as db:
            _seed_confirmed_workspace(db, 'ws-draft', original_object, serialized)
            _seed_entry_receipt(db, 'ws-draft')
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            before = client.get(root + "/entry-reference")
            assert before.status_code == 200, before.text
            assert before.json()["referential_revision"] == "rev-1"
            assert before.json()["objeto"] == original_object
            history = client.get(root + "/referential-revisions")
            assert history.status_code == 200, history.text
            assert [r["revision_id"] for r in history.json()] == ["rev-1"]

            staged = client.put(root + "/referential-draft", json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": proposed_object,
                "criterios": {**criteria, "objeto": proposed_object},
            })
            assert staged.status_code == 200, staged.text
            draft = staged.json()["draft"]
            assert draft["draft_id"]
            assert draft["base_revision"] == "rev-1"
            assert draft["version"] == 1
            assert draft["descricao_necessidade"] == proposed_object
            assert draft["criterios"]["objeto"] == proposed_object

            after = client.get(root + "/entry-reference")
            assert after.status_code == 200, after.text
            assert after.json() == before.json()
            after_history = client.get(root + "/referential-revisions")
            assert after_history.status_code == 200, after_history.text
            assert after_history.json() == history.json()
    finally:
        engine.dispose()


def test_formal_draft_can_be_reopened_in_another_session(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'reopen.db'}"
    original = "Aquisição de água mineral"
    proposed = "Aquisição de água mineral sem gás"
    criteria = {
        "objeto": original,
        "entry_reference": {
            "schema_version": 1,
            "itens": [{
                "item_key": "agua-20l",
                "numero": 1,
                "descricao": "Água mineral 20 litros",
                "unidade": "galão",
                "quantidade": 10,
                "source_refs": [],
                "base_oficial": None,
                "incluir_na_pesquisa": True,
                "confirmacao_excepcional": False,
            }],
            "fonte_ids": [],
            "source_hashes": {},
            "intencao_inicial": None,
        },
    }
    serialized = json.dumps(criteria, ensure_ascii=False)
    root = "/api/workspace/ws-reopen"

    engine = create_engine(database_url)
    try:
        Base.metadata.create_all(engine)
        with sessionmaker(bind=engine)() as db:
            _seed_confirmed_workspace(db, 'ws-reopen', original, serialized)
            db.commit()

        with TestClient(_make_app(sessionmaker(bind=engine))) as client:
            staged = client.put(root + "/referential-draft", json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": proposed,
                "criterios": {**criteria, "objeto": proposed},
            })
            assert staged.status_code == 200, staged.text
            saved_draft = staged.json()["draft"]
    finally:
        engine.dispose()

    reopened_engine = create_engine(database_url)
    try:
        with TestClient(_make_app(sessionmaker(bind=reopened_engine))) as client:
            reopened = client.get(root + "/referential-draft")
            assert reopened.status_code == 200, reopened.text
            assert reopened.json()["draft"] == saved_draft
    finally:
        reopened_engine.dispose()


def test_formal_draft_is_absent_before_editing(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'no-draft.db'}")
    sessions = sessionmaker(bind=engine)
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, 'ws-no-draft', original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            response = client.get("/api/workspace/ws-no-draft/referential-draft")
            assert response.status_code == 200, response.text
            assert response.json() == {"draft": None}
    finally:
        engine.dispose()


def test_updating_formal_draft_preserves_identity_and_confirmed_referential(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'update-draft.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    root = "/api/workspace/ws-update-draft"
    original_object = "Aquisição de água mineral"
    proposed_object = "Aquisição de água mineral sem gás"
    criteria = {
        "objeto": original_object,
        "sinonimos_tecnicos": ["água galão 20l"],
        "entry_reference": {
            "schema_version": 1,
            "itens": [{
                "item_key": "agua-20l",
                "numero": 1,
                "descricao": "Água mineral 20 litros",
                "unidade": "galão",
                "quantidade": 10,
                "source_refs": [],
                "base_oficial": None,
                "incluir_na_pesquisa": True,
                "confirmacao_excepcional": False,
            }],
            "fonte_ids": [],
            "source_hashes": {},
            "intencao_inicial": None,
        },
    }
    serialized = json.dumps(criteria, ensure_ascii=False)
    try:
        with sessions() as db:
            _seed_confirmed_workspace(db, 'ws-update-draft', original_object, serialized)
            _seed_entry_receipt(db, 'ws-update-draft')
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            before = client.get(root + "/entry-reference")
            assert before.status_code == 200, before.text
            assert before.json()["referential_revision"] == "rev-1"
            assert before.json()["objeto"] == original_object
            history = client.get(root + "/referential-revisions")
            assert history.status_code == 200, history.text
            assert [r["revision_id"] for r in history.json()] == ["rev-1"]

            staged = client.put(root + "/referential-draft", json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": proposed_object,
                "criterios": {**criteria, "objeto": proposed_object},
            })
            assert staged.status_code == 200, staged.text
            created = staged.json()["draft"]

            updated_object = "Aquisição de água mineral sem gás em galões de 20 litros"
            updated = client.put(root + "/referential-draft", json={
                "base_revision": "rev-1",
                "draft_id": created["draft_id"],
                "draft_version": 1,
                "descricao_necessidade": updated_object,
                "criterios": {**criteria, "objeto": updated_object},
            })
            assert updated.status_code == 200, updated.text
            saved = updated.json()["draft"]
            assert saved["draft_id"] == created["draft_id"]
            assert saved["base_revision"] == "rev-1"
            assert saved["version"] == 2
            assert saved["descricao_necessidade"] == updated_object
            assert saved["criterios"] == {**criteria, "objeto": updated_object}

            reopened = client.get(root + "/referential-draft")
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": saved}
            after = client.get(root + "/entry-reference")
            assert after.status_code == 200, after.text
            assert after.json() == before.json()
            after_history = client.get(root + "/referential-revisions")
            assert after_history.status_code == 200, after_history.text
            assert after_history.json() == history.json()
    finally:
        engine.dispose()


def test_stale_formal_draft_update_preserves_winning_edit(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'stale-draft.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-stale-draft"
    url = f"/api/workspace/{workspace_id}/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as first, TestClient(app) as second:
            staged = first.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            observed = second.get(url)
            assert observed.status_code == 200, observed.text
            initial = observed.json()["draft"]
            assert initial == staged.json()["draft"]
            assert initial["version"] == 1
            expected = {
                "base_revision": initial["base_revision"],
                "draft_id": initial["draft_id"],
                "draft_version": initial["version"],
            }

            winner = first.put(url, json={
                **expected,
                "descricao_necessidade": "Água mineral sem gás em galões de 20 litros",
                "criterios": {"objeto": "Água mineral sem gás em galões de 20 litros"},
            })
            assert winner.status_code == 200, winner.text
            saved = winner.json()["draft"]
            assert saved["draft_id"] == initial["draft_id"]
            assert saved["version"] == 2
            assert saved["descricao_necessidade"] == "Água mineral sem gás em galões de 20 litros"
            assert saved["criterios"] == {"objeto": "Água mineral sem gás em galões de 20 litros"}

            stale = second.put(url, json={
                **expected,
                "descricao_necessidade": "Água mineral com gás em garrafas",
                "criterios": {"objeto": "Água mineral com gás em garrafas"},
            })
            assert stale.status_code == 409, stale.text
            assert stale.json()["detail"]["code"] == "draft_changed"

            reopened = second.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": saved}
    finally:
        engine.dispose()


def test_wrong_formal_draft_identity_preserves_existing_edit(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-identity.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-identity"
    url = f"/api/workspace/{workspace_id}/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            staged = client.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            saved = staged.json()["draft"]
            wrong_id = "00000000-0000-4000-8000-000000000000"
            assert wrong_id != saved["draft_id"]

            rejected = client.put(url, json={
                "base_revision": saved["base_revision"],
                "draft_id": wrong_id,
                "draft_version": saved["version"],
                "descricao_necessidade": "Água mineral com gás",
                "criterios": {"objeto": "Água mineral com gás"},
            })
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["detail"]["code"] == "draft_changed"

            reopened = client.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": saved}
    finally:
        engine.dispose()


def test_new_formal_draft_cannot_overwrite_existing_edit(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-exists.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-exists"
    url = f"/api/workspace/{workspace_id}/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as first, TestClient(app) as second:
            empty = second.get(url)
            assert empty.status_code == 200, empty.text
            assert empty.json() == {"draft": None}

            staged = first.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            saved = staged.json()["draft"]
            assert saved["version"] == 1
            assert saved["descricao_necessidade"] == "Água mineral sem gás"
            assert saved["criterios"] == {"objeto": "Água mineral sem gás"}

            rejected = second.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral com gás",
                "criterios": {"objeto": "Água mineral com gás"},
            })
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["detail"]["code"] == "draft_exists"

            reopened = second.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": saved}
    finally:
        engine.dispose()


def test_formal_draft_update_rejects_superseded_base_revision(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-base-changed.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-base-changed"
    root = f"/api/workspace/{workspace_id}"
    url = root + "/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            staged = client.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            saved = staged.json()["draft"]
            assert saved["base_revision"] == "rev-1"

            # Arrange a successor confirmed elsewhere without depending on
            # the legacy confirmation routes that #203 will replace.
            successor = "Aquisição de água potável"
            successor_json = json.dumps({"objeto": successor}, ensure_ascii=False)
            with sessions() as db:
                workspace = db.get(Workspace, workspace_id)
                workspace.descricao_necessidade = successor
                workspace.criterios_json = successor_json
                workspace.active_referential_revision = "rev-2"
                db.add(ResearchReferentialRevision(
                    workspace_id=workspace_id,
                    revision_id="rev-2",
                    sequence=2,
                    descricao_necessidade=successor,
                    criterios_json=successor_json,
                    confirmed_by="fixture",
                ))
                db.commit()

            history = client.get(root + "/referential-revisions")
            assert history.status_code == 200, history.text
            assert [r["revision_id"] for r in history.json()] == ["rev-1", "rev-2"]

            rejected = client.put(url, json={
                "base_revision": saved["base_revision"],
                "draft_id": saved["draft_id"],
                "draft_version": saved["version"],
                "descricao_necessidade": "Água mineral com gás",
                "criterios": {"objeto": "Água mineral com gás"},
            })
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["detail"]["code"] == "base_revision_changed"

            reopened = client.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": saved}
            after_history = client.get(root + "/referential-revisions")
            assert after_history.status_code == 200, after_history.text
            assert after_history.json() == history.json()
    finally:
        engine.dispose()


def test_discarding_superseded_formal_draft_preserves_confirmed_referential(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-discard-superseded.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-discard-superseded"
    root = f"/api/workspace/{workspace_id}"
    url = root + "/referential-draft"
    original = "Aquisição de água mineral"
    criteria = {
        "objeto": original,
        "entry_reference": {
            "schema_version": 1,
            "itens": [],
            "fonte_ids": [],
            "source_hashes": {},
            "intencao_inicial": None,
        },
    }
    serialized = json.dumps(criteria, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            _seed_entry_receipt(db, workspace_id)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            staged = client.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {**criteria, "objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            saved = staged.json()["draft"]
            assert saved["base_revision"] == "rev-1"

            # Arrange a successor confirmed elsewhere without depending on
            # the legacy confirmation routes that #203 will replace.
            successor = "Aquisição de água potável"
            successor_json = json.dumps({**criteria, "objeto": successor}, ensure_ascii=False)
            with sessions() as db:
                workspace = db.get(Workspace, workspace_id)
                workspace.descricao_necessidade = successor
                workspace.criterios_json = successor_json
                workspace.active_referential_revision = "rev-2"
                db.add(ResearchReferentialRevision(
                    workspace_id=workspace_id,
                    revision_id="rev-2",
                    sequence=2,
                    descricao_necessidade=successor,
                    criterios_json=successor_json,
                    confirmed_by="fixture",
                ))
                db.commit()

            history = client.get(root + "/referential-revisions")
            assert history.status_code == 200, history.text
            assert [r["revision_id"] for r in history.json()] == ["rev-1", "rev-2"]

            before = client.get(root + "/entry-reference")
            assert before.status_code == 200, before.text
            assert before.json()["referential_revision"] == "rev-2"
            assert before.json()["objeto"] == successor
            pending = client.get(url)
            assert pending.status_code == 200, pending.text
            assert pending.json() == {"draft": saved}

            discarded = client.post(url + "/discard", json={
                "base_revision": saved["base_revision"],
                "draft_id": saved["draft_id"],
                "draft_version": saved["version"],
            })
            assert discarded.status_code == 200, discarded.text
            assert discarded.json() == {"draft": None}

            reopened = client.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": None}
            after = client.get(root + "/entry-reference")
            assert after.status_code == 200, after.text
            assert after.json() == before.json()
            after_history = client.get(root + "/referential-revisions")
            assert after_history.status_code == 200, after_history.text
            assert after_history.json() == history.json()
    finally:
        engine.dispose()


def test_delayed_formal_draft_discard_preserves_recreated_edit(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-discard-recreated.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-discard-recreated"
    url = f"/api/workspace/{workspace_id}/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as first, TestClient(app) as second:
            staged = first.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            old = staged.json()["draft"]
            assert old["version"] == 1
            assert old["base_revision"] == "rev-1"
            delayed_command = {
                "base_revision": old["base_revision"],
                "draft_id": old["draft_id"],
                "draft_version": old["version"],
            }

            discarded = second.post(url + "/discard", json=delayed_command)
            assert discarded.status_code == 200, discarded.text
            assert discarded.json() == {"draft": None}
            empty = second.get(url)
            assert empty.status_code == 200, empty.text
            assert empty.json() == {"draft": None}

            recreated = second.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral com gás",
                "criterios": {"objeto": "Água mineral com gás"},
            })
            assert recreated.status_code == 200, recreated.text
            new = recreated.json()["draft"]
            assert new["draft_id"] != old["draft_id"]
            assert new["base_revision"] == "rev-1"
            assert new["version"] == 1
            assert new["descricao_necessidade"] == "Água mineral com gás"
            assert new["criterios"] == {"objeto": "Água mineral com gás"}

            rejected = first.post(url + "/discard", json=delayed_command)
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["detail"]["code"] == "draft_changed"

            reopened = first.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": new}
    finally:
        engine.dispose()


def test_formal_draft_routes_respect_workspace_authorization(tmp_path):
    from app.api.execution_dependencies import get_authorization_policy
    from app.workspace_core import AuthorizationDenied

    engine = create_engine(f"sqlite:///{tmp_path / 'draft-authorization.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-draft-authorization"
    url = f"/api/workspace/{workspace_id}/referential-draft"
    original = "Aquisição de água mineral"
    serialized = json.dumps({"objeto": original}, ensure_ascii=False)
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)

        class ReadOnlyPolicy:
            allow_read = True

            def authorize(self, context, *, action, workspace_id=None, **scope):
                assert workspace_id == context.workspace_id == "ws-draft-authorization"
                assert action in {"workspace.referential.read", "workspace.referential.edit"}
                if action == "workspace.referential.read" and self.allow_read:
                    return
                raise AuthorizationDenied("Referential access denied by test policy")

        with TestClient(app) as client:
            staged = client.put(url, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged.status_code == 200, staged.text
            draft = staged.json()["draft"]
            identity = {
                "base_revision": draft["base_revision"],
                "draft_id": draft["draft_id"],
                "draft_version": draft["version"],
            }

            policy = ReadOnlyPolicy()
            app.dependency_overrides[get_authorization_policy] = lambda: policy
            readable = client.get(url)
            assert readable.status_code == 200, readable.text
            assert readable.json() == {"draft": draft}

            rejected_update = client.put(url, json={
                **identity,
                "descricao_necessidade": "Água mineral com gás",
                "criterios": {"objeto": "Água mineral com gás"},
            })
            assert rejected_update.status_code == 403, rejected_update.text
            assert rejected_update.json()["detail"] == "Referential access denied by test policy"

            rejected_discard = client.post(url + "/discard", json=identity)
            assert rejected_discard.status_code == 403, rejected_discard.text
            assert rejected_discard.json()["detail"] == "Referential access denied by test policy"

            policy.allow_read = False
            rejected_read = client.get(url)
            assert rejected_read.status_code == 403, rejected_read.text
            assert rejected_read.json()["detail"] == "Referential access denied by test policy"

            policy.allow_read = True
            reopened = client.get(url)
            assert reopened.status_code == 200, reopened.text
            assert reopened.json() == {"draft": draft}
    finally:
        engine.dispose()


def test_formal_draft_identity_cannot_cross_workspace_boundaries(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'draft-isolation.db'}")
    sessions = sessionmaker(bind=engine)
    workspace_a = "ws-draft-isolation-a"
    workspace_b = "ws-draft-isolation-b"
    url_a = f"/api/workspace/{workspace_a}/referential-draft"
    url_b = f"/api/workspace/{workspace_b}/referential-draft"
    try:
        Base.metadata.create_all(engine)
        with sessions() as db:
            for workspace_id, original in (
                (workspace_a, "Aquisição de água mineral"),
                (workspace_b, "Aquisição de materiais de limpeza"),
            ):
                serialized = json.dumps({"objeto": original}, ensure_ascii=False)
                _seed_confirmed_workspace(db, workspace_id, original, serialized)
            db.commit()

        app = _make_app(sessions)
        with TestClient(app) as client:
            staged_a = client.put(url_a, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Água mineral sem gás",
                "criterios": {"objeto": "Água mineral sem gás"},
            })
            assert staged_a.status_code == 200, staged_a.text
            draft_a = staged_a.json()["draft"]
            staged_b = client.put(url_b, json={
                "base_revision": "rev-1",
                "draft_version": None,
                "descricao_necessidade": "Detergente neutro",
                "criterios": {"objeto": "Detergente neutro"},
            })
            assert staged_b.status_code == 200, staged_b.text
            draft_b = staged_b.json()["draft"]
            assert draft_a["draft_id"] != draft_b["draft_id"]
            assert draft_a["base_revision"] == draft_b["base_revision"] == "rev-1"
            assert draft_a["version"] == draft_b["version"] == 1
            assert draft_a["criterios"] == {"objeto": "Água mineral sem gás"}
            assert draft_b["criterios"] == {"objeto": "Detergente neutro"}

            for url, draft in ((url_a, draft_a), (url_b, draft_b)):
                readable = client.get(url)
                assert readable.status_code == 200, readable.text
                assert readable.json() == {"draft": draft}

            identity_b = {
                "base_revision": draft_b["base_revision"],
                "draft_id": draft_b["draft_id"],
                "draft_version": draft_b["version"],
            }
            rejected_update = client.put(url_a, json={
                **identity_b,
                "descricao_necessidade": "Alteração indevida",
                "criterios": {"objeto": "Alteração indevida"},
            })
            assert rejected_update.status_code == 409, rejected_update.text
            assert rejected_update.json()["detail"]["code"] == "draft_changed"

            rejected_discard = client.post(url_a + "/discard", json=identity_b)
            assert rejected_discard.status_code == 409, rejected_discard.text
            assert rejected_discard.json()["detail"]["code"] == "draft_changed"

            for url, draft in ((url_a, draft_a), (url_b, draft_b)):
                reopened = client.get(url)
                assert reopened.status_code == 200, reopened.text
                assert reopened.json() == {"draft": draft}
    finally:
        engine.dispose()
