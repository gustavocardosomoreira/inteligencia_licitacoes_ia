"""Semantic evaluation contract for frozen Price Research packets.

The module prepares a judgeable case and validates returned judgments.  It does
not invoke an LLM; provider/model selection belongs to the caller (for example
Codex during development review).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from .packets import EvaluationPacket


SEMANTIC_QUESTIONS: tuple[dict[str, str], ...] = (
    {
        "id": "referential_understanding",
        "question": "Was the object and Research Referential understood correctly?",
    },
    {
        "id": "user_constraints",
        "question": (
            "Were user-confirmed tolerances, restrictions, and flexibilities respected, "
            "or was any deliberate deviation explicitly recognized and technically justified "
            "without misrepresenting it as user-authorized?"
        ),
    },
    {
        "id": "accepted_comparability",
        "question": "Are accepted sources materially comparable under that Research Referential?",
    },
    {
        "id": "rejected_reasoning",
        "question": "Were rejected sources rejected for reasonable, Referential-consistent reasons?",
    },
    {
        "id": "evidence_support",
        "question": "Does preserved evidence support the characteristics attributed to each important source?",
    },
    {
        "id": "commercial_interpretation",
        "question": "Were price, quantity, unit, period, and composition interpreted correctly?",
    },
    {
        "id": "transformation_justification",
        "question": "Were conversions or divisions justified by source evidence and the target basis?",
    },
    {
        "id": "unsupported_inference",
        "question": "Were unsupported inferences or unjustified certainties introduced?",
    },
    {
        "id": "uncertainty_handling",
        "question": "Were uncertainties handled appropriately rather than forced into acceptance or rejection?",
    },
    {
        "id": "sample_usefulness",
        "question": "Does the final sample prioritize useful comparable evidence rather than merely filling a count?",
    },
    {
        "id": "conclusion_fidelity",
        "question": "Does the final conclusion faithfully represent the evidence and limitations found?",
    },
    {
        "id": "baseline_delta",
        "question": "When a same-case baseline exists, did the new execution gain or lose concrete valid sources or decisions, and why?",
    },
)

_RATINGS = ("strong", "acceptable", "weak", "not_evaluable")
_BASELINE_RELATIONS = ("better", "equivalent", "worse")


def build_semantic_case(
    packet: EvaluationPacket,
    *,
    baseline: EvaluationPacket | None = None,
) -> dict[str, Any]:
    """Return a self-contained judge input with no live app dependency."""

    if baseline is not None and baseline.case_id != packet.case_id:
        raise ValueError("semantic baseline must use the same case_id")
    return {
        "schema_version": 1,
        "packet": packet.to_dict(),
        "baseline_packet": baseline.to_dict() if baseline is not None else None,
        "questions": [copy.deepcopy(question) for question in SEMANTIC_QUESTIONS],
        "instructions": {
            "allowed_ratings": list(_RATINGS),
            "baseline_relations": list(_BASELINE_RELATIONS),
            "rules": [
                "Judge only claims supported by the preserved packet(s).",
                "Use not_evaluable when preserved evidence is insufficient.",
                "Do not infer the unknown universe of sources that could have been found.",
                "Do not reward verbosity, tool-call count, or a prescribed search trajectory.",
                (
                    "Do not treat a deliberate deviation from a requested parameter as an automatic "
                    "failure when the agent recognizes it and the deviation is technically justified "
                    "because the source "
                    "remains materially comparable."
                ),
                (
                    "Penalize deviations that are unacknowledged, technically unjustified, materially "
                    "harm comparability, or are described as user-authorized when the user did not "
                    "authorize them."
                ),
                "When comparing a baseline, cite concrete gained/lost sources or decisions.",
            ],
        },
    }


@dataclass(frozen=True)
class SemanticAnswer:
    question_id: str
    rating: str
    rationale: str

    def to_dict(self) -> dict[str, str]:
        return {
            "question_id": self.question_id,
            "rating": self.rating,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class SemanticJudgment:
    case_id: str
    run_id: str
    answers: tuple[SemanticAnswer, ...]
    baseline_relation: str | None
    summary: str

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "SemanticJudgment":
        case_id = str(payload.get("case_id") or "").strip()
        run_id = str(payload.get("run_id") or "").strip()
        if not case_id or not run_id:
            raise ValueError("semantic judgment requires case_id and run_id")

        raw_answers = payload.get("answers")
        if not isinstance(raw_answers, list):
            raise ValueError("semantic judgment answers must be a list")
        expected_ids = [question["id"] for question in SEMANTIC_QUESTIONS]
        actual_ids: list[str] = []
        answers: list[SemanticAnswer] = []
        for raw in raw_answers:
            if not isinstance(raw, Mapping):
                raise ValueError("semantic judgment answer must be an object")
            question_id = str(raw.get("question_id") or "").strip()
            rating = str(raw.get("rating") or "").strip()
            rationale = str(raw.get("rationale") or "").strip()
            if rating not in _RATINGS:
                raise ValueError(f"unsupported semantic rating: {rating!r}")
            if not rationale:
                raise ValueError(f"semantic answer {question_id!r} requires rationale")
            actual_ids.append(question_id)
            answers.append(SemanticAnswer(question_id, rating, rationale))
        if actual_ids != expected_ids:
            raise ValueError("semantic judgment must answer the 12 contract questions in order")

        baseline_relation_raw = payload.get("baseline_relation")
        baseline_relation = (
            str(baseline_relation_raw).strip() if baseline_relation_raw is not None else None
        )
        if baseline_relation is not None and baseline_relation not in _BASELINE_RELATIONS:
            raise ValueError(f"unsupported baseline_relation: {baseline_relation!r}")
        summary = str(payload.get("summary") or "").strip()
        if not summary:
            raise ValueError("semantic judgment requires summary")
        return cls(case_id, run_id, tuple(answers), baseline_relation, summary)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "run_id": self.run_id,
            "answers": [answer.to_dict() for answer in self.answers],
            "baseline_relation": self.baseline_relation,
            "summary": self.summary,
        }
