from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.entry_preparation_endpoints import (
    get_entry_confirmation_service,
    get_entry_preparation_store,
    get_initial_discovery_waker,
)
from app.api.execution_dependencies import get_authorization_policy
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)
from app.entry_preparation import EntryPreparationStore
from app.entry_preparation.cases import EntryPreparationCases
from app.entry_preparation.confirmation import EntryConfirmationService
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import AuthorizationDenied, ExecutionContext, PermitAllAuthorizationPolicy
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService
from main import app
from tests.test_entry_preparations_174 import _price_proposal


def test_entry_preparation_case_reuses_proposal_and_turn_state_transitions(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "case-preparations")
    preparation, token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.http()

    edited = cases.edit_proposal(
        context,
        preparation.preparation_id,
        token,
        expected_version=1,
        proposal=_price_proposal(),
        search_terms_reviewed=False,
    )
    assert edited["version"] == 2
    assert edited["proposal_confirmable"] is True

    claim = cases.claim_turn(
        context,
        preparation.preparation_id,
        token,
        expected_version=2,
        message="corrija a proposta",
    )
    assert preparation.state == "running"
    assert preparation.proposal_confirmable is False

    completed = cases.complete_turn(
        claim,
        conversation_id="conversation-174",
        proposal=_price_proposal(),
    )
    assert completed["version"] == 3
    assert completed["proposal_confirmable"] is True
    assert preparation.state == "ready"
    assert preparation.sdk_conversation_id == "conversation-174"
    store.close()


@pytest.mark.parametrize(
    "operation, expected_action",
    [
        ("create", "entry_preparation.create"),
        ("read", "entry_preparation.read"),
        ("update", "entry_preparation.update"),
        ("proposal", "entry_preparation.proposal.update"),
        ("discard", "entry_preparation.discard"),
    ],
)
def test_home_intake_lifecycle_routes_share_authorization_seam(
    tmp_path,
    operation,
    expected_action,
):
    store = EntryPreparationStore(root_dir=tmp_path / operation)
    preparation, token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    seen = []

    class Deny:
        def authorize(self, context, **scope):
            seen.append((context, scope))
            raise AuthorizationDenied("Denied by lifecycle regression")

    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_authorization_policy] = Deny
    client = TestClient(app)
    headers = {"X-Preparation-Token": token}
    path = f"/api/entry-preparations/{preparation.preparation_id}"
    try:
        if operation == "create":
            response = client.post(
                "/api/entry-preparations",
                json={"modo_operacao": "pesquisa_precos", "texto": "Nova entrada"},
            )
        elif operation == "read":
            response = client.get(path, headers=headers)
        elif operation == "update":
            response = client.patch(
                path,
                headers=headers,
                json={"expected_version": 1, "texto": "Texto alterado"},
            )
        elif operation == "proposal":
            response = client.put(
                path + "/proposal",
                headers=headers,
                json={
                    "expected_version": 1,
                    "proposal": _price_proposal(),
                    "termos_busca_revisados": False,
                },
            )
        else:
            response = client.delete(path, headers=headers)
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()

    assert response.status_code == 403
    assert len(seen) == 1
    context, scope = seen[0]
    assert context.origin.value == "http"
    assert context.principal.authenticated is False
    assert scope["action"] == expected_action
    assert scope["resource_kind"] == "entry_preparation"
    assert scope["resource_id"] == (
        None if operation == "create" else preparation.preparation_id
    )


def test_confirmation_denial_precedes_all_durable_writes(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    preparation, token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    preparation.proposal = _price_proposal()
    preparation.proposal_confirmable = True

    decisions = CandidateDecisionService()
    confirmation = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=tmp_path / "workspace-sources",
    )
    seen = []

    class Deny:
        def authorize(self, context, **scope):
            seen.append((context, scope))
            raise AuthorizationDenied("Denied by review regression")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_confirmation_service] = lambda: confirmation
    app.dependency_overrides[get_initial_discovery_waker] = lambda: SimpleNamespace(
        wake=lambda _workspace_id: True
    )
    app.dependency_overrides[get_authorization_policy] = Deny
    try:
        response = TestClient(app).post(
            f"/api/entry-preparations/{preparation.preparation_id}/confirm",
            headers={
                "X-Preparation-Token": token,
                "Idempotency-Key": "deny-confirmation-review-0001",
            },
            json={
                "expected_version": preparation.version,
                "escopo_pesquisa": "ampla",
            },
        )
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_confirmation_service, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()

    assert response.status_code == 403
    assert len(seen) == 1
    context, scope = seen[0]
    assert context.origin.value == "http"
    assert context.principal.authenticated is False
    assert context.workspace_id is None
    assert scope == {
        "action": "entry_preparation.confirm",
        "resource_kind": "entry_preparation",
        "resource_id": preparation.preparation_id,
    }
    with sessions() as db:
        assert db.query(Workspace).count() == 0
        assert db.query(ResearchReferentialRevision).count() == 0
        assert db.query(EntryConfirmationReceipt).count() == 0
    engine.dispose()
