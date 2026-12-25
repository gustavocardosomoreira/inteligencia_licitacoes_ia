"""Reference targets are revision-owned; source observations stay neutral."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.issued_report_service import IssuedReportService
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


def test_populations_isolate_targets_before_latest_selection_and_source_deduplication(reference_case, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    elevators = observe(service, db, workspace, candidate)
    cleaning = observe(service, db, workspace, candidate, item="limpeza", unit="m²", value=12)
    legacy = observe(service, db, workspace, candidate, item="legacy", unit="UN", value=9999)
    a = qualitative_assessment(service, db, workspace.id, elevators.id, "rev-1", "rev-1:item:1")
    qualitative_assessment(service, db, workspace.id, elevators.id, "rev-1", "rev-1:item:2", use="fora")
    b = qualitative_assessment(service, db, workspace.id, cleaning.id, "rev-1", "rev-1:item:2")
    qualitative_assessment(service, db, workspace.id, cleaning.id, "rev-1", "rev-1:item:1", use="fora")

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
        primary = [row for row in projection["observations"] if row["primary_sample"]]
        assert [row["assessment"]["id"] for row in primary] == [expected_id]
        assert {row["assessment"]["reference_target_key"] for row in projection["observations"]} == {key}

    assert legacy.id not in {row.observation_id for row in service.list_assessments(db, workspace.id)}
    assert "reference_target_key" not in service.observation_payload(elevators)
    assert service.observation_payload(elevators)["quantity"] is None
    assert service.observation_payload(elevators)["unit_price"] == 3200.0


def test_transformation_inherits_assessment_target_without_changing_joint_elevator_price(reference_case, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    a = qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", "rev-1:item:1", relation="derivada_global")
    transformation = service.create_price_basis_transformation(
        db, workspace.id, observation_id=observation.id, assessment_id=a.id,
        relation="derived_from_global", source_basis="30 meses do conjunto", target_basis="mês do conjunto de dois elevadores",
        source_value_field="total_price", divisors=[{
            "name": "prazo", "value": 30, "unit": "meses",
            "evidence": {"quote": observation.evidence_quote, "verification_state": "verified"},
        }], rationale="Expor o preço mensal do mesmo conjunto.", provenance="fonte 5347",
    )
    qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", "rev-1:item:2", use="fora", relation="incerta")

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


def test_http_propagates_target_through_assessment_projection_and_summary(reference_case, target_client, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    client = target_client
    observation = observe(service, db, workspace, candidate)
    cleaning = observe(service, db, workspace, candidate, item="limpeza", unit="m²", value=12)
    root = f"/api/workspace/{workspace.id}"
    first = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-1", "rev-1:item:1",
    )
    qualitative_assessment(service, db, workspace.id, cleaning.id, "rev-1", "rev-1:item:2")
    assessments = client.get(
        f"{root}/price-observations/{observation.id}/assessments",
        params={"referential_revision": "rev-1", "reference_target_key": "rev-1:item:1"},
    )
    assert assessments.status_code == 200
    assert [item["id"] for item in assessments.json()["assessments"]] == [first.id]
    params = {"referential_revision": "rev-1", "reference_target_key": "rev-1:item:1"}
    summary = client.get(f"{root}/price-evidence/summary", params=params)
    assert summary.status_code == 200, summary.text
    assert summary.json()["direct_observations"] == 1
    assert summary.json()["reference_target_key"] == "rev-1:item:1"
    projection = client.get(f"{root}/price-evidence/report", params=params)
    assert projection.status_code == 200, projection.text
    assert projection.json()["primary_values"] == [3200.0]
    assert projection.json()["primary_values_by_basis"]["homologated"] == [3200.0]



def test_current_projection_requires_target_and_ignores_free_policy_inputs(reference_case, target_client, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", "rev-1:item:1")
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


def test_http_filters_assessment_and_transformation_lists_by_exact_target(reference_case, target_client, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    observation = observe(service, db, workspace, candidate)
    a = qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", "rev-1:item:1", relation="derivada_global")
    qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", "rev-1:item:2", use="fora")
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
    for endpoint in [f"price-observations/{observation.id}/assessments", "price-basis-transformations", "price-evidence/report", "price-evidence/summary"]:
        response = target_client.get(f"{root}/{endpoint}", params={"referential_revision": "rev-1", "reference_target_key": key})
        assert response.status_code in {404, 422}, response.text


def test_http_created_observation_remains_ineligible_with_qualitative_assessment(reference_case, target_client, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    root = f"/api/workspace/{workspace.id}"
    observation = target_client.post(f"{root}/price-observations", json={
        "candidate_id": candidate.id, "source_identity": "unverified-5347", "item_key": "conjunto",
        "description": "Conjunto de dois elevadores", "unit": "mês/conjunto", "unit_price": 3200,
        "evidence_quote": "Conjunto por R$3.200 mensais.",
    })
    assert observation.status_code == 200, observation.text
    observation_id = observation.json()["id"]
    assessment = qualitative_assessment(
        service, db, workspace.id, observation_id, "rev-1", "rev-1:item:1",
    )
    assert assessment.evidence_satisfied is False
    assert assessment.eligible_for_statistics is False
    assert service.collection_status(db, workspace.id, "rev-1", reference_target_key="rev-1:item:1")["direct_observations"] == 0


def test_estimated_fallback_and_basis_statistics_stay_inside_target_population(reference_case, qualitative_assessment):
    db, workspace, candidate, _, service = reference_case
    for key, item, unit, homologated, estimated in [
        ("rev-1:item:1", "elevadores", "mês/conjunto", 3200, 3400),
        ("rev-1:item:2", "limpeza", "m²", 12, 14),
    ]:
        for basis, value, source in [("homologated", homologated, "source-a"), ("estimated", estimated, "source-b")]:
            observation = observe(service, db, workspace, candidate, item=item, unit=unit, value=value, basis=basis, source=source)
            qualitative_assessment(service, db, workspace.id, observation.id, "rev-1", key)
        before = service.report_projection(db, workspace.id, referential_revision="rev-1", reference_target_key=key)
        assert before["primary_values"] == []
        assert before["primary_blockers"][0]["reason"] == "estimated_before_explicit_supplementation"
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



def test_formal_removal_preserves_price_evidence_and_issued_report_history(
    reference_case, target_client, qualitative_assessment, monkeypatch, tmp_path,
):
    from app.api.workspace_endpoints import router as workspace_router

    db, workspace, candidate, _, service = reference_case
    client = target_client
    client.app.include_router(workspace_router)
    root = f"/api/workspace/{workspace.id}"
    observation = observe(service, db, workspace, candidate)
    assessment = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-1", "rev-1:item:1",
    )
    params = {"referential_revision": "rev-1", "reference_target_key": "rev-1:item:1"}
    report_path = root + "/price-evidence/report"
    issued_path = root + "/relatorio/pdfs-emitidos"
    observation_path = root + f"/price-observations/{observation.id}"
    monkeypatch.setattr(
        "app.services.issued_report_service.default_issued_report_storage_dir",
        lambda workspace_id: tmp_path / workspace_id,
    )
    pdf_bytes = b"%PDF-1.7\nOriginal issued report fixture"
    issued = IssuedReportService().record_pdf(
        db, workspace.id, pdf_bytes, filename="pesquisa.pdf", media_type="application/pdf",
        query=params, context=params,
    )

    def read(path, **kwargs):
        response = client.get(path, **kwargs)
        assert response.status_code == 200, response.text
        return response.json()

    history = read(root + "/referential-revisions")
    original_observation = read(observation_path)
    historical = read(report_path, params=params)
    original_assessments = read(observation_path + "/assessments", params=params)
    assert historical["primary_values"] == [3200.0]
    assert [row["id"] for row in original_assessments["assessments"]] == [assessment.id]
    assert read(issued_path) == [issued]

    # Remove the first target. The remaining item now occupies position 1, but
    # its successor key must not acquire the predecessor's evidence or judgment.
    proposal = json.loads(workspace.criterios_json)
    proposal["entry_reference"]["itens"].pop(0)
    assert read(report_path, params=params) == historical
    confirmed = client.post(root + "/referential-revisions/confirm", json={
        "base_revision": "rev-1", "command_id": "remove-first-target",
        "descricao_necessidade": workspace.descricao_necessidade, "criterios": proposal,
    })
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json() == {"revision_id": "rev-2", "changed": True}
    targets = read(root + "/price-evidence/targets")
    assert targets["referential_revision"] == "rev-2"
    assert targets["targets"][0]["key"] == "rev-2:item:1"
    assert targets["targets"][0]["description"] == "Limpeza predial"
    current_params = {"referential_revision": "rev-2", "reference_target_key": "rev-2:item:1"}
    current = read(report_path, params=current_params)
    assert current["primary_values"] == []
    assert read(observation_path + "/assessments", params=current_params)["assessments"] == []
    assert read(report_path, params=params)["primary_values"] == [3200.0]
    assert read(observation_path + "/assessments", params=params) == original_assessments
    assert read(observation_path) == original_observation
    assert read(root + "/referential-revisions")[:1] == history
    assert read(issued_path) == [issued]
    downloaded = client.get(issued_path + f"/{issued['id']}/download")
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == pdf_bytes
