from __future__ import annotations

from copy import deepcopy

from evals.price_research import EvaluationPacket
from evals.price_research.replay import ReplayEvaluator


def _packet_payload() -> dict:
    projection = {
        "records": [
            {
                "observation_id": "obs-1",
                "decision_id": "dec-1",
                "source_id": "src-1",
                "target_id": "target-1",
                "source_identity": "pncp:contract:item:1",
                "original": {
                    "unit": "UNIDADE",
                    "quantity": 12,
                    "unit_price": 798.0,
                    "total_price": 9576.0,
                    "price_basis": "homologated",
                },
                "comparable": {
                    "unit": "MES",
                    "value": 798.0,
                    "price_basis_relation": "derived_from_global",
                },
                "evidence_ids": ["ev-1"],
            }
        ]
    }
    return {
        "schema_version": 1,
        "metadata": {
            "case_id": "case-1",
            "run_id": "run-1",
            "captured_at": "2026-11-15T20:00:00-03:00",
            "source_type": "maestro",
        },
        "referential": {
            "revision_id": "rev-1",
            "targets": [
                {
                    "target_id": "target-1",
                    "description": "Elevador similar a 600/630 kg",
                    "unit": "MES",
                    "quantity": 12,
                }
            ],
            "tolerances": [],
            "restrictions": [],
            "flexibilities": [],
            "target_basis": "mensal",
        },
        "observations": [
            {
                "observation_id": "obs-1",
                "source_id": "src-1",
                "description": "Manutencao de elevador com pecas",
                "unit": "UNIDADE",
                "quantity": 12,
                "unit_price": 798.0,
                "total_price": 9576.0,
                "period": "12 meses",
                "price_basis": "homologated",
                "evidence_ids": ["ev-1"],
            }
        ],
        "decisions": [
            {
                "decision_id": "dec-1",
                "observation_id": "obs-1",
                "target_id": "target-1",
                "status": "accepted",
                "rationale": "Comparavel.",
                "price_basis_relation": "derived_from_global",
                "transformation": {
                    "operation": "divide",
                    "source_value": 9576.0,
                    "divisors": [12],
                    "result": 798.0,
                    "source_unit": "UNIDADE",
                    "target_unit": "MES",
                    "evidence_ids": ["ev-1"],
                },
            }
        ],
        "sources": [
            {
                "source_id": "src-1",
                "identity": "pncp:contract:item:1",
                "locator": "PNCP contract item 1",
                "title": "Contrato",
            }
        ],
        "evidence": [
            {
                "evidence_id": "ev-1",
                "source_id": "src-1",
                "observation_id": "obs-1",
                "locator": "item 1",
                "quote": "Qtd 12; unitario 798; total 9576",
            }
        ],
        "final_answer": "Fonte comparavel.",
        "deterministic_output": projection,
    }


class StableAdapter:
    def __call__(self, packet: dict) -> dict:
        return deepcopy(packet["deterministic_output"])


def test_replay_exposes_eight_named_objective_invariants():
    packet = EvaluationPacket.from_dict(_packet_payload())

    result = ReplayEvaluator(StableAdapter()).evaluate(packet)

    assert result.passed is True
    assert [check.name for check in result.checks] == [
        "snapshot_integrity",
        "reproducibility",
        "arithmetic_correctness",
        "unit_and_price_basis_preservation",
        "identity_and_deduplication",
        "provenance",
        "projection_fidelity",
        "known_regression_protection",
    ]
    assert all(check.passed for check in result.checks)
    assert "research_quality_score" not in result.to_dict()


def test_replay_detects_projection_and_arithmetic_regressions():
    payload = _packet_payload()
    payload["observations"][0]["total_price"] = 9999.0
    packet = EvaluationPacket.from_dict(payload)

    def broken_adapter(raw: dict) -> dict:
        output = deepcopy(raw["deterministic_output"])
        output["records"][0]["source_identity"] = "wrong-source"
        output["records"][0]["comparable"]["value"] = 1.0
        return output

    result = ReplayEvaluator(broken_adapter).evaluate(packet)
    by_name = {check.name: check for check in result.checks}

    assert result.passed is False
    assert by_name["arithmetic_correctness"].passed is False
    assert by_name["identity_and_deduplication"].passed is False
    assert by_name["projection_fidelity"].passed is False
    assert by_name["known_regression_protection"].passed is False


def test_replay_detects_nondeterministic_adapter():
    packet = EvaluationPacket.from_dict(_packet_payload())
    calls = 0

    def unstable_adapter(raw: dict) -> dict:
        nonlocal calls
        calls += 1
        output = deepcopy(raw["deterministic_output"])
        output["nonce"] = calls
        return output

    result = ReplayEvaluator(unstable_adapter).evaluate(packet)
    by_name = {check.name: check for check in result.checks}

    assert by_name["reproducibility"].passed is False


def test_same_observation_may_be_projected_once_per_distinct_target():
    payload = _packet_payload()
    payload["referential"]["targets"].append(
        {
            "target_id": "target-2",
            "description": "Segundo item de elevador compativel",
            "unit": "MES",
            "quantity": 12,
        }
    )
    second_decision = deepcopy(payload["decisions"][0])
    second_decision["decision_id"] = "dec-2"
    second_decision["target_id"] = "target-2"
    payload["decisions"].append(second_decision)
    second_record = deepcopy(payload["deterministic_output"]["records"][0])
    second_record["decision_id"] = "dec-2"
    second_record["target_id"] = "target-2"
    payload["deterministic_output"]["records"].append(second_record)

    result = ReplayEvaluator(StableAdapter()).evaluate(EvaluationPacket.from_dict(payload))
    by_name = {check.name: check for check in result.checks}

    assert by_name["identity_and_deduplication"].passed is True
    assert by_name["projection_fidelity"].passed is True
