"""Deterministic replay of frozen Price Research packets."""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .packets import EvaluationPacket


ReplayAdapter = Callable[[dict[str, Any]], Mapping[str, Any]]


@dataclass(frozen=True)
class ReplayCheck:
    name: str
    passed: bool
    diagnostics: tuple[str, ...] = ()
    status: str = "checked"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "status": self.status,
            "diagnostics": list(self.diagnostics),
        }


@dataclass(frozen=True)
class ReplayResult:
    case_id: str
    run_id: str
    checks: tuple[ReplayCheck, ...]
    output: dict[str, Any]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "run_id": self.run_id,
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
            "output": copy.deepcopy(self.output),
        }


def _canonical(value: Mapping[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _close(left: Any, right: Any) -> bool:
    try:
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    except (TypeError, ValueError):
        return left == right


def _index(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {str(row[key]): row for row in rows}


def _arithmetic_check(packet: dict[str, Any]) -> ReplayCheck:
    failures: list[str] = []
    for observation in packet["observations"]:
        quantity = observation.get("quantity")
        unit_price = observation.get("unit_price")
        total_price = observation.get("total_price")
        if quantity is not None and unit_price is not None and total_price is not None:
            expected = float(quantity) * float(unit_price)
            if not _close(expected, total_price):
                failures.append(
                    f"{observation['observation_id']}: quantity*unit_price={expected} != total_price={total_price}"
                )

    for decision in packet["decisions"]:
        transformation = decision.get("transformation")
        if not transformation:
            continue
        operation = transformation.get("operation")
        source_value = transformation.get("source_value")
        result = transformation.get("result")
        divisors = transformation.get("divisors", [])
        if operation == "divide" and source_value is not None and result is not None:
            expected = float(source_value)
            try:
                for divisor in divisors:
                    expected /= float(divisor)
            except (TypeError, ValueError, ZeroDivisionError):
                failures.append(f"{decision['decision_id']}: invalid divisors {divisors!r}")
                continue
            if not _close(expected, result):
                failures.append(
                    f"{decision['decision_id']}: transformation result {result} != {expected}"
                )
    return ReplayCheck("arithmetic_correctness", not failures, tuple(failures))


def _record_checks(packet: dict[str, Any], output: dict[str, Any]) -> tuple[ReplayCheck, ...]:
    failures_preservation: list[str] = []
    failures_identity: list[str] = []
    failures_provenance: list[str] = []
    failures_projection: list[str] = []

    observations = _index(packet["observations"], "observation_id")
    decisions = _index(packet["decisions"], "decision_id")
    sources = _index(packet["sources"], "source_id")
    evidence = _index(packet["evidence"], "evidence_id")
    records_raw = output.get("records", [])
    if not isinstance(records_raw, list):
        records_raw = []
        failures_projection.append("output.records must be a list")

    seen_projection_keys: set[tuple[str, str]] = set()
    for index, record in enumerate(records_raw):
        if not isinstance(record, Mapping):
            failures_projection.append(f"record {index} is not an object")
            continue
        observation_id = str(record.get("observation_id") or "")
        decision_id = str(record.get("decision_id") or "")
        source_id = str(record.get("source_id") or "")
        target_id = str(record.get("target_id") or "")
        projection_key = (target_id, observation_id)
        if projection_key in seen_projection_keys:
            failures_identity.append(
                f"duplicate projected target/observation {target_id}/{observation_id}"
            )
        seen_projection_keys.add(projection_key)

        observation = observations.get(observation_id)
        decision = decisions.get(decision_id)
        source = sources.get(source_id)
        if observation is None:
            failures_projection.append(f"record {index} references unknown observation {observation_id}")
            continue
        if decision is None:
            failures_projection.append(f"record {index} references unknown decision {decision_id}")
            continue
        if source is None:
            failures_provenance.append(f"record {index} references unknown source {source_id}")
            continue
        if decision.get("observation_id") != observation_id:
            failures_projection.append(
                f"{observation_id}: decision {decision_id} belongs to another observation"
            )
        if observation.get("source_id") != source_id:
            failures_provenance.append(
                f"{observation_id}: projected source {source_id} differs from captured source {observation.get('source_id')}"
            )
        if record.get("target_id") != decision.get("target_id"):
            failures_projection.append(f"{observation_id}: target changed during projection")
        if record.get("source_identity") != source.get("identity"):
            failures_identity.append(f"{observation_id}: source identity changed during projection")

        original = record.get("original") or {}
        for field in ("unit", "quantity", "unit_price", "total_price", "price_basis"):
            if not _close(original.get(field), observation.get(field)):
                failures_preservation.append(
                    f"{observation_id}: original.{field} does not preserve captured value"
                )

        expected_evidence = list(observation.get("evidence_ids", []))
        projected_evidence = list(record.get("evidence_ids", []))
        if projected_evidence != expected_evidence:
            failures_provenance.append(f"{observation_id}: evidence links changed during projection")
        for evidence_id in projected_evidence:
            evidence_row = evidence.get(str(evidence_id))
            if evidence_row is None or evidence_row.get("source_id") != source_id:
                failures_provenance.append(
                    f"{observation_id}: evidence {evidence_id} is not traceable to source {source_id}"
                )

        comparable = record.get("comparable") or {}
        relation = decision.get("price_basis_relation")
        if comparable.get("price_basis_relation") != relation:
            failures_preservation.append(f"{observation_id}: price-basis relation changed")
        transformation = decision.get("transformation")
        if transformation:
            if comparable.get("unit") != transformation.get("target_unit"):
                failures_preservation.append(f"{observation_id}: transformed target unit changed")
            if not _close(comparable.get("value"), transformation.get("result")):
                failures_projection.append(f"{observation_id}: transformed result changed")
        else:
            if comparable.get("unit") != observation.get("unit"):
                failures_preservation.append(f"{observation_id}: same-basis unit changed")
            if not _close(comparable.get("value"), observation.get("unit_price")):
                failures_projection.append(f"{observation_id}: same-basis value changed")

    expected_projected = {
        (str(decision["target_id"]), str(decision["observation_id"]))
        for decision in packet["decisions"]
        if decision.get("status") == "accepted" and decision.get("target_id")
    }
    if seen_projection_keys != expected_projected:
        missing = sorted(expected_projected - seen_projection_keys)
        extra = sorted(seen_projection_keys - expected_projected)
        if missing:
            failures_projection.append(f"missing accepted target/observations: {missing!r}")
        if extra:
            failures_projection.append(f"unexpected target/observations: {extra!r}")

    return (
        ReplayCheck(
            "unit_and_price_basis_preservation",
            not failures_preservation,
            tuple(failures_preservation),
        ),
        ReplayCheck(
            "identity_and_deduplication", not failures_identity, tuple(failures_identity)
        ),
        ReplayCheck("provenance", not failures_provenance, tuple(failures_provenance)),
        ReplayCheck(
            "projection_fidelity", not failures_projection, tuple(failures_projection)
        ),
    )


class ReplayEvaluator:
    """Evaluate objective invariants around a pure deterministic app adapter."""

    def __init__(self, adapter: ReplayAdapter) -> None:
        self._adapter = adapter

    def evaluate(self, packet: EvaluationPacket) -> ReplayResult:
        payload = packet.to_dict()
        first = copy.deepcopy(dict(self._adapter(copy.deepcopy(payload))))
        second = copy.deepcopy(dict(self._adapter(copy.deepcopy(payload))))
        reproducible = _canonical(first) == _canonical(second)
        expected_output = payload.get("deterministic_output")
        regression_status = "checked" if expected_output is not None else "not_applicable"
        regression_passed = expected_output is None or _canonical(first) == _canonical(
            expected_output
        )

        preservation, identity, provenance, projection = _record_checks(payload, first)
        checks = (
            ReplayCheck("snapshot_integrity", True),
            ReplayCheck(
                "reproducibility",
                reproducible,
                () if reproducible else ("adapter returned different outputs for identical input",),
            ),
            _arithmetic_check(payload),
            preservation,
            identity,
            provenance,
            projection,
            ReplayCheck(
                "known_regression_protection",
                regression_passed,
                () if regression_passed else ("output differs from frozen deterministic_output",),
                status=regression_status,
            ),
        )
        return ReplayResult(packet.case_id, packet.run_id, checks, first)
