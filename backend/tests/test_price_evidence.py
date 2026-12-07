import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.report_service import ReportService
from app.workspace_core.referential import ReferentialRevisionService


TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)


@pytest.fixture()
def db():
    Base.metadata.create_all(bind=TEST_ENGINE)
    session = TestingSessionLocal()
    workspace = Workspace(
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps({"objeto": "notebook"}),
        status="ready",
    )
    session.add(workspace)
    session.flush()
    candidates = [
        WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=f"source-{index}",
            title=f"Candidate {index}",
        )
        for index in range(1, 8)
    ]
    session.add_all(candidates)
    session.commit()
    yield session, workspace, candidates
    session.close()
    Base.metadata.drop_all(bind=TEST_ENGINE)


def record(
    service,
    db,
    workspace,
    candidate,
    *,
    source="portal-1",
    item_key="item-1",
    basis="homologated",
    quote="Notebook i7 16GB — R$ 4.500,00",
    verification="verified",
    operation_id=None,
):
    return service.create_observation(
        db,
        workspace.id,
        candidate.id,
        source_identity=source,
        source_kind="pncp",
        source_reference=f"{source}/record",
        item_key=item_key,
        description="Notebook i7 16GB",
        quantity=1,
        unit="UN",
        unit_price=4500,
        total_price=4500,
        observed_at="2026-08-30",
        price_basis=basis,
        evidence_quote=quote,
        evidence_page=2,
        verification_state=verification,
        admission_operation_id=operation_id,
    )


def confirm_integrated_scope(db, workspace, revision: str) -> str:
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
    return f"{revision}:scope"


def test_observation_is_item_level_and_does_not_use_candidate_estimate(db):
    session, workspace, candidates = db
    candidates[0].valor_estimado = 999999
    session.commit()

    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0], source="authority-a")

    assert observation.candidate_id == candidates[0].id
    assert observation.source_identity == "authority-a"
    assert service.list_observations(session, workspace.id)[0].id == observation.id
    assert service.report_projection(session, workspace.id, referential_revision="rev-1")["primary_statistics"]["quantidade_amostras"] == 0


def test_one_candidate_can_supply_multiple_item_observations_without_collapsing_them(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    first = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-a",
        item_key="item-1",
    )
    second = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-a",
        item_key="item-2",
    )
    assert first.id != second.id
    assert {
        row.item_key
        for row in service.list_observations(
            session, workspace.id, candidate_id=candidates[0].id
        )
    } == {"item-1", "item-2"}


def test_report_projection_calculates_total_from_adopted_unit_price_and_research_quantity(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-total",
    )
    service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-total",
        score=95,
        rationale="Preço unitário diretamente comparável.",
    )

    projection = service.report_projection(
        session,
        workspace.id,
        referential_revision="rev-total",
        research_quantity=20,
    )

    assert projection["recommended_estimate"] == 4500.0
    assert projection["research_quantity"] == 20.0
    assert projection["estimated_total"] == 90000.0
    assert projection["objective_estimate"]["estimated_total"] == 90000.0
    assert projection["observations"][0]["quantity"] == 1


def test_observation_admission_replay_returns_original_result_without_duplicate(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()

    first = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-replay",
        item_key="item-replay",
        operation_id="admit:turn-151:tool-7",
    )
    replay = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-replay",
        item_key="item-replay",
        operation_id="admit:turn-151:tool-7",
    )

    assert replay.id == first.id
    assert service.list_observations(session, workspace.id) == [first]


def test_distinct_admission_operations_preserve_distinct_item_and_lot_observations(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()

    item = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-shared",
        item_key="item-1",
        operation_id="admit:item-1",
    )
    lot = service.create_observation(
        session,
        workspace.id,
        candidates[0].id,
        source_identity="authority-shared",
        source_reference="authority-shared/record",
        item_key="lot-1",
        description="Lote de notebooks",
        unit="LOTE",
        total_price=9000,
        evidence_quote="Lote 1 homologado por R$ 9.000,00.",
        verification_state="verified",
        observation_level="lot",
        admission_operation_id="admit:lot-1",
    )

    assert item.id != lot.id
    assert [(row.observation_level, row.item_key) for row in service.list_observations(session, workspace.id)] == [
        ("item", "item-1"),
        ("lot", "lot-1"),
    ]


def test_concurrent_observation_admission_replay_converges_to_one_row(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'price-admission-race.db').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with factory() as seed_db:
        workspace = Workspace(
            id="ws-price-race",
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            status="ready",
        )
        candidate = WorkspaceCandidate(
            id=99151,
            workspace_id=workspace.id,
            numero_controle_pncp="race-151",
            title="Race candidate",
        )
        seed_db.add_all((workspace, candidate))
        seed_db.commit()

    def admit_once() -> str:
        with factory() as worker_db:
            row = PriceEvidenceService().create_observation(
                worker_db,
                "ws-price-race",
                99151,
                source_identity="authority-race",
                source_reference="authority-race/record",
                item_key="item-race",
                description="Notebook i7 16GB",
                unit="UN",
                unit_price=4500,
                evidence_quote="Notebook homologado por R$ 4.500,00.",
                verification_state="verified",
                admission_operation_id="admit:concurrent:151",
            )
            return row.id

    with ThreadPoolExecutor(max_workers=2) as executor:
        ids = list(executor.map(lambda _index: admit_once(), range(2)))

    with factory() as verify_db:
        rows = PriceEvidenceService().list_observations(verify_db, "ws-price-race")
        assert ids[0] == ids[1]
        assert len(rows) == 1
        assert rows[0].admission_operation_id == "admit:concurrent:151"

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_comparability_is_revisioned_and_partial_is_visible_not_primary(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0], source="authority-a")

    direct = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-1",
        score=85,
        rationale="Escopo, unidade e quantidade conferidos.",
        dimension_scores={"scope": 90, "unit": 85},
    )
    partial = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-2",
        score=65,
        rationale="Prazo de garantia diverge.",
        mismatches=["garantia"],
    )

    assert direct.comparability_status == "direct"
    assert direct.eligible_for_statistics is True
    assert partial.comparability_status == "partial"
    assert partial.report_visibility == "partial"
    assert partial.eligible_for_statistics is False
    assert len(service.list_assessments(session, workspace.id, observation.id)) == 2


def test_finding_reuses_referential_neutral_observation_but_requires_current_assessment(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = service.create_observation(
        session,
        workspace.id,
        candidates[0].id,
        source_identity="authority-neutral-observation",
        source_reference="authority-neutral-observation/record",
        item_key="item-neutral-revision",
        description="Notebook i7 16GB",
        quantity=1,
        unit="UN",
        unit_price=4500,
        total_price=4500,
        evidence_quote="Notebook homologado por R$ 4.500,00.",
        verification_state="verified",
        discovery_referential_revision="rev-old",
        admission_operation_id="admit:neutral-observation",
    )
    old_assessment = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-old",
        score=90,
        rationale="Comparável sob o referencial anterior.",
    )
    current_assessment = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-current",
        score=88,
        rationale="A mesma observação foi reavaliada sob o referencial atual.",
    )

    with pytest.raises(ValueError, match="mesma Referential Revision"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-neutral-revision",
            referential_revision="rev-current",
            candidate_id=candidates[0].id,
            claim_text="O preço homologado observado foi de R$ 4.500,00.",
            evidence_refs=(observation.id,),
            assessment_refs=(old_assessment.id,),
            admission_operation_id="finding:wrong-assessment-revision",
            created_by="system:test",
        )

    with pytest.raises(ValueError, match="assessment elegível da revisão ativa"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-neutral-revision",
            referential_revision="rev-current",
            candidate_id=candidates[0].id,
            claim_text="O preço homologado observado foi de R$ 4.500,00.",
            evidence_refs=(observation.id,),
            admission_operation_id="finding:missing-assessment-revision",
            created_by="system:test",
            category="comparability_conclusion",
        )

    finding = service.create_finding(
        session,
        workspace.id,
        investigation_id="inv-neutral-revision",
        referential_revision="rev-current",
        candidate_id=candidates[0].id,
        claim_text="O preço homologado observado foi de R$ 4.500,00.",
        evidence_refs=(observation.id,),
        assessment_refs=(),
        admission_operation_id="finding:current-assessment-revision",
        created_by="system:test",
        requires_comparability=False,
        category="neutral_fact",
    )

    payload = service.finding_payload(finding)
    assert observation.discovery_referential_revision == "rev-old"
    assert payload["referential_revision"] == "rev-current"
    assert payload["evidence_ids"] == [observation.id]
    assert payload["assessment_ids"] == []
    assert payload["requires_comparability"] is False


def test_finding_admission_rejects_claim_not_supported_by_verified_quote(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0])

    with pytest.raises(ValueError, match="semantically support"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-semantic-admission",
            referential_revision="rev-1",
            candidate_id=candidates[0].id,
            claim_text="A entrega deve ocorrer em cinco dias úteis.",
            evidence_refs=(observation.id,),
            admission_operation_id="finding:unsupported-claim",
            created_by="system:test",
        )


def test_finding_admission_does_not_allow_neutral_category_to_hide_compatibility_claim(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(
        service,
        session,
        workspace,
        candidates[0],
        source="compatibility-claim",
        quote="O item está compatível com o referencial ativo.",
    )

    with pytest.raises(ValueError, match="assessment elegível"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-compatibility-claim",
            referential_revision="rev-1",
            claim_text="O item está compatível com o referencial ativo.",
            evidence_refs=(observation.id,),
            category="neutral_fact",
            requires_comparability=False,
            admission_operation_id="finding:compatibility-claim-without-assessment",
            created_by="system:test",
        )


def test_finding_admission_rejects_written_cardinality_not_shown_by_evidence(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(
        service,
        session,
        workspace,
        candidates[0],
        source="written-cardinality",
        quote="Quatro de seis referências comparáveis foram encontradas.",
    )

    with pytest.raises(ValueError, match="numeric claim anchors"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-written-cardinality",
            referential_revision="rev-1",
            claim_text="Cinco de seis referências comparáveis foram encontradas.",
            evidence_refs=(observation.id,),
            admission_operation_id="finding:written-cardinality-mismatch",
            created_by="system:test",
        )


@pytest.mark.parametrize(
    ("claim_text", "evidence_quote"),
    [
        ("Prazo de entrega: 30 dias.", "Preço unitário: R$ 30,00."),
        ("Prazo de entrega: 30 dias.", "Prazo de validade: 30 dias."),
        ("Garantia de 12 meses.", "Quantidade: 12 unidades."),
    ],
)
def test_finding_admission_rejects_numeric_match_without_semantic_field_support(
    db, claim_text, evidence_quote
):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(
        service,
        session,
        workspace,
        candidates[0],
        source=f"numeric-only-{candidates[0].id}",
        quote=evidence_quote,
    )

    with pytest.raises(ValueError, match="semantically support"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id=f"inv-numeric-only-{candidates[0].id}",
            referential_revision="rev-1",
            candidate_id=candidates[0].id,
            claim_text=claim_text,
            evidence_refs=(observation.id,),
            admission_operation_id=f"finding:numeric-only-{candidates[0].id}",
            created_by="system:test",
        )


def test_multi_observation_statistical_finding_requires_eligible_active_assessments(
    db,
):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observations = (
        record(
            service,
            session,
            workspace,
            candidates[0],
            source="authority-stat-1",
            quote="Preço homologado observado: R$ 4.500,00.",
        ),
        record(
            service,
            session,
            workspace,
            candidates[1],
            source="authority-stat-2",
            quote="Preço homologado observado: R$ 4.500,00.",
        ),
    )
    claim = "O preço homologado observado foi de R$ 4.500,00."

    with pytest.raises(ValueError, match="assessment elegível"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-statistical-category",
            referential_revision="rev-1",
            claim_text=claim,
            evidence_refs=tuple(observation.id for observation in observations),
            admission_operation_id="finding:multi-observation-derived-category",
            created_by="system:test",
        )

    with pytest.raises(ValueError, match="assessment elegível"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-statistical-category",
            referential_revision="rev-1",
            claim_text=claim,
            evidence_refs=tuple(observation.id for observation in observations),
            category="statistical_conclusion",
            admission_operation_id="finding:statistical-no-assessment",
            created_by="system:test",
        )

    assessments = tuple(
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-1",
            score=90,
            rationale="Escopo, unidade e especificação compatíveis.",
        )
        for observation in observations
    )
    finding = service.create_finding(
        session,
        workspace.id,
        investigation_id="inv-statistical-category",
        referential_revision="rev-1",
        claim_text=claim,
        evidence_refs=tuple(observation.id for observation in observations),
        assessment_refs=tuple(assessment.id for assessment in assessments),
        category="statistical_conclusion",
        admission_operation_id="finding:statistical-with-assessment",
        created_by="system:test",
    )

    payload = service.finding_payload(finding)
    assert payload["category"] == "statistical_conclusion"
    assert payload["requires_comparability"] is True


def test_statistical_finding_rejects_assessments_from_different_reference_targets(db):
    session, workspace, candidates = db
    workspace.criterios_json = json.dumps(
        {
            "entry_reference": {
                "schema_version": 1,
                "itens": [
                    {
                        "item_key": "item-a",
                        "numero": "1",
                        "descricao": "Notebook corporativo tipo A",
                        "unidade": "UN",
                        "quantidade": 1,
                        "incluir_na_pesquisa": True,
                    },
                    {
                        "item_key": "item-b",
                        "numero": "2",
                        "descricao": "Notebook corporativo tipo B",
                        "unidade": "UN",
                        "quantidade": 1,
                        "incluir_na_pesquisa": True,
                    },
                ],
            }
        }
    )
    ReferentialRevisionService(CandidateDecisionService()).confirm_revision(
        session, workspace.id, "rev-1", actor="test"
    )

    service = PriceEvidenceService()
    observations = (
        record(
            service,
            session,
            workspace,
            candidates[0],
            source="mixed-target-a",
            quote="Preço homologado observado: R$ 4.500,00.",
        ),
        record(
            service,
            session,
            workspace,
            candidates[1],
            source="mixed-target-b",
            quote="Preço homologado observado: R$ 4.500,00.",
        ),
    )
    assessments = (
        service.assess_comparability(
            session,
            workspace.id,
            observations[0].id,
            referential_revision="rev-1",
            reference_target_key="rev-1:item:1",
            score=90,
            rationale="Compatível com o primeiro alvo confirmado.",
        ),
        service.assess_comparability(
            session,
            workspace.id,
            observations[1].id,
            referential_revision="rev-1",
            reference_target_key="rev-1:item:2",
            score=90,
            rationale="Compatível com o segundo alvo confirmado.",
        ),
    )

    with pytest.raises(ValueError, match="mesmo reference_target_key"):
        service.create_finding(
            session,
            workspace.id,
            investigation_id="inv-mixed-target-statistical-finding",
            referential_revision="rev-1",
            claim_text="O preço homologado observado foi de R$ 4.500,00.",
            evidence_refs=tuple(observation.id for observation in observations),
            assessment_refs=tuple(assessment.id for assessment in assessments),
            category="statistical_conclusion",
            admission_operation_id="finding:mixed-target-statistical-finding",
            created_by="system:test",
        )

    first_finding = service.create_finding(
        session,
        workspace.id,
        investigation_id="inv-mixed-target-statistical-finding",
        referential_revision="rev-1",
        claim_text="O preço homologado do primeiro alvo foi de R$ 4.500,00.",
        evidence_refs=(observations[0].id,),
        assessment_refs=(assessments[0].id,),
        category="statistical_conclusion",
        admission_operation_id="finding:target-1-statistical-finding",
        created_by="system:test",
    )
    second_finding = service.create_finding(
        session,
        workspace.id,
        investigation_id="inv-mixed-target-statistical-finding",
        referential_revision="rev-1",
        claim_text="O preço homologado do segundo alvo foi de R$ 4.500,00.",
        evidence_refs=(observations[1].id,),
        assessment_refs=(assessments[1].id,),
        category="statistical_conclusion",
        admission_operation_id="finding:target-2-statistical-finding",
        created_by="system:test",
    )

    assert first_finding.id != second_finding.id
    assert {
        service.finding_payload(first_finding)["assessment_ids"][0],
        service.finding_payload(second_finding)["assessment_ids"][0],
    } == {assessments[0].id, assessments[1].id}


def test_partial_promotion_is_explicit_and_append_only(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0], source="authority-a")
    partial = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-1",
        score=65,
        rationale="Garantia diverge, aguardando decisão documentada.",
    )

    promoted = service.promote_partial_assessment(
        session,
        workspace.id,
        partial.id,
        actor="user-1",
        rationale="A área requisitante aprovou a divergência de garantia.",
    )

    assert promoted.id != partial.id
    assert partial.comparability_status == "partial"
    assert promoted.comparability_status == "direct"
    assert promoted.eligible_for_statistics is True
    assert promoted.promotion_actor == "user-1"
    assert len(service.list_assessments(session, workspace.id, observation.id)) == 2


def test_promoted_assessment_remains_latest_when_clock_precision_is_coarse(db):
    session, workspace, candidates = db
    service = PriceEvidenceService(clock=lambda: datetime(2026, 8, 30))
    observation = record(service, session, workspace, candidates[0], source="authority-fixed-clock")
    partial = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-fixed-clock",
        score=65,
        rationale="Divergência documentada antes de promoção.",
    )
    promoted = service.promote_partial_assessment(
        session,
        workspace.id,
        partial.id,
        actor="user-1",
        rationale="A divergência foi aprovada explicitamente.",
    )

    projection = service.report_projection(
        session, workspace.id, referential_revision="rev-fixed-clock"
    )

    assert promoted.id != partial.id
    assert projection["primary_statistics"]["quantidade_amostras"] == 1
    assert projection["observations"][0]["assessment"]["id"] == promoted.id


def test_collection_requires_five_distinct_sources_and_reports_minimum_limitation(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observations = [
        record(service, session, workspace, candidate, source=f"authority-{index}")
        for index, candidate in enumerate(candidates[:3], start=1)
    ]
    for observation in observations:
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-1",
            score=90,
            rationale="Conferido",
        )

    status = service.collection_status(session, workspace.id, "rev-1")
    assert status["target_direct_observations"] == 5
    assert status["minimum_direct_observations"] == 3
    assert status["direct_observations"] == 3
    assert status["distinct_sources"] == 3
    assert status["minimum_met"] is True
    assert status["target_met"] is False
    assert status["limitation_required"] is True
    assert status["continue_bounded_search"] is False
    supplemented_status = service.collection_status(
        session, workspace.id, "rev-1", estimated_supplement_authorized=True
    )
    assert supplemented_status["continue_bounded_search"] is False
    assert supplemented_status["estimated_supplement_authorized"] is True


def test_collection_target_does_not_cap_the_primary_statistical_population(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observations = [
        record(service, session, workspace, candidate, source=f"authority-{index}")
        for index, candidate in enumerate(candidates[:7], start=1)
    ]
    for observation in observations:
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-1",
            score=90,
            rationale="Conferido",
        )

    projection = service.report_projection(session, workspace.id, referential_revision="rev-1")
    assert projection["collection"]["direct_observations"] == 7
    assert projection["collection"]["target_direct_observations"] == 5
    assert projection["collection"]["target_met"] is True
    assert projection["primary_statistics"]["quantidade_amostras"] == 7
    assert sum(item["primary_sample"] for item in projection["observations"]) == 7


def test_homologated_first_does_not_admit_estimated_until_supplement_is_explicit(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    homologated = record(service, session, workspace, candidates[0], source="authority-h")
    estimated = record(
        service,
        session,
        workspace,
        candidates[1],
        source="authority-e",
        basis="estimated",
    )
    for observation in (homologated, estimated):
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-1",
            score=90,
            rationale="Conferido",
        )

    before_supplement = service.select_primary_sample(
        session, workspace.id, "rev-1", estimated_supplement_authorized=False
    )
    after_supplement = service.select_primary_sample(
        session, workspace.id, "rev-1", estimated_supplement_authorized=True
    )
    assert [item.id for item in before_supplement] == [homologated.id]
    assert [item.id for item in after_supplement] == [homologated.id, estimated.id]
    projection = service.report_projection(
        session,
        workspace.id,
        referential_revision="rev-1",
        estimated_supplement_authorized=True,
    )
    assert projection["primary_values_by_basis"] == {
        "homologated": [4500.0],
        "estimated": [4500.0],
    }


def test_directional_objective_changes_estimator_only_and_preserves_contrary_evidence(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    direct_values = [100.0, 200.0, 300.0]
    for index, value in enumerate(direct_values):
        observation = service.create_observation(
            session,
            workspace.id,
            candidates[index].id,
            source_identity=f"authority-value-{index}",
            source_reference=f"authority-value-{index}/record",
            item_key="item-1",
            description="Notebook i7 16GB",
            quantity=1,
            unit="UN",
            unit_price=value,
            total_price=value,
            evidence_quote=f"Notebook — R$ {value}",
            evidence_page=2,
            verification_state="verified",
        )
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-objective",
            score=90,
            rationale="Conferido",
        )

    partial = record(
        service,
        session,
        workspace,
        candidates[3],
        source="authority-contrary",
    )
    service.assess_comparability(
        session,
        workspace.id,
        partial.id,
        referential_revision="rev-objective",
        score=65,
        rationale="Divergência de garantia mantida para auditoria.",
        mismatches=["garantia"],
    )

    neutral = service.report_projection(
        session, workspace.id, referential_revision="rev-objective", objective="neutral"
    )
    upper = service.report_projection(
        session, workspace.id, referential_revision="rev-objective", objective="upper"
    )
    assert neutral["objective"] == "neutral"
    assert upper["objective"] == "upper"
    assert upper["estimator"] == "p75"
    assert upper["recommended_estimate"] == 300.0
    assert neutral["primary_statistics"]["quantidade_amostras"] == 3
    assert upper["primary_statistics"]["quantidade_amostras"] == 3
    assert {row["assessment"]["comparability_status"] for row in neutral["observations"]} == {
        "direct",
        "partial",
    }
    assert upper["sensitivity_analysis"]["partial_included"]["quantidade_amostras"] == 4
    assert upper["contrary_evidence_preserved"] is True


def test_converted_basis_acceptance_does_not_mutate_source_observation(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    source = record(service, session, workspace, candidates[0], source="authority-box")
    assessment = service.assess_comparability(
        session,
        workspace.id,
        source.id,
        referential_revision="rev-box",
        score=92,
        rationale="A fonte publica caixa e a referência exige unidade.",
        price_basis_relation="converted_basis",
    )
    transformation = service.create_price_basis_transformation(
        session,
        workspace.id,
        observation_id=source.id,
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
                "evidence": {
                    "quote": source.evidence_quote,
                    "page": source.evidence_page,
                    "verification_state": "verified",
                    "verification_details": "fixture already verified",
                },
            }
        ],
        rationale="Conversão determinística caixa -> unidade.",
        provenance="test",
    )
    assert transformation.result == 45
    service.accept_price_basis_transformation(
        session,
        workspace.id,
        transformation.id,
        actor="user-1",
        rationale="Conteúdo da caixa conferido.",
    )
    assert source.unit_price == 4500
    with pytest.raises(ValueError, match="imutável"):
        source.unit_price = 45
        session.commit()
    session.rollback()


def test_failed_evidence_never_becomes_direct_and_legacy_values_are_not_promoted(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    failed = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-f",
        verification="failed",
    )
    assessment = service.assess_comparability(
        session,
        workspace.id,
        failed.id,
        referential_revision="rev-1",
        score=99,
        rationale="Score cannot override failed citation verification.",
    )
    assert assessment.comparability_status == "ineligible"
    assert assessment.eligible_for_statistics is False
    projection = service.report_projection(session, workspace.id, referential_revision="rev-1")
    assert projection["primary_statistics"]["quantidade_amostras"] == 0
    assert "legacy_candidate_values_excluded" not in projection


def test_frozen_sample_preserves_transformed_value_and_audit_record(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    source = record(service, session, workspace, candidates[0], source="authority-global")
    assessment = service.assess_comparability(
        session,
        workspace.id,
        source.id,
        referential_revision="rev-1",
        score=95,
        rationale="Valor global e quantidade são evidenciados.",
        price_basis_relation="derived_from_global",
    )
    transformation = service.create_price_basis_transformation(
        session,
        workspace.id,
        observation_id=source.id,
        assessment_id=assessment.id,
        relation="derived_from_global",
        source_basis="global",
        target_basis="unidade",
        source_value_field="total_price",
        divisors=[
            {
                "name": "quantidade",
                "value": 10,
                "unit": "unidades",
                "evidence": {
                    "quote": source.evidence_quote,
                    "page": source.evidence_page,
                    "verification_state": "verified",
                    "verification_details": "fixture already verified",
                },
            }
        ],
        rationale="Decompõe o global pela quantidade evidenciada.",
        provenance="test",
    )
    frozen = service.freeze_sample(
        session,
        workspace.id,
        [assessment.id],
        referential_revision="rev-1",
        research_quantity=10,
    )
    snapshot = service.get_frozen_sample(session, workspace.id, frozen.id)
    assert snapshot["entries"][0]["transformation"]["id"] == transformation.id
    assert snapshot["statistics_measure"] == "unit"
    assert snapshot["statistics_method"] == "deterministic_unit_price_population"
    assert snapshot["statistics_result"]["included_values"] == [450.0]
    assert snapshot["projection"]["primary_statistics"] == snapshot["statistics_result"]
    assert snapshot["projection"]["primary_values"] == [450.0]
    assert snapshot["statistics_result"]["population"][0]["relation"] == "derived_from_global"
    assert snapshot["statistics_result"]["population"][0]["transformation_id"] == transformation.id
    assert snapshot["statistics_result"]["research_quantity"] == 10.0
    assert snapshot["statistics_result"]["estimated_total"] == 4500.0
    assert snapshot["projection"]["research_quantity"] == 10.0
    assert snapshot["projection"]["estimated_total"] == 4500.0
    compiled = ReportService().compilar_dados_candidatos(
        session,
        workspace.id,
        frozen_report_id=frozen.id,
    )
    assert "valores_para_estatistica" not in compiled
    assert compiled["price_evidence"]["primary_values"] == [450.0]
    assert compiled["itens_tabela"][0]["transformed_value"] == 450.0
    assert compiled["itens_tabela"][0]["unidade_coletada"] == "global"
    assert compiled["itens_tabela"][0]["unidade_comparavel"] == "unidade"
    assert compiled["itens_tabela"][0]["unidade"] == "unidade"


def test_frozen_sample_keeps_observation_and_assessment_snapshots(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0], source="authority-a")
    assessment = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-1",
        score=90,
        rationale="Conferido",
    )
    frozen = service.freeze_sample(
        session,
        workspace.id,
        [assessment.id],
        referential_revision="rev-1",
        created_by="user-1",
    )
    snapshot = service.get_frozen_sample(session, workspace.id, frozen.id)
    assert snapshot["sample_hash"]
    assert snapshot["entries"][0]["observation"]["source_identity"] == "authority-a"
    observation.description = "Mutated after freeze"
    with pytest.raises(ValueError, match="imutável"):
        session.commit()
    session.rollback()
    after = service.get_frozen_sample(session, workspace.id, frozen.id)
    assert after["entries"][0]["observation"]["description"] == "Notebook i7 16GB"


def test_report_adapter_uses_only_revisioned_observations_and_keeps_partial_visible(db):
    session, workspace, candidates = db
    candidates[0].valor_estimado = 999999
    session.commit()
    report_service = ReportService()
    with pytest.raises(ValueError, match="revisão referencial ativa"):
        report_service.compilar_dados_candidatos(session, workspace.id)

    service = PriceEvidenceService()
    target_key = confirm_integrated_scope(session, workspace, "rev-1")
    direct = record(service, session, workspace, candidates[0], source="authority-direct")
    partial = record(service, session, workspace, candidates[1], source="authority-partial")
    service.assess_comparability(
        session,
        workspace.id,
        direct.id,
        referential_revision="rev-1",
        score=90,
        rationale="Fonte homologada e unidade conferida.",
        reference_target_key=target_key,
    )
    service.assess_comparability(
        session,
        workspace.id,
        partial.id,
        referential_revision="rev-1",
        score=65,
        rationale="Pequena divergência documentada.",
        reference_target_key=target_key,
    )

    compiled = report_service.compilar_dados_candidatos(
        session, workspace.id, referential_revision="rev-1",
        reference_target_key=target_key,
    )
    assert "valores_para_estatistica" not in compiled
    assert compiled["price_evidence"]["primary_values"] == [4500.0]
    assert {row["evidence_status"] for row in compiled["itens_tabela"]} == {"direct", "partial"}
    assert all("is_legacy_candidate_value" not in row for row in compiled["itens_tabela"])


def test_report_adapter_preserves_distinct_source_primary_sample_after_candidate_filter(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    target_key = confirm_integrated_scope(session, workspace, "rev-shared-source")
    first = record(
        service,
        session,
        workspace,
        candidates[0],
        source="authority-shared",
        item_key="item-1",
    )
    second = record(
        service,
        session,
        workspace,
        candidates[1],
        source="authority-shared",
        item_key="item-2",
    )
    for observation in (first, second):
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-shared-source",
            score=95,
            rationale="Mesma fonte, itens distintos; apenas uma observação pode compor a amostra.",
            reference_target_key=target_key,
        )

    compiled = ReportService().compilar_dados_candidatos(
        session,
        workspace.id,
        candidate_ids=[candidates[0].id, candidates[1].id],
        referential_revision="rev-shared-source",
        reference_target_key=target_key,
    )

    assert compiled["price_evidence"]["collection"]["direct_observations"] == 1
    assert compiled["price_evidence"]["collection"]["distinct_sources"] == 1
    assert compiled["price_evidence"]["primary_statistics"]["quantidade_amostras"] == 1
    assert sum(row["primary_sample"] for row in compiled["itens_tabela"]) == 1


def test_report_adapter_reads_frozen_observation_snapshot(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observation = record(service, session, workspace, candidates[0], source="authority-frozen")
    assessment = service.assess_comparability(
        session,
        workspace.id,
        observation.id,
        referential_revision="rev-1",
        score=90,
        rationale="Fonte conferida antes do congelamento.",
    )
    frozen = service.freeze_sample(
        session,
        workspace.id,
        [assessment.id],
        referential_revision="rev-1",
        created_by="user-1",
    )
    observation.unit_price = 1
    observation.total_price = 1
    observation.source_identity = "mutated-source"
    with pytest.raises(ValueError, match="imutável"):
        session.commit()
    session.rollback()

    compiled = ReportService().compilar_dados_candidatos(
        session, workspace.id, frozen_report_id=frozen.id
    )
    assert compiled["itens_tabela"][0]["valor_total"] == 4500
    assert compiled["itens_tabela"][0]["source_identity"] == "authority-frozen"
    assert "valores_para_estatistica" not in compiled
    assert compiled["price_evidence"]["primary_values"] == [4500]


def test_frozen_report_keeps_distinct_source_primary_sample(db):
    session, workspace, candidates = db
    service = PriceEvidenceService()
    observations = [
        record(
            service,
            session,
            workspace,
            candidates[index],
            source="authority-frozen-shared",
            item_key=f"item-{index}",
        )
        for index in range(2)
    ]
    assessments = [
        service.assess_comparability(
            session,
            workspace.id,
            observation.id,
            referential_revision="rev-frozen-shared",
            score=95,
            rationale="Itens da mesma fonte; a amostra primária deduplica a fonte.",
        )
        for observation in observations
    ]
    frozen = service.freeze_sample(
        session,
        workspace.id,
        [assessment.id for assessment in assessments],
        referential_revision="rev-frozen-shared",
        created_by="user-1",
    )

    compiled = ReportService().compilar_dados_candidatos(
        session, workspace.id, frozen_report_id=frozen.id
    )

    assert compiled["price_evidence"]["collection"]["direct_observations"] == 1
    assert compiled["price_evidence"]["primary_statistics"]["quantidade_amostras"] == 1
    assert sum(row["primary_sample"] for row in compiled["itens_tabela"]) == 1


def test_price_evidence_migration_has_forward_and_rollback_paths():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    from app.core.config import settings

    # The #99 revision intentionally follows #94.  This isolated base does
    # not contain the parent file yet; the integration run executes the same
    # test after #94 is present and verifies the complete chain.
    trajectory_revision = Path(
        "backend/alembic/versions/7a4c9e2f1b08_add_child_trajectory_fields.py"
    )
    if not trajectory_revision.exists():
        pytest.skip("#94 trajectory migration is required before the #99 head")

    database_file = Path(".price-evidence-migration-test.db")
    database_url = f"sqlite:///{database_file.resolve().as_posix()}"
    config = Config("backend/alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    previous_database_url = settings.DATABASE_URL
    settings.DATABASE_URL = None
    engine = None
    try:
        command.upgrade(config, "head")
        engine = create_engine(database_url)
        tables = set(inspect(engine).get_table_names())
        assert {
            "price_observations",
            "price_comparability_assessments",
            "price_basis_transformations",
            "frozen_price_observations",
        }.issubset(tables)
        assert "normalization_proposals" not in tables
        assert "derived_comparable_observations" not in tables
        assessment_columns = {
            column["name"]
            for column in inspect(engine).get_columns(
                "price_comparability_assessments"
            )
        }
        assert "price_basis_relation" in assessment_columns
        assert "derived_observation_id" not in assessment_columns
        assert "is_derived" not in assessment_columns
        frozen_price_columns = {
            column["name"]
            for column in inspect(engine).get_columns("frozen_price_observations")
        }
        assert "transformation_snapshot_json" in frozen_price_columns
        frozen_columns = {
            column["name"] for column in inspect(engine).get_columns("frozen_reports")
        }
        assert {
            "objective",
            "objective_threshold",
            "objective_referential_revision",
            "limitation",
            "sensitivity_analysis_json",
            "statistics_measure",
            "statistics_method",
            "statistics_result_json",
        }.issubset(frozen_columns)
        # #94 owns the parent migration; #99 is deliberately chained after
        # it so the two additive schemas have one deterministic Alembic head.
        command.downgrade(config, "7a4c9e2f1b08")
        tables = set(inspect(engine).get_table_names())
        assert not {
            "price_observations",
            "price_comparability_assessments",
            "price_basis_transformations",
            "frozen_price_observations",
        }.intersection(tables)
    finally:
        settings.DATABASE_URL = previous_database_url
        if engine is not None:
            engine.dispose()
        database_file.unlink(missing_ok=True)
