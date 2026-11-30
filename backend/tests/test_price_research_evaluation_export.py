from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
    WorkspaceConversation,
    WorkspaceTurn,
)
from app.price_research.evaluation_export import build_evaluation_packet_payload
from app.price_research.evaluation_export import capture_evaluation_packet_payload
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core.referential import ReferentialRevisionService


def test_export_builder_creates_self_contained_packet_from_app_snapshots():
    payload = build_evaluation_packet_payload(
        case_id="elevator-600kg",
        run_id="turn-123",
        captured_at=datetime(2026, 11, 15, 20, 0, tzinfo=timezone.utc),
        source_type="maestro",
        referential_revision_id="rev-1",
        referential_snapshot={
            "entry_reference": {
                "itens": [{"descricao": "Elevador 600 kg", "unidade": "MÊS"}]
            },
            "flexibilities": ["capacidade similar aceita"],
        },
        targets=[
            {
                "key": "rev-1:item:1",
                "description": "Elevador 600 kg",
                "unit": "MÊS",
                "quantity": 12,
            }
        ],
        observations=[
            {
                "id": "obs-1",
                "source_identity": "pncp:contract-1",
                "source_reference": "PNCP contract-1 item 1",
                "source_url": "https://example.test/contract-1",
                "source_document_name": "Contrato 1.pdf",
                "description": "Manutenção com peças",
                "unit": "UNIDADE",
                "quantity": 12,
                "unit_price": 798.0,
                "total_price": 9576.0,
                "observed_at": "2026-05-21",
                "price_basis": "homologated",
                "evidence_quote": "Qtd 12; unitário 798; total 9576",
                "evidence_locator": "item 1",
            }
        ],
        assessments=[
            {
                "id": "assessment-1",
                "observation_id": "obs-1",
                "reference_target_key": "rev-1:item:1",
                "score": 95,
                "comparability_status": "direct",
                "eligible_for_statistics": True,
                "price_basis_relation": "derived_from_global",
                "rationale": "Comparável.",
                "dimension_scores": {"escopo": 1.0},
                "mismatches": [],
            }
        ],
        transformations=[
            {
                "id": "tr-1",
                "assessment_id": "assessment-1",
                "observation_id": "obs-1",
                "relation": "derived_from_global",
                "source_basis": "UNIDADE",
                "target_basis": "MÊS",
                "source_value": 9576.0,
                "divisors": [12],
                "formula": "9576 / 12",
                "result": 798.0,
                "provenance": "source total divided by 12 months",
            }
        ],
        final_answer="Fonte comparável encontrada.",
        metadata={
            "workspace_id": "ws-1",
            "conversation_id": "conv-1",
            "case_id": "must-not-override",
            "run_id": "must-not-override",
        },
    )

    assert payload["metadata"]["case_id"] == "elevator-600kg"
    assert payload["metadata"]["run_id"] == "turn-123"
    assert payload["metadata"]["workspace_id"] == "ws-1"
    assert payload["referential"]["targets"][0]["target_id"] == "rev-1:item:1"
    assert payload["referential"]["criteria_snapshot"]["flexibilities"] == [
        "capacidade similar aceita"
    ]
    assert payload["observations"][0]["source_id"].startswith("src-")
    assert payload["observations"][0]["evidence_ids"] == ["ev-obs-1"]
    assert payload["decisions"][0]["status"] == "accepted"
    assert payload["decisions"][0]["transformation"]["operation"] == "divide"
    assert payload["decisions"][0]["transformation"]["result"] == 798.0
    assert payload["evidence"][0]["quote"].startswith("Qtd 12")
    assert payload["final_answer"] == "Fonte comparável encontrada."
    assert payload["deterministic_output"] is None


def test_database_capture_is_detached_from_later_workspace_changes(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with factory() as db:
            workspace = Workspace(
                id="ws-capture",
                descricao_necessidade="Manutenção de elevadores",
                criterios_json='{"entry_reference":{"itens":[{"numero":"1","descricao":"Elevador 600 kg","unidade":"MÊS","quantidade":12}]}}',
                status="ready",
            )
            candidate = WorkspaceCandidate(
                id=501,
                workspace_id=workspace.id,
                numero_controle_pncp="capture-source",
                title="Fonte",
            )
            conversation = WorkspaceConversation(
                id="conv-capture", workspace_id=workspace.id, title="Teste",
                sdk_conversation_id="agy-capture", sdk_storage_path="test-history"
            )
            turn = WorkspaceTurn(
                id="turn-capture",
                workspace_id=workspace.id,
                conversation_id=conversation.id,
                outcome_status="completed",
                completed_at=datetime.now(timezone.utc),
            )
            db.add_all((workspace, candidate, conversation, turn))
            db.commit()

            referentials = ReferentialRevisionService(CandidateDecisionService())
            referentials.confirm_revision(db, workspace.id, "rev-1", actor="test")
            evidence = PriceEvidenceService()
            observation = evidence.create_observation(
                db,
                workspace.id,
                candidate.id,
                source_identity="pncp:capture",
                source_reference="pncp:capture/item/1",
                item_key="1",
                description="Manutenção com peças",
                unit="MÊS",
                quantity=12,
                unit_price=800,
                total_price=9600,
                observed_at="2026-11-01",
                price_basis="homologated",
                evidence_quote="Mensal R$ 800,00 por 12 meses.",
                verification_state="verified",
                admission_operation_id="capture-op",
            )
            evidence.assess_comparability(
                db,
                workspace.id,
                observation.id,
                referential_revision="rev-1",
                reference_target_key="rev-1:item:1",
                score=95,
                rationale="Comparável.",
                evidence_satisfied=True,
                unit_understood=True,
                price_basis_accepted=True,
                price_basis_relation="same_basis",
            )
            db.add(
                WorkspaceChat(
                    workspace_id=workspace.id,
                    conversation_id=conversation.id,
                    turn_id=turn.id,
                    role="assistant",
                    content="Resposta legada obsoleta.",
                )
            )
            db.commit()

            from app.services.maestro_agui_runtime import MaestroAguiRuntime

            async def completed_answer(self, scope, user_message_id=None):
                assert scope.workspace_id == workspace.id
                assert scope.conversation_id == conversation.id
                assert user_message_id is None
                return "Resultado final capturado."

            monkeypatch.setattr(MaestroAguiRuntime, "final_answer", completed_answer)
            packet = capture_evaluation_packet_payload(
                db,
                workspace_id=workspace.id,
                case_id="capture-case",
                run_id=turn.id,
                conversation_id=conversation.id,
            )
            captured_price = packet["observations"][0]["unit_price"]

            db.delete(workspace)
            db.commit()

            assert db.query(Workspace).filter_by(id="ws-capture").first() is None
            assert captured_price == 800
            assert packet["observations"][0]["unit_price"] == 800
            assert packet["final_answer"] == "Resultado final capturado."
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_export_builder_keeps_only_latest_effective_decision_per_observation_target():
    common = dict(
        case_id="decision-history",
        run_id="run-1",
        captured_at="2026-11-15T20:00:00Z",
        source_type="maestro",
        referential_revision_id="rev-1",
        referential_snapshot={},
        targets=[{"key": "target-1", "description": "Elevador", "unit": "MÊS"}],
        observations=[
            {
                "id": "obs-1",
                "source_identity": "source-1",
                "description": "Manutenção",
                "unit": "MÊS",
                "quantity": 1,
                "unit_price": 100,
                "total_price": 100,
                "price_basis": "homologated",
            }
        ],
        transformations=[],
        final_answer=None,
    )

    payload = build_evaluation_packet_payload(
        **common,
        assessments=[
            {
                "id": "old-direct",
                "observation_id": "obs-1",
                "reference_target_key": "target-1",
                "comparability_status": "direct",
                "rationale": "Primeira avaliação.",
            },
            {
                "id": "new-rejected",
                "observation_id": "obs-1",
                "reference_target_key": "target-1",
                "comparability_status": "rejected",
                "rationale": "Reavaliação mais recente.",
            },
        ],
    )

    assert [row["decision_id"] for row in payload["decisions"]] == ["new-rejected"]
    assert payload["decisions"][0]["status"] == "rejected"
