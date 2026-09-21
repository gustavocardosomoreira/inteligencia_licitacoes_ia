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


def test_same_basis_is_revisioned_without_creating_transformation(price_case):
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

    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-1",
        score=92,
        rationale="UN e Unidade representam a mesma base comercial neste item.",
        price_basis_relation="same_basis",
    )

    assert service.assessment_payload(assessment)["price_basis_relation"] == "same_basis"
    assert assessment.eligible_for_statistics is True
    assert service.list_price_basis_transformations(
        db, workspace.id, observation_id=observation.id
    ) == []


def test_same_basis_statistics_use_unit_price_never_total_price(price_case):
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
    service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-unit-stat",
        score=95,
        rationale="Preço unitário já está na base pesquisada.",
        price_basis_relation="same_basis",
    )

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-unit-stat"
    )

    assert projection["primary_values"] == [1_000.0]


def test_same_basis_global_only_value_does_not_enter_statistics(price_case):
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
    service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-global-only-stat",
        score=95,
        rationale="Sem preço unitário factual ou derivado.",
        price_basis_relation="same_basis",
    )

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-global-only-stat"
    )

    assert projection["primary_values"] == []


def test_global_price_derivation_uses_only_evidenced_divisors_and_enters_projection(price_case):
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-global",
        score=94,
        rationale="O documento informa valor global, quantidade e período.",
        price_basis_relation="derived_from_global",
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
    assert payload["statistical_admission_state"] == "automatic"
    assert [item["page"] for item in payload["evidence"]] == [4, 5, 6]

    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-global"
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
    price_case, divisor, target_basis, expected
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision=f"rev-single-{divisor['name']}",
        score=94,
        rationale="O documento sustenta o único divisor necessário.",
        price_basis_relation="derived_from_global",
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


def test_converted_basis_is_visible_before_acceptance_and_only_then_enters_primary_statistics(price_case):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-box",
        score=91,
        rationale="O objeto é comparável, mas a fonte publica preço por caixa.",
        price_basis_relation="converted_basis",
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

    before = service.report_projection(db, workspace.id, referential_revision="rev-box")
    assert before["observations"][0]["transformation"]["result"] == 5.0
    assert before["observations"][0]["transformation"]["statistical_admission_state"] == "pending"
    assert before["primary_values"] == []

    service.accept_price_basis_transformation(
        db,
        workspace.id,
        transformation.id,
        actor="user-1",
        rationale="Conversão conferida.",
    )
    after = service.report_projection(db, workspace.id, referential_revision="rev-box")
    assert after["observations"][0]["transformation"]["statistical_admission_state"] == "accepted"
    assert after["primary_values"] == [5.0]


def test_unclear_relation_never_fabricates_a_transformation(price_case):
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-unclear",
        score=90,
        rationale="A fonte não informa o período necessário à decomposição.",
        price_basis_relation="unclear",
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


def test_transformation_rejects_divisor_without_evidence(price_case):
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-missing",
        score=90,
        rationale="Estrutura ainda precisa ser sustentada.",
        price_basis_relation="derived_from_global",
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


def test_global_derivation_must_start_from_observed_total_price(price_case):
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-global-field",
        score=93,
        rationale="A relação é global, mas o campo factual precisa ser o total.",
        price_basis_relation="derived_from_global",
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


def test_new_conversion_is_not_covered_by_acceptance_of_previous_record(price_case):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-reconversion",
        score=94,
        rationale="A base comercial exige conversão.",
        price_basis_relation="converted_basis",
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
    service.accept_price_basis_transformation(
        db,
        workspace.id,
        first.id,
        actor="user-1",
        rationale="Primeira conversão conferida.",
    )
    assert service.report_projection(
        db, workspace.id, referential_revision="rev-reconversion"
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
    assert second.statistical_admission_state == "pending"
    projection = service.report_projection(
        db, workspace.id, referential_revision="rev-reconversion"
    )
    assert projection["observations"][0]["transformation"]["id"] == second.id
    assert projection["primary_values"] == []


def test_report_groups_and_excel_keep_original_plus_editable_formula(price_case):
    db, workspace, candidates = price_case
    service = PriceEvidenceService()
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
    assessment = service.assess_comparability(
        db,
        workspace.id,
        observation.id,
        referential_revision="rev-excel",
        score=96,
        rationale="Global de 10 veículos por 12 meses.",
        price_basis_relation="derived_from_global",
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
        db, workspace.id, referential_revision="rev-excel"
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
    assert detail["I3"].value == 120000.0
    assert detail["J3"].value == "=I3/10.0/12.0"
    assert detail["K3"].value == 96.0
    assert detail["L3"].value == "Preços calculados a partir do valor global"
    assert detail["M3"].value.startswith("120000 / 10 / 12")
    assert detail["A6"].value == "REFERÊNCIAS E NOTAS"
    assert "* 120000 / 10 / 12" in detail["A7"].value
