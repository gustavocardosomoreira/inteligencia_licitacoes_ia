from __future__ import annotations

import json

import pytest

from evals.price_research import EvaluationPacket, PacketStore, PacketValidationError


def _packet_payload() -> dict:
    return {
        "schema_version": 1,
        "metadata": {
            "case_id": "elevator-600kg",
            "run_id": "run-001",
            "captured_at": "2026-11-15T20:00:00-03:00",
            "source_type": "maestro",
            "app_commit": "abc123",
            "model": "nemotron",
        },
        "referential": {
            "revision_id": "rev-1",
            "targets": [
                {
                    "target_id": "rev-1:item:3",
                    "description": "Manutencao de elevador 600/630 kg com pecas",
                    "unit": "MES",
                    "quantity": 12,
                }
            ],
            "tolerances": ["capacidades similares sao aceitas"],
            "restrictions": [],
            "flexibilities": ["nao focar em especificacoes acessorias"],
            "target_basis": "mensal por elevador",
        },
        "observations": [
            {
                "observation_id": "obs-1",
                "source_id": "src-1",
                "description": "Manutencao preventiva e corretiva com pecas",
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
                "target_id": "rev-1:item:3",
                "status": "accepted",
                "rationale": "Escopo e capacidade materialmente comparaveis.",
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
                "identity": "pncp:10651417000178-1-000070/2026:item:1",
                "locator": "PNCP 10651417000178-1-000070/2026 item 1",
                "title": "Contrato de manutencao de elevador",
            }
        ],
        "evidence": [
            {
                "evidence_id": "ev-1",
                "source_id": "src-1",
                "observation_id": "obs-1",
                "locator": "item 1",
                "quote": "8 passageiros / 630 kg; quantidade 12; valor unitario 798; total 9576",
            }
        ],
        "final_answer": "Uma fonte comparavel foi encontrada.",
        "deterministic_output": None,
    }


def test_packet_store_is_append_only_and_survives_without_application_state(tmp_path):
    packet = EvaluationPacket.from_dict(_packet_payload())
    store = PacketStore(tmp_path)

    path = store.save(packet)
    first_bytes = path.read_bytes()

    loaded = store.load("elevator-600kg", "run-001")
    assert loaded.to_dict() == packet.to_dict()
    assert json.loads(first_bytes)["metadata"]["run_id"] == "run-001"

    with pytest.raises(FileExistsError):
        store.save(packet)

    assert path.read_bytes() == first_bytes


def test_packet_rejects_broken_internal_links():
    payload = _packet_payload()
    payload["evidence"][0]["source_id"] = "missing-source"

    with pytest.raises(PacketValidationError, match="missing-source"):
        EvaluationPacket.from_dict(payload)


def test_historical_decision_may_keep_unknown_target_unavailable():
    payload = _packet_payload()
    payload["decisions"][0]["target_id"] = None
    payload["deterministic_output"] = None

    packet = EvaluationPacket.from_dict(payload)

    assert packet.to_dict()["decisions"][0]["target_id"] is None
