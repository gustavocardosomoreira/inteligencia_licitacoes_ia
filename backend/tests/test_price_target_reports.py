"""Report/API contracts use the confirmed target and the canonical price population."""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pdfplumber
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import price_evidence_endpoints, workspace_endpoints
from app.db.model_registry import register_all_models
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.price_research import PriceResearchCases
from app.price_research.search_state import PriceSearchState
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.report_service import ReportService
from app.workspace_core import AuthorizationDenied, PermitAllAuthorizationPolicy, ReferentialRevisionService


@pytest.fixture
def report_case(qualitative_assessment):
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    register_all_models()
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        workspace = Workspace(
            descricao_necessidade="Elevadores e limpeza predial",
            criterios_json=json.dumps({"entry_reference": {"itens": [
                {"descricao": "Manutenção dos dois elevadores", "unidade": "MÊS/CONJUNTO",
                 "quantidade": 30, "incluir_na_pesquisa": True},
                {"descricao": "Limpeza predial", "unidade": "m²", "quantidade": None,
                 "incluir_na_pesquisa": True},
                {"descricao": "Item fora da pesquisa", "incluir_na_pesquisa": False},
            ]}}, ensure_ascii=False),
        )
        db.add(workspace)
        db.flush()
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id, numero_controle_pncp="fonte-5347", title="Fonte de preços",
        )
        db.add(candidate)
        db.commit()
        referentials = ReferentialRevisionService(CandidateDecisionService())
        referentials.confirm_revision(db, workspace.id, "rev-1", actor="test")
        evidence = PriceEvidenceService()

        def add_price(target, value, *, source=None, basis="homologated", use="principal"):
            observation = evidence.create_observation(
                db, workspace.id, candidate.id, source_identity=source or f"fonte-{target}",
                item_key=f"source-item-{target}", description=f"Preço {target}",
                source_document_id=f"document-{target}", source_document_name=f"Contrato {target}",
                unit="MÊS/CONJUNTO" if target == 1 else "m²", quantity=2,
                unit_price=value, total_price=value * 2, price_basis=basis,
                evidence_quote=f"Preço unitário {value}", verification_state="verified",
            )
            assessment = None
            if target:
                assessment = qualitative_assessment(
                    evidence, db, workspace.id, observation.id, "rev-1",
                    f"rev-1:item:{target}", use=use,
                )
            return observation, assessment

        first = add_price(1, 3200)
        second = add_price(2, 12)
        add_price(None, 99999, source="legado")
        reports = ReportService(price_evidence_service=evidence)
        cases = PriceResearchCases(evidence, PermitAllAuthorizationPolicy(), referentials, reports=reports)
        app = FastAPI()
        app.include_router(workspace_endpoints.router)
        app.include_router(price_evidence_endpoints.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[workspace_endpoints.get_price_report_cases] = lambda: cases
        app.dependency_overrides[price_evidence_endpoints.get_price_research_cases] = lambda: cases
        yield SimpleNamespace(
            db=db, workspace=workspace, candidate=candidate, evidence=evidence, reports=reports,
            referentials=referentials, client=TestClient(app), add_price=add_price,
            first=first, second=second,
        )
    engine.dispose()


def test_compiled_report_isolates_target_sources_and_uses_confirmed_quantity(report_case):
    case = report_case
    for key, value, quantity, total, source in [
        ("rev-1:item:1", 3200, 30, 96000, "fonte-1"),
        ("rev-1:item:2", 12, None, None, "fonte-2"),
    ]:
        report = case.reports.compilar_dados_candidatos(
            case.db, case.workspace.id, reference_target_key=key, research_quantity=7,
        )
        projection = report["price_evidence"]
        assert projection["primary_values"] == [value]
        assert projection["research_quantity"] == quantity
        assert projection["estimated_total"] == total
        assert projection["reference_target"]["key"] == key
        assert {row["source_identity"] for row in report["itens_tabela"]} == {source}
        assert {row["source_identity"] for row in report["evidencias_citacoes"]} == {source}
        assert report["itens_tabela"][0]["reference_target_key"] == key
        assert report["itens_tabela"][0]["preco_coletado"] == value
        assert report["itens_tabela"][0]["preco_comparavel"] == value


@pytest.mark.parametrize("route", ["preview", "export"])
def test_report_http_carries_target_and_confirmed_quantity_to_json(report_case, route):
    case = report_case
    for key, value, quantity, total, source in [
        ("rev-1:item:1", 3200, 30, 96000, "fonte-1"),
        ("rev-1:item:2", 12, None, None, "fonte-2"),
    ]:
        response = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/{route}", json={
            "reference_target_key": key, "format": "json",
        })
        assert response.status_code == 200, response.text
        report = response.json()
        assert report["reference_target_key"] == key
        assert report["reference_target"]["key"] == key
        assert report["research_quantity"] == quantity
        assert report["research_unit"] == report["reference_target"]["unit"]
        assert report["estimated_total"] == total
        assert report["estatisticas"]["referencia_recomendada"] == value
        assert report["collection"]["direct_observations"] == 1
        assert report["collection"]["minimum_direct_observations"] == 3
        assert report["collection"]["target_direct_observations"] == 5
        assert report["research_result"] == "insufficient_sample"
        assert {row["source_identity"] for row in report["itens_tabela"]} == {source}
        assert {row["source_identity"] for row in report["evidencias_citacoes"]} == {source}


def test_report_preserves_sample_criteria_and_warns_only_when_an_applied_phrase_changed(
    report_case, monkeypatch, tmp_path,
):
    case = report_case
    monkeypatch.setattr("app.services.issued_report_service.default_issued_report_storage_dir", lambda _: str(tmp_path))
    root = f"/api/workspace/{case.workspace.id}"
    target = "rev-1:item:1"
    request = {"reference_target_key": target}
    observation, assessment = case.first
    applied = "Elevadores com até cinco paradas."
    unused = "Limpeza com materiais fornecidos."

    def save_criteria(text, expected):
        response = case.client.put(root + "/analysis-criteria", json={"text": text, "expected_version": expected})
        assert response.status_code == 200, response.text

    def preview(**options):
        response = case.client.post(root + "/relatorio/preview", json={**request, **options})
        assert response.status_code == 200, response.text
        return response.json()

    save_criteria(f"{applied}\n{unused}", 0)
    legacy = preview()["analysis_criteria"]
    assert legacy["applied"] == []
    assert legacy["unknown_assessment_ids"] == [assessment.id]

    evaluation = case.evidence.assessment_payload(assessment)["qualitative"]
    case.evidence.assess_qualitative(
        case.db, case.workspace.id, observation.id,
        referential_revision="rev-1", reference_target_key=target, supersedes=assessment.id,
        evaluation={**evaluation, "analysis_criteria": {"version": 1, "phrases": [applied]}},
    )
    initial = preview()["analysis_criteria"]
    assert initial["applied"] == [{"version": 1, "phrases": [applied], "assessment_ids": [assessment.id]}]
    assert initial["unknown_assessment_ids"] == []
    assert initial["review_observation_ids"] == []
    assert preview(report_observation_ids=[])["analysis_criteria"]["applied"] == []

    save_criteria(f"{applied}\nLimpeza sem materiais.", 1)
    unaffected = preview()
    assert unaffected["analysis_criteria"] == initial
    assert unaffected["estatisticas"]["referencia_recomendada"] == 3200

    save_criteria("Elevadores com até quatro paradas.", 2)
    changed = preview()
    assert changed["analysis_criteria"]["applied"] == initial["applied"]
    assert changed["analysis_criteria"]["review_observation_ids"] == [observation.id]
    assert changed["estatisticas"]["referencia_recomendada"] == 3200
    assert preview(reference_target_key="rev-1:item:2")["analysis_criteria"]["review_observation_ids"] == []

    pdf = case.client.post(root + "/relatorio/export", json={**request, "format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    with pdfplumber.open(io.BytesIO(pdf.content)) as document:
        text = "\n".join(page.extract_text() or "" for page in document.pages)
    assert applied in text
    assert "até quatro paradas" not in text
    assert unused not in text
    assert "Confira o efeito da mudança" in text
    report_id = pdf.headers["X-Issued-Report-Id"]
    save_criteria("", 3)
    history = case.client.get(root + "/relatorio/pdfs-emitidos").json()
    assert history[0]["context"]["analysis_criteria"] == changed["analysis_criteria"]
    download = case.client.get(root + f"/relatorio/pdfs-emitidos/{report_id}/download")
    assert download.content == pdf.content


def test_research_read_http_exposes_confirmed_targets_and_scoped_collection(report_case):
    case = report_case
    root = f"/api/workspace/{case.workspace.id}/price-evidence"
    response = case.client.get(f"{root}/targets")
    assert response.status_code == 200, response.text
    targets = response.json()
    assert targets["status"] == "sucesso"
    assert targets["referential_revision"] == "rev-1"
    assert [(row["key"], row["included"]) for row in targets["targets"]] == [
        ("rev-1:item:1", True), ("rev-1:item:2", True), ("rev-1:item:3", False),
    ]
    response = case.client.get(f"{root}/research-state", params={
        "reference_target_key": "rev-1:item:2", "candidate_id": case.candidate.id,
        "observation_id": case.second[0].id,
    })
    assert response.status_code == 200, response.text
    state = response.json()
    assert state["collection"]["direct_observations"] == 1
    assert state["collection"]["below_minimum"] is True
    assert state["observations"][0]["id"] == case.second[0].id
    assert state["observations"][0]["unit_price"] == 12
    assert set(state["collections"]) == {"rev-1:item:2"}


@pytest.mark.parametrize("count,result", [(0, "insufficient_sample"), (1, "insufficient_sample"),
                                         (3, "minimum_with_limitation"), (4, "minimum_with_limitation"), (5, "target_met")])
def test_deterministic_narrative_preserves_sample_and_collection_outcome(report_case, count, result):
    case = report_case
    if not count:
        # Supersede the assessment without modifying immutable history.
        evaluation = case.evidence.assessment_payload(case.first[1])["qualitative"]
        case.evidence.assess_qualitative(
            case.db, case.workspace.id, case.first[0].id,
            referential_revision="rev-1", reference_target_key="rev-1:item:1",
            evaluation={**evaluation, "uso": "fora", "justificativa": "Fora da seleção."},
            supersedes=case.first[1].id,
        )
    for index in range(1, count):
        case.add_price(1, 3200, source=f"elevador-{index}")
    response = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/preview", json={
        "reference_target_key": "rev-1:item:1", **({"candidate_ids": []} if not count else {}),
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["estatisticas"]["quantidade_amostras"] == count
    assert len(data["itens_tabela"]) == max(count, 1)
    assert data["research_result"] == result
    assert data["research_quantity"] == 30
    assert data["estimated_total"] == (96000 if count else None)
    assert "aprov" not in data["parecer_tecnico_auditavel"].lower()
    assert "garant" not in data["parecer_tecnico_auditavel"].lower()
    assert "exequib" not in data["parecer_tecnico_auditavel"].lower()
    if count < 5:
        assert data["limitation"]
    if not count:
        assert "R$ 0" not in data["parecer_tecnico_auditavel"]
    repeated = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/preview", json={
        "reference_target_key": "rev-1:item:1", **({"candidate_ids": []} if not count else {}),
    })
    assert repeated.status_code == 200
    for key in ("sintese_executiva", "parecer_tecnico_auditavel", "boas_praticas_alertas", "estatisticas"):
        assert repeated.json()[key] == data[key]


def test_explicit_target_uses_real_estimated_route_receipt_not_caller_policy_flag(report_case):
    case = report_case
    case.add_price(1, 4000, source="estimado-publicado", basis="estimated")
    PriceSearchState.record(case.db, case.workspace.id, "rev-1", "rev-1:item:2", query="limpeza", actor="test", result={
        "status": "estimated_search", "searches": [{"query": "limpeza", "basis": "estimated"}],
    })
    before = case.reports.compilar_dados_candidatos(
        case.db, case.workspace.id, reference_target_key="rev-1:item:1",
    )["price_evidence"]
    assert before["primary_values"] == []
    assert before["primary_blockers"][0]["reason"] == "estimated_before_explicit_supplementation"
    assert before["collection"]["estimated_supplement_authorized"] is False
    PriceSearchState.record(case.db, case.workspace.id, "rev-1", "rev-1:item:1", query="elevadores", actor="test", result={
        "status": "estimated_search", "searches": [{"query": "elevadores", "basis": "estimated"}],
    })
    after = case.reports.compilar_dados_candidatos(
        case.db, case.workspace.id, reference_target_key="rev-1:item:1",
    )["price_evidence"]
    assert sorted(after["primary_values"]) == [3200, 4000]
    assert after["collection"]["estimated_supplement_authorized"] is True


def test_live_report_rejects_unscoped_free_quantity_input(report_case):
    case = report_case
    with pytest.raises(ValueError, match="reference_target_key"):
        case.reports.compilar_dados_candidatos(
            case.db,
            case.workspace.id,
            research_quantity=999,
        )


@pytest.mark.parametrize("key", ["rev-1:item:3", "rev-1:item:99", "other-revision:item:1"])
@pytest.mark.parametrize("route", ["preview", "export"])
def test_http_rejects_unconfirmed_or_nonparticipating_targets(report_case, key, route):
    case = report_case
    response = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/{route}", json={
        "reference_target_key": key, "format": "json",
    })
    assert response.status_code == 404


@pytest.mark.parametrize("path", ["targets", "research-state"])
def test_research_read_http_preserves_authorization_policy(report_case, path):
    case = report_case

    class Deny:
        def authorize(self, *args, **kwargs):
            raise AuthorizationDenied("Acesso negado")

    denied = PriceResearchCases(case.evidence, Deny(), case.referentials)
    case.client.app.dependency_overrides[price_evidence_endpoints.get_price_research_cases] = lambda: denied
    response = case.client.get(f"/api/workspace/{case.workspace.id}/price-evidence/{path}")
    assert response.status_code == 403


@pytest.mark.parametrize("format_name", ["excel", "pdf"])
def test_target_exports_show_unit_collection_goals_and_limitation(report_case, format_name):
    case = report_case
    response = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/export", json={
        "reference_target_key": "rev-1:item:1", "format": format_name,
    })
    assert response.status_code == 200, response.text
    if format_name == "excel":
        book = load_workbook(io.BytesIO(response.content), data_only=True)
        text = "\n".join(str(cell.value) for sheet in book for row in sheet for cell in row if cell.value is not None)
    else:
        with pdfplumber.open(io.BytesIO(response.content)) as document:
            text = "\n".join(page.extract_text() or "" for page in document.pages)
    assert "rev-1:item:1" in text
    assert "MÊS/CONJUNTO" in text
    assert "Meta de coleta" in text
    assert "Mínimo de coleta" in text
    assert "mínimo configurado é 3" in text
    assert "fonte-2" not in text
    assert "legado" not in text


@pytest.mark.parametrize("format_name", ["json", "excel", "pdf"])
def test_full_sample_deterministic_export_preserves_quantity(report_case, format_name):
    case = report_case
    for index in range(1, 5):
        case.add_price(1, 3200, source=f"elevador-{index}")
    response = case.client.post(f"/api/workspace/{case.workspace.id}/relatorio/export", json={
        "reference_target_key": "rev-1:item:1", "format": format_name,
    })
    assert response.status_code == 200, response.text
    if format_name == "json":
        data = response.json()
        assert isinstance(data["sintese_executiva"], str)
        assert isinstance(data["boas_praticas_alertas"], list)
        assert data["research_quantity"] == 30
        assert data["estimated_total"] == 96000
        assert data["estatisticas"]["quantidade_amostras"] == 5
        assert "aprov" not in data["parecer_tecnico_auditavel"].lower()

    elif format_name == "excel":
        book = load_workbook(io.BytesIO(response.content), data_only=True)
        content = "\n".join(str(cell.value) for sheet in book for row in sheet for cell in row if cell.value is not None)
        assert "SÍNTESE EXECUTIVA" in content
        assert "MAESTRO LLM" not in content
    else:
        with pdfplumber.open(io.BytesIO(response.content)) as document:
            content = "\n".join(page.extract_text() or "" for page in document.pages)
        assert "rev-1:item:1" in content
        assert "Maestro LLM" not in content
