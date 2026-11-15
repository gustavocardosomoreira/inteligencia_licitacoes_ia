from app.price_research.evaluation_adapter import project_evaluation_packet


def test_evaluation_adapter_projects_captured_decision_without_database():
    packet = {
        "observations": [
            {
                "observation_id": "obs-1",
                "source_id": "src-1",
                "unit": "UNIDADE",
                "quantity": 12,
                "unit_price": 798.0,
                "total_price": 9576.0,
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
                "price_basis_relation": "derived_from_global",
                "eligible_for_statistics": True,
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
            }
        ],
    }

    output = project_evaluation_packet(packet)

    assert output == {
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


def test_evaluation_adapter_ignores_nonaccepted_decisions():
    packet = {
        "observations": [
            {
                "observation_id": "obs-1",
                "source_id": "src-1",
                "unit": "MES",
                "quantity": 1,
                "unit_price": 100.0,
                "total_price": 100.0,
                "price_basis": "homologated",
                "evidence_ids": [],
            }
        ],
        "decisions": [
            {
                "decision_id": "dec-1",
                "observation_id": "obs-1",
                "target_id": "target-1",
                "status": "rejected",
                "price_basis_relation": "same_basis",
            }
        ],
        "sources": [{"source_id": "src-1", "identity": "source-1"}],
    }

    assert project_evaluation_packet(packet) == {"records": []}


def test_evaluation_adapter_does_not_invent_missing_historical_target():
    packet = {
        "observations": [
            {
                "observation_id": "obs-legacy",
                "source_id": "src-legacy",
                "unit": "MÊS",
                "quantity": 1,
                "unit_price": 100.0,
                "total_price": 100.0,
                "price_basis": "homologated",
                "evidence_ids": [],
            }
        ],
        "decisions": [
            {
                "decision_id": "dec-legacy",
                "observation_id": "obs-legacy",
                "target_id": None,
                "status": "accepted",
                "price_basis_relation": "same_basis",
            }
        ],
        "sources": [{"source_id": "src-legacy", "identity": "legacy-source"}],
    }

    assert project_evaluation_packet(packet) == {"records": []}
