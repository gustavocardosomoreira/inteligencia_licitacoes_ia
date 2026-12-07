from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from evals.price_research import EvaluationPacket
from evals.price_research.replay import ReplayEvaluator


REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.price_research.evaluation_adapter import project_evaluation_packet  # noqa: E402
from app.price_research.evaluation_export import build_evaluation_packet_payload  # noqa: E402


def test_app_export_to_independent_replay_contract():
    payload = build_evaluation_packet_payload(
        case_id="boundary-case",
        run_id="boundary-run",
        captured_at=datetime(2026, 11, 15, 20, 0, tzinfo=timezone.utc),
        source_type="maestro",
        referential_revision_id="rev-1",
        referential_snapshot={},
        targets=[
            {
                "key": "target-1",
                "description": "Manutencao de elevador",
                "unit": "MES",
                "quantity": 12,
            }
        ],
        observations=[
            {
                "id": "obs-1",
                "source_identity": "pncp:source-1",
                "source_reference": "pncp:source-1/item/1",
                "description": "Manutencao mensal com pecas",
                "unit": "MES",
                "quantity": 12,
                "unit_price": 800.0,
                "total_price": 9600.0,
                "price_basis": "homologated",
                "evidence_quote": "Mensal R$ 800,00 por 12 meses.",
            }
        ],
        assessments=[
            {
                "id": "dec-1",
                "observation_id": "obs-1",
                "reference_target_key": "target-1",
                "comparability_status": "direct",
                "eligible_for_statistics": True,
                "price_basis_relation": "same_basis",
                "rationale": "Comparavel.",
            }
        ],
        transformations=[],
        final_answer="Resultado.",
    )

    packet = EvaluationPacket.from_dict(payload)
    result = ReplayEvaluator(project_evaluation_packet).evaluate(packet)

    assert result.passed is True
    assert result.output["records"][0]["comparable"]["value"] == 800.0
    assert result.checks[-1].status == "not_applicable"
