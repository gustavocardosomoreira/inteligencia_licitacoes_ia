from __future__ import annotations

import pytest

from evals.price_research.semantic import (
    SEMANTIC_QUESTIONS,
    SemanticJudgment,
    build_semantic_case,
)

from .test_replay import _packet_payload
from evals.price_research import EvaluationPacket


def test_semantic_case_uses_contract_questions_without_global_recall():
    packet = EvaluationPacket.from_dict(_packet_payload())

    case = build_semantic_case(packet)

    assert len(SEMANTIC_QUESTIONS) == 12
    assert len(case["questions"]) == 12
    rendered = " ".join(question["question"] for question in case["questions"]).lower()
    assert "all sources" not in rendered
    assert "global recall" not in rendered
    assert case["instructions"]["allowed_ratings"] == [
        "strong",
        "acceptable",
        "weak",
        "not_evaluable",
    ]
    assert case["packet"]["metadata"]["run_id"] == "run-1"
    rules = " ".join(case["instructions"]["rules"]).lower()
    assert "deliberate deviation" in rules
    assert "technically justified" in rules
    assert "user-authorized" in rules


def test_semantic_judgment_requires_all_questions_and_supported_labels():
    answers = [
        {
            "question_id": question["id"],
            "rating": "acceptable",
            "rationale": "Supported by the preserved packet.",
        }
        for question in SEMANTIC_QUESTIONS
    ]

    judgment = SemanticJudgment.from_dict(
        {
            "case_id": "case-1",
            "run_id": "run-1",
            "answers": answers,
            "baseline_relation": None,
            "summary": "Overall acceptable.",
        }
    )
    assert len(judgment.answers) == 12

    answers[0]["rating"] = "excellent"
    with pytest.raises(ValueError, match="excellent"):
        SemanticJudgment.from_dict(
            {
                "case_id": "case-1",
                "run_id": "run-1",
                "answers": answers,
                "baseline_relation": None,
                "summary": "Invalid.",
            }
        )
