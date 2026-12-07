"""Reference targets are revision-owned; source observations stay neutral."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core.referential import ReferentialRevisionService


@pytest.fixture()
def reference_case():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        description = "Manutenção preventiva e corretiva do conjunto de dois elevadores, com peças."
        workspace = Workspace(
            descricao_necessidade="Elevadores e limpeza predial",
            criterios_json=json.dumps({
                "objeto": "Elevadores e limpeza predial",
                "entry_reference": {"schema_version": 1, "itens": [
                    {"item_key": "home-a", "numero": "1.2", "descricao": description,
                     "unidade": "MÊS/CONJUNTO", "quantidade": None, "incluir_na_pesquisa": True},
                    {"item_key": "home-b", "numero": "7", "descricao": "Limpeza predial",
                     "unidade": "m²", "quantidade": 250, "incluir_na_pesquisa": True},
                    {"item_key": "home-c", "numero": "8", "descricao": description,
                     "unidade": None, "quantidade": None, "incluir_na_pesquisa": False},
                ]},
            }, ensure_ascii=False),
        )
        db.add(workspace)
        db.flush()
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id, numero_controle_pncp="source-5347", title="Fonte 5347",
        )
        db.add(candidate)
        db.commit()
        referentials = ReferentialRevisionService(CandidateDecisionService())
        referentials.confirm_revision(db, workspace.id, "rev-1", actor="test")
        yield db, workspace, candidate, referentials, PriceEvidenceService()
    engine.dispose()


def test_targets_preserve_confirmed_home_items_duplicates_and_participation(reference_case):
    db, workspace, _, referentials, _ = reference_case
    targets = referentials.targets(db, workspace.id, "rev-1")

    assert targets == [
        {"key": "rev-1:item:1", "description": "Manutenção preventiva e corretiva do conjunto de dois elevadores, com peças.",
         "unit": "MÊS/CONJUNTO", "quantity": None, "kind": "item", "included": True, "numero": "1.2"},
        {"key": "rev-1:item:2", "description": "Limpeza predial", "unit": "m²", "quantity": 250,
         "kind": "item", "included": True, "numero": "7"},
        {"key": "rev-1:item:3", "description": "Manutenção preventiva e corretiva do conjunto de dois elevadores, com peças.",
         "unit": None, "quantity": None, "kind": "item", "included": False, "numero": "8"},
    ]
    workspace.criterios_json = '{"objeto":"Rascunho ainda não confirmado"}'
    db.commit()
    assert referentials.targets(db, workspace.id, "rev-1") == targets
    assert referentials.require_target(db, workspace.id, "rev-1", "rev-1:item:1") == targets[0]
    with pytest.raises(ValueError, match="particip|inclu"):
        referentials.require_target(db, workspace.id, "rev-1", "rev-1:item:3")
    with pytest.raises(ValueError):
        referentials.require_target(db, workspace.id, "rev-1", "rev-2:item:1")
    with pytest.raises(ValueError):
        referentials.targets(db, workspace.id, "rev-inexistente")


@pytest.mark.parametrize("integrated", [False, True])
def test_scope_target_requires_confirmed_scope_and_never_invents_unit_or_quantity(reference_case, integrated):
    db, workspace, _, referentials, _ = reference_case
    criteria = json.loads(workspace.criterios_json)
    reference = criteria["entry_reference"]
    if integrated:
        # Explicit metadata in the confirmed revision, never inferred from a name.
        reference["comparison_scope"] = "integrated_scope"
    else:
        reference["itens"] = []
    workspace.criterios_json = json.dumps(criteria, ensure_ascii=False)
    referentials.confirm_revision(db, workspace.id, "rev-2", actor="test")

    target = referentials.require_target(db, workspace.id, "rev-2", "rev-2:scope")
    assert target["key"] == "rev-2:scope"
    assert target["description"] == "Elevadores e limpeza predial"
    assert target["kind"] == "integrated_scope"
    assert target["unit"] is None
    assert target["quantity"] is None
    assert target["included"] is True
    with pytest.raises(ValueError):
        referentials.require_target(db, workspace.id, "rev-2", "rev-2:item:1")
    # The predecessor still has independent rows; mutable edits did not rewrite it.
    assert len(referentials.targets(db, workspace.id, "rev-1")) == 3


def observe(service, db, workspace, candidate, *, item="elevadores", unit="MÊS/CONJUNTO", value=3200, basis="homologated", source="fonte-5347"):
    return service.create_observation(
        db, workspace.id, candidate.id,
        source_identity=source, source_document_id="contrato__4", item_key=item,
        description="Manutenção do conjunto de dois elevadores" if item == "elevadores" else "Limpeza predial",
        unit=unit, quantity=None, unit_price=value, total_price=96000 if item == "elevadores" else None,
        price_basis=basis, evidence_quote="Dois elevadores: R$3.200/mês, R$38.400/ano, R$96.000/30 meses.",
        verification_state="verified",
    )


def assess(service, db, workspace, observation, *, target=None, score=95, relation="same_basis"):
    fields = {} if target is None else {"reference_target_key": target}
    return service.assess_comparability(
        db, workspace.id, observation.id, referential_revision="rev-1", score=score,
        rationale="Descrição, unidade e escopo confrontados com o alvo.", price_basis_relation=relation,
        **fields,
    )


def test_populations_isolate_targets_before_latest_selection_and_source_deduplication(reference_case):
    db, workspace, candidate, _, service = reference_case
    elevators = observe(service, db, workspace, candidate)
    cleaning = observe(service, db, workspace, candidate, item="limpeza", unit="m²", value=12)
    legacy = observe(service, db, workspace, candidate, item="legacy", unit="UN", value=9999)
    a = assess(service, db, workspace, elevators, target="rev-1:item:1")
    assess(service, db, workspace, elevators, target="rev-1:item:2", score=20)
    b = assess(service, db, workspace, cleaning, target="rev-1:item:2")
    assess(service, db, workspace, cleaning, target="rev-1:item:1", score=20)
    assess(service, db, workspace, legacy)

    for key, expected_id, value in [("rev-1:item:1", a.id, 3200.0), ("rev-1:item:2", b.id, 12.0)]:
        rows = service.list_assessments(db, workspace.id, referential_revision="rev-1", reference_target_key=key)
        assert len(rows) == 2
        assert {row.reference_target_key for row in rows} == {key}
        status = service.collection_status(db, workspace.id, "rev-1", reference_target_key=key)
        assert status["reference_target_key"] == key
        assert status["direct_observations"] == 1
        assert status["minimum_met"] is False
        projection = service.report_projection(db, workspace.id, referential_revision="rev-1", reference_target_key=key)
        assert projection["reference_target_key"] == key
        assert projection["primary_values"] == [value]
        assert projection["primary_values_by_basis"]["homologated"] == [value]
        assert len(projection["observations"]) == 1
        assert projection["observations"][0]["assessment"]["id"] == expected_id
        assert projection["observations"][0]["assessment"]["reference_target_key"] == key

    # No filter retains the historical latest-per-observation interpretation.
    assert service.report_projection(db, workspace.id, referential_revision="rev-1")["primary_values"] == [9999.0]
    assert "reference_target_key" not in service.observation_payload(elevators)
    assert service.observation_payload(elevators)["quantity"] is None
    assert service.observation_payload(elevators)["unit_price"] == 3200.0


def test_transformation_inherits_assessment_target_without_changing_joint_elevator_price(reference_case):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    a = assess(service, db, workspace, observation, target="rev-1:item:1", relation="derived_from_global")
    transformation = service.create_price_basis_transformation(
        db, workspace.id, observation_id=observation.id, assessment_id=a.id,
        relation="derived_from_global", source_basis="30 meses do conjunto", target_basis="mês do conjunto de dois elevadores",
        source_value_field="total_price", divisors=[{
            "name": "prazo", "value": 30, "unit": "meses",
            "evidence": {"quote": observation.evidence_quote, "verification_state": "verified"},
        }], rationale="Expor o preço mensal do mesmo conjunto.", provenance="fonte 5347",
    )
    assess(service, db, workspace, observation, target="rev-1:item:2", score=20, relation="unclear")

    payload = service.transformation_payload(transformation)
    assert payload["reference_target_key"] == "rev-1:item:1"
    assert payload["formula"] == "96000 / 30"
    assert payload["result"] == 3200.0
    assert [row.id for row in service.list_price_basis_transformations(
        db, workspace.id, referential_revision="rev-1", reference_target_key="rev-1:item:1",
    )] == [transformation.id]
    assert service.list_price_basis_transformations(
        db, workspace.id, referential_revision="rev-1", reference_target_key="rev-1:item:2",
    ) == []
    projection = service.report_projection(db, workspace.id, referential_revision="rev-1", reference_target_key="rev-1:item:1")
    assert projection["primary_values"] == [3200.0]
    assert projection["observations"][0]["transformation"]["reference_target_key"] == "rev-1:item:1"
    assert service.select_primary_sample(db, workspace.id, "rev-1", reference_target_key="rev-1:item:2") == []
    assert service.observation_payload(observation)["total_price"] == 96000.0
    assert service.observation_payload(observation)["unit_price"] == 3200.0


def test_scoped_freeze_rejects_other_and_unscoped_assessments_and_remains_reproducible(reference_case):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    a = assess(service, db, workspace, observation, target="rev-1:item:1")
    b = assess(service, db, workspace, observation, target="rev-1:item:2", score=20)
    legacy = assess(service, db, workspace, observation)

    for foreign_id in (b.id, legacy.id):
        with pytest.raises(ValueError, match="reference_target_key"):
            service.freeze_sample(db, workspace.id, [a.id, foreign_id], referential_revision="rev-1", reference_target_key="rev-1:item:1")
    report = service.freeze_sample(
        db, workspace.id, [a.id], referential_revision="rev-1", reference_target_key="rev-1:item:1",
    )
    frozen = service.get_frozen_sample(db, workspace.id, report.id, reference_target_key="rev-1:item:1")
    assert frozen["reference_target_key"] == "rev-1:item:1"
    assert frozen["statistics_result"]["reference_target_key"] == "rev-1:item:1"
    assert frozen["entries"][0]["assessment"]["reference_target_key"] == "rev-1:item:1"
    assert frozen["projection"]["reference_target_key"] == "rev-1:item:1"
    assert frozen["projection"]["collection"]["reference_target_key"] == "rev-1:item:1"
    assert frozen["projection"]["primary_values_by_basis"]["homologated"] == [3200.0]
    assert frozen["projection"]["research_quantity"] is None
    assert frozen["projection"]["estimated_total"] is None

    assess(service, db, workspace, observation, target="rev-1:item:1", score=20)
    assert service.report_projection(db, workspace.id, referential_revision="rev-1", reference_target_key="rev-1:item:1")["primary_values"] == []
    assert service.get_frozen_sample(db, workspace.id, report.id) == frozen
    with pytest.raises(ValueError, match="reference_target_key"):
        service.get_frozen_sample(db, workspace.id, report.id, reference_target_key="rev-1:item:2")


@pytest.fixture()
def target_client(reference_case):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.price_evidence_endpoints import router
    from app.db.session import get_db

    db, *_ = reference_case
    app = FastAPI()
    app.include_router(router)

    def test_db():
        yield db

    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as client:
        yield client


def test_http_propagates_target_through_assessment_projection_summary_and_frozen_sample(reference_case, target_client):
    db, workspace, candidate, _, service = reference_case
    client = target_client
    observation = observe(service, db, workspace, candidate)
    cleaning = observe(service, db, workspace, candidate, item="limpeza", unit="m²", value=12)
    root = f"/api/workspace/{workspace.id}"
    response = client.post(f"{root}/price-observations/{observation.id}/assessments", json={
        "referential_revision": "rev-1", "reference_target_key": "rev-1:item:1", "score": 95,
        "rationale": "Preço mensal do conjunto de dois elevadores.",
    })
    assert response.status_code == 200, response.text
    assert response.json()["reference_target_key"] == "rev-1:item:1"
    a_id = response.json()["id"]
    assess(service, db, workspace, cleaning, target="rev-1:item:2")
    params = {"referential_revision": "rev-1", "reference_target_key": "rev-1:item:1"}
    summary = client.get(f"{root}/price-evidence/summary", params=params)
    assert summary.status_code == 200, summary.text
    assert summary.json()["direct_observations"] == 1
    assert summary.json()["reference_target_key"] == "rev-1:item:1"
    projection = client.get(f"{root}/price-evidence/report", params=params)
    assert projection.status_code == 200, projection.text
    assert projection.json()["primary_values"] == [3200.0]
    assert projection.json()["primary_values_by_basis"]["homologated"] == [3200.0]

    frozen = client.post(f"{root}/price-evidence/freeze", json={**params, "assessment_ids": [a_id]})
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["reference_target_key"] == "rev-1:item:1"
    report_id = frozen.json()["report_id"]
    replay = client.get(f"{root}/price-evidence/frozen/{report_id}", params={"reference_target_key": "rev-1:item:1"})
    assert replay.status_code == 200, replay.text
    assert replay.json() == frozen.json()
    mismatch = client.get(f"{root}/price-evidence/frozen/{report_id}", params={"reference_target_key": "rev-1:item:2"})
    assert mismatch.status_code in {404, 422}


def test_new_assessment_requires_confirmed_target_while_legacy_unscoped_rows_remain_readable(reference_case, target_client):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    root = f"/api/workspace/{workspace.id}"

    missing = target_client.post(f"{root}/price-observations/{observation.id}/assessments", json={
        "referential_revision": "rev-1", "score": 95,
        "rationale": "Tentativa sem alvo confirmado.",
    })
    assert missing.status_code == 422

    legacy = assess(service, db, workspace, observation)
    rows = service.list_assessments(db, workspace.id, observation.id, referential_revision="rev-1")
    assert any(row.id == legacy.id and row.reference_target_key is None for row in rows)


def test_current_projection_requires_target_and_ignores_free_policy_inputs(reference_case, target_client):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    assess(service, db, workspace, observation, target="rev-1:item:1")
    root = f"/api/workspace/{workspace.id}/price-evidence"

    unscoped = target_client.get(f"{root}/report", params={
        "referential_revision": "rev-1",
        "estimated_supplement_authorized": True,
        "research_quantity": 999,
    })
    assert unscoped.status_code == 422

    scoped = target_client.get(f"{root}/report", params={
        "referential_revision": "rev-1",
        "reference_target_key": "rev-1:item:1",
        "estimated_supplement_authorized": True,
        "research_quantity": 999,
    })
    assert scoped.status_code == 200, scoped.text
    assert scoped.json()["research_quantity"] is None
    assert scoped.json()["estimated_total"] is None
    assert scoped.json()["collection"]["estimated_supplement_authorized"] is False


def test_http_filters_assessment_and_transformation_lists_by_exact_target(reference_case, target_client):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    a = assess(service, db, workspace, observation, target="rev-1:item:1", relation="derived_from_global")
    assess(service, db, workspace, observation, target="rev-1:item:2", score=20)
    assess(service, db, workspace, observation)
    transformation = service.create_price_basis_transformation(
        db, workspace.id, observation_id=observation.id, assessment_id=a.id,
        relation="derived_from_global", source_basis="30 meses do conjunto", target_basis="mês/conjunto",
        source_value_field="total_price", divisors=[{
            "name": "prazo", "value": 30,
            "evidence": {"quote": observation.evidence_quote, "verification_state": "verified"},
        }], rationale="Valor mensal documentado.", provenance="fonte 5347",
    )
    root = f"/api/workspace/{workspace.id}"
    params = {"referential_revision": "rev-1", "reference_target_key": "rev-1:item:1"}
    rows = target_client.get(f"{root}/price-observations/{observation.id}/assessments", params=params)
    assert rows.status_code == 200, rows.text
    assert [row["id"] for row in rows.json()["assessments"]] == [a.id]
    rows = target_client.get(f"{root}/price-basis-transformations", params=params)
    assert rows.status_code == 200, rows.text
    assert [row["id"] for row in rows.json()["transformations"]] == [transformation.id]
    assert rows.json()["transformations"][0]["reference_target_key"] == "rev-1:item:1"
    rows = target_client.get(f"{root}/price-basis-transformations", params={**params, "reference_target_key": "rev-1:item:2"})
    assert rows.status_code == 200, rows.text
    assert rows.json()["transformations"] == []


@pytest.mark.parametrize("key", ["rev-1:item:3", "rev-2:item:1", "rev-1:item:99", ""])
def test_http_rejects_nonparticipating_or_foreign_targets_without_creating_assessments(reference_case, target_client, key):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    root = f"/api/workspace/{workspace.id}"
    response = target_client.post(f"{root}/price-observations/{observation.id}/assessments", json={
        "referential_revision": "rev-1", "reference_target_key": key, "score": 95,
        "rationale": "Não deve admitir o alvo inválido.",
    })
    assert response.status_code == 422, response.text
    assert service.list_assessments(db, workspace.id, observation.id) == []
    for endpoint in [f"price-observations/{observation.id}/assessments", "price-basis-transformations", "price-evidence/report", "price-evidence/summary"]:
        response = target_client.get(f"{root}/{endpoint}", params={"referential_revision": "rev-1", "reference_target_key": key})
        assert response.status_code in {404, 422}, response.text


def test_http_cannot_promote_unverified_evidence_by_assessing_a_valid_target(reference_case, target_client):
    db, workspace, candidate, _, service = reference_case
    root = f"/api/workspace/{workspace.id}"
    observation = target_client.post(f"{root}/price-observations", json={
        "candidate_id": candidate.id, "source_identity": "unverified-5347", "item_key": "conjunto",
        "description": "Conjunto de dois elevadores", "unit": "mês/conjunto", "unit_price": 3200,
        "evidence_quote": "Conjunto por R$3.200 mensais.",
    })
    assert observation.status_code == 200, observation.text
    observation_id = observation.json()["id"]
    assessment = target_client.post(f"{root}/price-observations/{observation_id}/assessments", json={
        "referential_revision": "rev-1", "reference_target_key": "rev-1:item:1", "score": 100,
        "rationale": "Afirmação do cliente não verifica a fonte.", "evidence_satisfied": True,
        "eligible_for_statistics": True,
    })
    assert assessment.status_code == 200, assessment.text
    assert assessment.json()["evidence_satisfied"] is False
    assert assessment.json()["eligible_for_statistics"] is False
    assert service.collection_status(db, workspace.id, "rev-1", reference_target_key="rev-1:item:1")["direct_observations"] == 0


def test_estimated_fallback_and_basis_statistics_stay_inside_target_population(reference_case):
    db, workspace, candidate, _, service = reference_case
    for key, item, unit, homologated, estimated in [
        ("rev-1:item:1", "elevadores", "mês/conjunto", 3200, 3400),
        ("rev-1:item:2", "limpeza", "m²", 12, 14),
    ]:
        for basis, value, source in [("homologated", homologated, "source-a"), ("estimated", estimated, "source-b")]:
            observation = observe(service, db, workspace, candidate, item=item, unit=unit, value=value, basis=basis, source=source)
            assess(service, db, workspace, observation, target=key)
        before = service.report_projection(db, workspace.id, referential_revision="rev-1", reference_target_key=key)
        assert before["primary_values"] == [float(homologated)]
        after = service.report_projection(
            db,
            workspace.id,
            referential_revision="rev-1",
            reference_target_key=key,
            estimated_supplement_authorized=True,
        )
        assert after["primary_values"] == [float(homologated), float(estimated)]
        assert after["primary_values_by_basis"] == {"homologated": [float(homologated)], "estimated": [float(estimated)]}
        assert after["collection"]["direct_observations"] == 2
