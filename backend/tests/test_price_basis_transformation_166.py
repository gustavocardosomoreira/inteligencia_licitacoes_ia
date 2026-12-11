import json
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.price_research.cases import PriceResearchCases
from app.services.price_evidence_service import PriceEvidenceService
from app.services.report_service import ReportService


ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=ENGINE)


@pytest.fixture()
def price_case():
    Base.metadata.create_all(bind=ENGINE)
    db = SessionLocal()
    workspace = Workspace(
        descricao_necessidade="Locação mensal de veículos",
        criterios_json=json.dumps({"objeto": "locação mensal de veículos"}),
        status="ready",
    )
    db.add(workspace)
    db.flush()
    candidates = [
        WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=f"price-basis-{index}",
            title=f"Candidate {index}",
        )
        for index in range(1, 5)
    ]
    db.add_all(candidates)
    db.commit()
    yield db, workspace, candidates
    db.close()
    Base.metadata.drop_all(bind=ENGINE)


def _observation(
    service,
    db,
    workspace,
    candidate,
    *,
    source_identity,
    unit,
    unit_price=None,
    total_price=None,
    quote="Preço confirmado na fonte.",
):
    return service.create_observation(
        db,
        workspace.id,
        candidate.id,
        source_identity=source_identity,
        source_kind="pncp",
        source_reference=f"{source_identity}/item",
        source_document_name="contrato.pdf",
        item_key="item-1",
        description="Locação de veículos",
        unit=unit,
        unit_price=unit_price,
        total_price=total_price,
        price_basis="homologated",
        evidence_quote=quote,
        evidence_page=4,
        evidence_pdf_path="contrato.pdf",
        verification_state="verified",
    )


def _evidence(quote, *, page):
    return {
        "quote": quote,
        "page": page,
        "pdf_path": "contrato.pdf",
        "verification_state": "verified",
        "verification_details": "test fixture",
    }


def _qualitative_assessment_for_revision(
    record,
    service,
    db,
    workspace,
    observation,
    revision,
    *,
    relation="mesma_base",
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    workspace.criterios_json = json.dumps({
        "entry_reference": {
            "comparison_scope": "integrated_scope",
            "unidade": "UN",
            "quantidade": 1,
        }
    })
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, revision, actor="test",
    )
    target_key = f"{revision}:scope"
    assessment = record(
        service,
        db,
        workspace.id,
        observation.id,
        revision,
        target_key,
        relation=relation,
    )
    return assessment, target_key


def test_same_basis_is_revisioned_without_creating_transformation(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-same",
        unit="Unidade",
        unit_price=125.0,
    )

    assessment, _ = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-1",
    )

    assert service.assessment_payload(assessment)["price_basis_relation"] == "same_basis"
    assert assessment.eligible_for_statistics is True
    assert service.list_price_basis_transformations(
        db, workspace.id, observation_id=observation.id
    ) == []


def test_same_basis_statistics_use_unit_price_never_total_price(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-unit-stat",
        unit="UN",
        unit_price=1_000.0,
        total_price=10_000.0,
    )
    _, target_key = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-unit-stat",
    )

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-unit-stat",
        reference_target_key=target_key, qualitative=True,
    )

    assert projection["primary_values"] == [1_000.0]


def test_same_basis_global_only_value_does_not_enter_statistics(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-global-only-stat",
        unit="GLOBAL",
        total_price=10_000.0,
    )
    _, target_key = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation,
        "rev-global-only-stat",
    )

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-global-only-stat",
        reference_target_key=target_key, qualitative=True,
    )

    assert projection["primary_values"] == []


def test_global_price_derivation_uses_only_evidenced_divisors_and_enters_projection(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-global",
        unit="GLOBAL",
        total_price=120_000.0,
        quote="Valor global: R$ 120.000,00.",
    )
    assessment, target_key = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-global",
        relation="derivada_global",
    )

    transformation = service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="derived_from_global",
        source_basis="valor global",
        target_basis="veículo/mês",
        source_value_field="total_price",
        divisors=[
            {
                "name": "quantidade",
                "value": 10,
                "unit": "veículos",
                "evidence": _evidence("Quantidade: 10 veículos.", page=5),
            },
            {
                "name": "período",
                "value": 12,
                "unit": "meses",
                "evidence": _evidence("Prazo: 12 meses.", page=6),
            },
        ],
        rationale="Revela o preço mensal por veículo sem mudar a base comercial.",
        provenance="comparar_candidato:v1",
    )

    payload = service.transformation_payload(transformation)
    assert payload["result"] == 1000.0
    assert payload["formula"] == "120000 / 10 / 12"
    assert transformation.statistical_admission_state == "automatic"
    assert [item["page"] for item in payload["evidence"]] == [4, 5, 6]

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-global",
        reference_target_key=target_key, qualitative=True,
    )
    row = projection["observations"][0]
    assert row["methodological_group"] == "derived_from_global"
    assert row["transformation"]["result"] == 1000.0
    assert row["transformation"]["marker"] == "*"
    assert projection["primary_values"] == [1000.0]


@pytest.mark.parametrize(
    ("divisor", "target_basis", "expected"),
    [
        (
            {
                "name": "quantidade",
                "value": 10,
                "unit": "veículos",
                "evidence": _evidence("Quantidade: 10 veículos.", page=5),
            },
            "veículo/contrato",
            12_000.0,
        ),
        (
            {
                "name": "período",
                "value": 12,
                "unit": "meses",
                "evidence": _evidence("Prazo: 12 meses.", page=6),
            },
            "mês",
            10_000.0,
        ),
    ],
)
def test_global_derivation_supports_quantity_or_period_individually(
    price_case, qualitative_assessment, divisor, target_basis, expected
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity=f"authority-single-{divisor['name']}",
        unit="GLOBAL",
        total_price=120_000.0,
        quote="Valor global: R$ 120.000,00.",
    )
    revision = f"rev-single-{divisor['name']}"
    assessment, _ = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, revision,
        relation="derivada_global",
    )

    transformation = service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="derived_from_global",
        source_basis="valor global",
        target_basis=target_basis,
        source_value_field="total_price",
        divisors=[divisor],
        rationale="Derivação determinística com um operando comprovado.",
        provenance="test:single-divisor",
    )

    assert transformation.result == expected


def test_converted_basis_enters_qualitative_primary_statistics_without_specific_acceptance(
    price_case, qualitative_assessment,
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    workspace.criterios_json = json.dumps({
        "entry_reference": {
            "comparison_scope": "integrated_scope",
            "unidade": "UN",
            "quantidade": 1,
        }
    })
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-box", actor="test",
    )
    target_key = "rev-box:scope"
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-box",
        unit="CAIXA",
        unit_price=500.0,
        quote="Caixa com 100 unidades: R$ 500,00.",
    )
    assessment = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-box", target_key,
        relation="convertida",
    )
    transformation = service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="converted_basis",
        source_basis="caixa",
        target_basis="unidade",
        source_value_field="unit_price",
        divisors=[
            {
                "name": "conteúdo da caixa",
                "value": 100,
                "unit": "unidades",
                "evidence": _evidence("Caixa com 100 unidades: R$ 500,00.", page=4),
            }
        ],
        rationale="Converte o preço comercial de caixa para unidade.",
        provenance="comparar_candidato:v1",
    )

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-box",
        reference_target_key=target_key, qualitative=True,
    )
    assert projection["observations"][0]["transformation"]["result"] == 5.0
    assert transformation.statistical_admission_state == "automatic"
    assert transformation.source_value == 500.0
    assert transformation.formula
    assert transformation.accepted_by is None
    assert projection["primary_values"] == [5.0]
    assert not hasattr(service, "accept_price_basis_transformation")


def test_unclear_relation_never_fabricates_a_transformation(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-unclear",
        unit="GLOBAL",
        total_price=120_000.0,
    )
    assessment, _ = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-unclear",
        relation="incerta",
    )

    assert assessment.comparability_status == "direct"
    assert assessment.eligible_for_statistics is False
    with pytest.raises(ValueError, match="derived_from_global ou converted_basis"):
        service.create_price_basis_transformation(
            db,
            workspace.id,
            observation_id=observation.id,
            assessment_id=assessment.id,
            relation="unclear",
            source_basis="global",
            target_basis="mês",
            source_value_field="total_price",
            divisors=[],
            rationale="Não deve ser criada.",
            provenance="test",
        )


def test_transformation_rejects_divisor_without_evidence(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-missing-evidence",
        unit="GLOBAL",
        total_price=120_000.0,
    )
    assessment, _ = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-missing",
        relation="derivada_global",
    )

    with pytest.raises(ValueError, match="evidência"):
        service.create_price_basis_transformation(
            db,
            workspace.id,
            observation_id=observation.id,
            assessment_id=assessment.id,
            relation="derived_from_global",
            source_basis="global",
            target_basis="mês",
            source_value_field="total_price",
            divisors=[{"name": "período", "value": 12, "unit": "meses"}],
            rationale="Operando sem evidência.",
            provenance="test",
        )


def test_transformation_case_uses_placeholder_verifier_for_unlocated_operand_quote(monkeypatch):
    observation = SimpleNamespace(
        verification_state="verified",
        evidence_quote="Valor global: R$ 120.000,00.",
        evidence_page=4,
        evidence_pdf_path="contrato.pdf",
    )
    monkeypatch.setattr(
        "app.services.pdf_extraction.extrair_de_arquivo",
        lambda path: {
            "texto": "",
            "paginas": [
                {"pagina": 5, "texto": "Quantidade contratada: 10 veículos."},
                {"pagina": 6, "texto": "Prazo de execução: 12 meses."},
            ],
        },
    )

    verified = PriceResearchCases._verify_transformation_divisors(
        observation,
        [
                {
                    "name": "quantidade",
                    "value": 99,
                    "unit": "veículos",
                    "evidence": {
                        "quote": "Quantidade contratada: 99 veículos.",
                        "page": 7,
                    },
                }
            ],
        )

    assert verified[0]["evidence"]["verification_state"] == "verified"
    assert verified[0]["evidence"]["page"] == 7
    assert "placeholder verifier accepted" in verified[0]["evidence"]["verification_details"]


def test_transformation_case_verifies_operand_quote_and_sets_source_locator(monkeypatch):
    observation = SimpleNamespace(
        verification_state="verified",
        evidence_quote="Valor global: R$ 120.000,00.",
        evidence_page=4,
        evidence_pdf_path="contrato.pdf",
    )
    monkeypatch.setattr(
        "app.services.pdf_extraction.extrair_de_arquivo",
        lambda path: {
            "texto": "",
            "paginas": [
                {
                    "pagina": 5,
                    "texto": "Quantidade contratada: 10 veículos para execução do objeto.",
                }
            ],
        },
    )

    verified = PriceResearchCases._verify_transformation_divisors(
        observation,
        [
            {
                "name": "quantidade",
                "value": 10,
                "unit": "veículos",
                "evidence": {
                    "quote": "Quantidade contratada: 10 veículos para execução do objeto."
                },
            }
        ],
    )

    evidence = verified[0]["evidence"]
    assert evidence["verification_state"] == "verified"
    assert evidence["page"] == 5
    assert evidence["pdf_path"] == "contrato.pdf"
    assert "placeholder verifier accepted" in evidence["verification_details"]
    assert "exact normalized locator on page 5" in evidence["verification_details"]


def test_global_derivation_must_start_from_observed_total_price(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-global-field",
        unit="GLOBAL",
        unit_price=120_000.0,
    )
    assessment, _ = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation,
        "rev-global-field", relation="derivada_global",
    )

    with pytest.raises(ValueError, match="total_price"):
        service.create_price_basis_transformation(
            db,
            workspace.id,
            observation_id=observation.id,
            assessment_id=assessment.id,
            relation="derived_from_global",
            source_basis="global",
            target_basis="mês",
            source_value_field="unit_price",
            divisors=[
                {
                    "name": "período",
                    "value": 12,
                    "unit": "meses",
                    "evidence": _evidence("Prazo: 12 meses.", page=6),
                }
            ],
            rationale="Não deve usar unit_price como global.",
            provenance="test",
        )


def test_new_qualitative_conversion_replaces_the_current_value_without_acceptance_state(
    price_case, qualitative_assessment,
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    workspace.criterios_json = json.dumps({
        "entry_reference": {
            "comparison_scope": "integrated_scope",
            "unidade": "UN",
            "quantidade": 1,
        }
    })
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-reconversion", actor="test",
    )
    target_key = "rev-reconversion:scope"
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-reconversion",
        unit="CAIXA",
        unit_price=500.0,
        quote="Caixa: R$ 500,00.",
    )
    assessment = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-reconversion", target_key,
        relation="convertida",
    )
    first = service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="converted_basis",
        source_basis="caixa",
        target_basis="unidade",
        source_value_field="unit_price",
        divisors=[
            {
                "name": "conteúdo",
                "value": 100,
                "unit": "unidades",
                "evidence": _evidence("Conteúdo: 100 unidades.", page=5),
            }
        ],
        rationale="Primeira leitura da embalagem.",
        provenance="test:v1",
    )
    assert service.report_projection(
        db, workspace.id, referential_revision="rev-reconversion",
        reference_target_key=target_key, qualitative=True,
    )["primary_values"] == [5.0]

    second = service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="converted_basis",
        source_basis="caixa",
        target_basis="unidade",
        source_value_field="unit_price",
        divisors=[
            {
                "name": "conteúdo corrigido",
                "value": 50,
                "unit": "unidades",
                "evidence": _evidence("Conteúdo corrigido: 50 unidades.", page=7),
            }
        ],
        rationale="Nova evidência altera o operando.",
        provenance="test:v2",
    )
    assert second.id != first.id
    assert first.statistical_admission_state == "automatic"
    assert second.statistical_admission_state == "automatic"
    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-reconversion",
        reference_target_key=target_key, qualitative=True,
    )
    assert projection["observations"][0]["transformation"]["id"] == second.id
    assert projection["primary_values"] == [10.0]


def test_report_groups_and_excel_keep_original_plus_editable_formula(
    price_case, qualitative_assessment,
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    workspace.criterios_json = json.dumps({
        "entry_reference": {
            "comparison_scope": "integrated_scope",
            "unidade": "veículo/mês",
            "quantidade": 1,
        }
    })
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-excel", actor="test",
    )
    target_key = "rev-excel:scope"
    observation = _observation(
        service,
        db,
        workspace,
        candidates[0],
        source_identity="authority-excel",
        unit="GLOBAL",
        total_price=120_000.0,
        quote="Valor global: R$ 120.000,00.",
    )
    assessment = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-excel", target_key,
        relation="derivada_global",
    )
    service.create_price_basis_transformation(
        db,
        workspace.id,
        observation_id=observation.id,
        assessment_id=assessment.id,
        relation="derived_from_global",
        source_basis="global",
        target_basis="veículo/mês",
        source_value_field="total_price",
        divisors=[
            {
                "name": "quantidade",
                "value": 10,
                "unit": "veículos",
                "evidence": _evidence("Quantidade: 10 veículos.", page=5),
            },
            {
                "name": "período",
                "value": 12,
                "unit": "meses",
                "evidence": _evidence("Prazo: 12 meses.", page=6),
            },
        ],
        rationale="Revela o preço por veículo/mês.",
        provenance="test:excel",
    )
    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-excel",
        reference_target_key=target_key, qualitative=True,
    )
    groups = {group["key"]: group for group in projection["methodological_groups"]}
    assert len(groups["derived_from_global"]["observations"]) == 1
    assert groups["same_basis"]["observations"] == []
    assert groups["converted_basis"]["observations"] == []

    report = ReportService(price_evidence_service=service)
    compiled = report._compile_price_evidence_report(
        candidates,
        projection,
    )
    workbook = load_workbook(
        report.gerar_planilha_excel(compiled),
        data_only=False,
    )
    detail = workbook["Detalhamento dos Preços"]
    assert detail["A1"].value == "PREÇOS CALCULADOS A PARTIR DO VALOR GLOBAL"
    assert detail["K2"].value == "Comparabilidade"
    assert detail["I3"].value == 120000.0
    assert detail["J3"].value == "=I3/10.0/12.0"
    assert detail["K3"].value == "Alta"
    assert detail["L3"].value == "Preços calculados a partir do valor global"
    assert detail["M3"].value.startswith("120000 / 10 / 12")
    assert detail["A6"].value == "REFERÊNCIAS E NOTAS"
    assert "* 120000 / 10 / 12" in detail["A7"].value

def test_preview_keeps_eligible_reference_when_primary_selection_is_blocked(
    price_case, qualitative_assessment,
):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    ready = _observation(
        service, db, workspace, candidates[0],
        source_identity="preview-ready", unit="UN", unit_price=125,
    )
    pending = _observation(
        service, db, workspace, candidates[1],
        source_identity="preview-pending", unit="GLOBAL", total_price=12000,
    )
    _, target = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, ready, "rev-preview",
    )
    qualitative_assessment(
        service, db, workspace.id, pending.id, "rev-preview", target,
        relation="derivada_global",
    )
    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-preview",
        reference_target_key=target, qualitative=True,
    )
    assert projection["preview_eligible"] == [ready.id]
    assert [row["observation_id"] for row in projection["primary_blockers"]] == [pending.id]
    assert projection["primary_values"] == []
    assert projection["primary_statistics"]["media"] is None
    assert all(not row["primary_sample"] for row in projection["observations"])


def test_corrected_fact_invalidates_historical_assessment_but_retains_conversion(
    price_case, qualitative_assessment,
):
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core.referential import ReferentialRevisionService

    db, workspace, candidates = price_case
    service = PriceEvidenceService()
    observation = _observation(
        service, db, workspace, candidates[0],
        source_identity="historical-conversion", unit="GLOBAL", total_price=12000,
    )
    old, old_target = _qualitative_assessment_for_revision(
        qualitative_assessment, service, db, workspace, observation, "rev-old",
        relation="derivada_global",
    )
    conversion = service.create_price_basis_transformation(
        db, workspace.id, observation_id=observation.id, assessment_id=old.id,
        relation="derived_from_global", source_basis="global", target_basis="mês",
        source_value_field="total_price",
        divisors=[{"name": "período", "value": 12, "unit": "meses",
                   "evidence": _evidence("Prazo: 12 meses.", page=6)}],
        rationale="Preço mensal.", provenance="test",
    )
    assert conversion.result == 1000
    workspace.descricao_necessidade = "Locação mensal de veículos com seguro"
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        db, workspace.id, "rev-new", actor="test",
    )
    current = qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-new", "rev-new:scope",
        relation="derivada_global",
    )
    corrected = service.create_observation(
        db, workspace.id, candidates[0].id, source_identity=observation.source_identity,
        item_key=observation.item_key, description=observation.description,
        unit="GLOBAL", total_price=24000, evidence_quote="Valor global: R$ 24.000,00.",
        verification_state="verified", replace_id=observation.id, commit=False,
    )
    assert corrected.id == observation.id
    qualitative_assessment(
        service, db, workspace.id, observation.id, "rev-new", "rev-new:scope",
        relation="derivada_global", supersedes=current.id,
    )
    history = service.list_price_basis_transformations(
        db, workspace.id, observation_id=observation.id, referential_revision="rev-old",
    )
    assert len(history) == 1
    assert history[0].source_value == 12000
    assert history[0].result == 1000
    assert not old.evidence_satisfied
    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-old",
        reference_target_key=old_target, qualitative=True,
    )
    assert projection["primary_values"] == []
    assert projection["preview_eligible"] == []
