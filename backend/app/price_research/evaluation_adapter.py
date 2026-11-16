"""Pure deterministic adapter used by the external Price Research evaluator.

The function in this module deliberately accepts plain mappings and returns
plain data.  It is the narrow seam through which deterministic replay can test
application behavior without importing ORM state into the evaluator.
"""

from __future__ import annotations

from typing import Any, Mapping


def _index(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {str(row[key]): row for row in rows}


def project_evaluation_packet(packet: Mapping[str, Any]) -> dict[str, Any]:
    """Project accepted captured decisions into a stable normalized shape."""

    observations = _index(list(packet.get("observations") or []), "observation_id")
    sources = _index(list(packet.get("sources") or []), "source_id")
    records: list[dict[str, Any]] = []

    for decision in list(packet.get("decisions") or []):
        if decision.get("status") != "accepted":
            continue
        # Historical packets can legitimately lack a target relationship.  Keep
        # that absence for semantic inspection instead of inventing a target or
        # projecting it into deterministic output.
        if not decision.get("target_id"):
            continue
        observation = observations.get(str(decision.get("observation_id") or ""))
        if observation is None:
            continue
        source = sources.get(str(observation.get("source_id") or ""))
        if source is None:
            continue

        relation = decision.get("price_basis_relation") or "same_basis"
        transformation = decision.get("transformation") or None
        if transformation is not None:
            comparable_unit = transformation.get("target_unit")
            comparable_value = transformation.get("result")
        else:
            comparable_unit = observation.get("unit")
            comparable_value = observation.get("unit_price")

        records.append(
            {
                "observation_id": observation["observation_id"],
                "decision_id": decision["decision_id"],
                "source_id": observation["source_id"],
                "target_id": decision["target_id"],
                "source_identity": source.get("identity"),
                "original": {
                    "unit": observation.get("unit"),
                    "quantity": observation.get("quantity"),
                    "unit_price": observation.get("unit_price"),
                    "total_price": observation.get("total_price"),
                    "price_basis": observation.get("price_basis"),
                },
                "comparable": {
                    "unit": comparable_unit,
                    "value": comparable_value,
                    "price_basis_relation": relation,
                },
                "evidence_ids": list(observation.get("evidence_ids") or []),
            }
        )

    records.sort(
        key=lambda row: (
            str(row.get("target_id") or ""),
            str(row.get("source_identity") or ""),
            str(row.get("observation_id") or ""),
        )
    )
    return {"records": records}
