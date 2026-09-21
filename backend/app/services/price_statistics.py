"""Deterministic statistics for explicitly typed price populations.

This module owns arithmetic only. Comparability, evidence admission, and report
visibility remain Price Research decisions. Callers must provide one explicitly
typed target-basis unit-price population; a mixed/global population is a caller
error, never something the engine repairs by filtering rows.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence


STATISTICS_METHOD = "deterministic_unit_price_population"
STATISTICS_METHOD_VERSION = "2.0"
STJ_SANITATION_METHOD = "stj_manual_4ed_example"
STJ_SANITATION_VERSION = "1.0"


@dataclass(frozen=True)
class PricePopulationEntry:
    """One candidate value for a named statistical population."""

    observation_id: str
    value: Optional[float]
    measure: str = "unit"
    relation: Optional[str] = None
    transformation_id: Optional[str] = None
    eligible: bool = True
    exclusion_reason: Optional[str] = None
    source_identity: Optional[str] = None



def _metric_name(metric: Optional[str]) -> str:
    value = (metric or "median").strip().lower()
    aliases = {
        "media": "mean",
        "média": "mean",
        "average": "mean",
        "mean": "mean",
        "mediana": "median",
        "median": "median",
        "p25": "p25",
        "percentil_25": "p25",
        "p75": "p75",
        "percentil_75": "p75",
    }
    normalized = aliases.get(value)
    if normalized is None:
        raise ValueError("metric deve ser mean, median, p25 ou p75")
    return normalized


def _quartiles(values: Sequence[float]) -> tuple[float, float]:
    if len(values) >= 4:
        quartiles = statistics.quantiles(values, n=4)
        return quartiles[0], quartiles[2]
    if len(values) == 3:
        return values[0], values[2]
    if len(values) == 2:
        return values[0], values[1]
    if len(values) == 1:
        return values[0], values[0]
    return 0.0, 0.0


def _summary(values: Sequence[float], metric: str) -> dict[str, Any]:
    ordered = sorted(float(value) for value in values)
    normalized_metric = _metric_name(metric)
    if not ordered:
        return {
            "quantidade_amostras": 0,
            "population_size": 0,
            "media": 0.0,
            "mean": 0.0,
            "mediana": 0.0,
            "median": 0.0,
            "p25": 0.0,
            "percentil_25": 0.0,
            "p75": 0.0,
            "percentil_75": 0.0,
            "desvio_padrao": 0.0,
            "standard_deviation": 0.0,
            "coeficiente_variacao": 0.0,
            "coefficient_of_variation": 0.0,
            "minimo": 0.0,
            "maximo": 0.0,
            "referencia_recomendada": 0.0,
            "metrica_referencia": {
                "mean": "media",
                "median": "mediana",
            }.get(normalized_metric, normalized_metric),
        }

    mean = statistics.mean(ordered)
    median = statistics.median(ordered)
    p25, p75 = _quartiles(ordered)
    stdev = statistics.stdev(ordered) if len(ordered) > 1 else 0.0
    cv = (stdev / mean * 100.0) if mean else 0.0
    reference = {
        "mean": mean,
        "median": median,
        "p25": p25,
        "p75": p75,
    }[normalized_metric]
    display_metric = {
        "mean": "media",
        "median": "mediana",
    }.get(normalized_metric, normalized_metric)
    return {
        "quantidade_amostras": len(ordered),
        "population_size": len(ordered),
        "media": round(mean, 2),
        "mean": round(mean, 2),
        "mediana": round(median, 2),
        "median": round(median, 2),
        "p25": round(p25, 2),
        "percentil_25": round(p25, 2),
        "p75": round(p75, 2),
        "percentil_75": round(p75, 2),
        "desvio_padrao": round(stdev, 2),
        "standard_deviation": round(stdev, 2),
        "coeficiente_variacao": round(cv, 2),
        "coefficient_of_variation": round(cv, 2),
        "minimo": round(ordered[0], 2),
        "maximo": round(ordered[-1], 2),
        "referencia_recomendada": round(reference, 2),
        "metrica_referencia": display_metric,
    }


def _stj_sanitation(
    entries: Sequence[tuple[PricePopulationEntry, float]],
    metric: str,
) -> dict[str, Any]:
    high_ids: list[str] = []
    high_comparisons: list[dict[str, Any]] = []
    if len(entries) > 1:
        for index, (entry, value) in enumerate(entries):
            others = [
                other_value
                for other_index, (_other_entry, other_value) in enumerate(entries)
                if other_index != index
            ]
            others_mean = statistics.mean(others)
            percentage = value / others_mean * 100.0
            marked = value > 1.25 * others_mean
            high_comparisons.append(
                {
                    "observation_id": entry.observation_id,
                    "value": round(value, 2),
                    "others_mean": round(others_mean, 2),
                    "percentage_of_others_mean": round(percentage, 2),
                    "threshold_percentage": 125.0,
                    "marked": marked,
                }
            )
            if marked:
                high_ids.append(entry.observation_id)

    high_set = set(high_ids)
    after_high = [
        pair for pair in entries if pair[0].observation_id not in high_set
    ]
    low_ids: list[str] = []
    low_comparisons: list[dict[str, Any]] = []
    if len(after_high) > 1:
        for index, (entry, value) in enumerate(after_high):
            others = [
                other_value
                for other_index, (_other_entry, other_value) in enumerate(after_high)
                if other_index != index
            ]
            others_mean = statistics.mean(others)
            percentage = value / others_mean * 100.0
            marked = value < 0.75 * others_mean
            low_comparisons.append(
                {
                    "observation_id": entry.observation_id,
                    "value": round(value, 2),
                    "others_mean": round(others_mean, 2),
                    "percentage_of_others_mean": round(percentage, 2),
                    "threshold_percentage": 75.0,
                    "marked": marked,
                }
            )
            if marked:
                low_ids.append(entry.observation_id)

    low_set = set(low_ids)
    retained = [
        pair
        for pair in after_high
        if pair[0].observation_id not in low_set
    ]
    return {
        "method": STJ_SANITATION_METHOD,
        "method_version": STJ_SANITATION_VERSION,
        "description": (
            "Método exemplificativo: alto > 125% da média dos demais; "
            "após retirar os altos, baixo < 75% da média dos demais."
        ),
        "high_outlier_ids": high_ids,
        "low_outlier_ids": low_ids,
        "retained_ids": [entry.observation_id for entry, _value in retained],
        "sanitation_order": ["high", "low"],
        "comparison_steps": [
            {
                "order": 1,
                "phase": "high",
                "comparisons": high_comparisons,
                "removed_ids": high_ids,
            },
            {
                "order": 2,
                "phase": "low",
                "comparisons": low_comparisons,
                "removed_ids": low_ids,
            },
        ],
        "statistics": _summary([value for _entry, value in retained], metric),
    }


def _append_diagnostic(
    diagnostics: list[dict[str, Any]],
    code: str,
    message: str,
    observation_id: Optional[str] = None,
) -> None:
    for diagnostic in diagnostics:
        if diagnostic["code"] == code:
            if observation_id and observation_id not in diagnostic["observation_ids"]:
                diagnostic["observation_ids"].append(observation_id)
            return
    diagnostics.append(
        {
            "code": code,
            "message": message,
            "observation_ids": [observation_id] if observation_id else [],
        }
    )


def _entry_sort_key(pair: tuple[PricePopulationEntry, float]) -> tuple[str, str]:
    entry = pair[0]
    return (str(entry.source_identity or ""), str(entry.observation_id))


def compute_price_statistics(
    entries: Iterable[PricePopulationEntry],
    *,
    measure: str = "unit",
    metric: str = "median",
) -> dict[str, Any]:
    """Compute one caller-defined target-basis unit-price population."""

    normalized_measure = (measure or "").strip().lower()
    if normalized_measure != "unit":
        raise ValueError("estatísticas de preço aceitam somente a medida unit")

    population = list(entries)
    invalid_measure_ids = [
        entry.observation_id
        for entry in population
        if (entry.measure or "").strip().lower() != "unit"
    ]
    if invalid_measure_ids:
        raise ValueError(
            "população estatística deve conter somente preços unitários; "
            f"medida inválida nas observações: {', '.join(map(str, invalid_measure_ids))}"
        )

    exclusions: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    included: list[tuple[PricePopulationEntry, float]] = []

    for entry in population:
        if not entry.eligible:
            exclusions.append(
                {
                    "observation_id": entry.observation_id,
                    "reason": entry.exclusion_reason or "not_statistically_eligible",
                }
            )
            continue
        try:
            value = float(entry.value) if entry.value is not None else math.nan
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value) or value <= 0:
            exclusions.append(
                {"observation_id": entry.observation_id, "reason": "invalid_value"}
            )
            _append_diagnostic(
                diagnostics,
                "invalid_value",
                "Valor ausente, não finito ou não positivo não integra a população.",
                entry.observation_id,
            )
            continue
        included.append((entry, value))

    included.sort(key=_entry_sort_key)
    exclusions.sort(key=lambda row: (str(row["observation_id"]), row["reason"]))
    values = [value for _entry, value in included]
    summary = _summary(values, metric)
    if len(values) < 3:
        _append_diagnostic(
            diagnostics,
            "small_sample",
            "População estatística com menos de três observações.",
        )
    if not values:
        _append_diagnostic(
            diagnostics,
            "empty_population",
            "Nenhuma observação integra a população estatística.",
        )
    for diagnostic in diagnostics:
        diagnostic["observation_ids"].sort(key=str)
    diagnostics.sort(key=lambda row: row["code"])

    mean = summary["media"]
    stdev = summary["desvio_padrao"]
    return {
        **summary,
        "measure": "unit",
        "included_ids": [entry.observation_id for entry, _value in included],
        "included_values": values,
        "population": [
            {
                "observation_id": entry.observation_id,
                "value": value,
                "measure": "unit",
                "relation": entry.relation,
                "transformation_id": entry.transformation_id,
                "source_identity": entry.source_identity,
            }
            for entry, value in included
        ],
        "exclusions": exclusions,
        "diagnostics": diagnostics,
        "method": STATISTICS_METHOD,
        "method_version": STATISTICS_METHOD_VERSION,
        "methodology": {
            "population_defined_by_caller": True,
            "semantic_equivalence_decided_outside_statistics": True,
            "unit_price_only": True,
            "measure_is_explicit": True,
            "row_fallback_between_unit_and_global": False,
            "standard_deviation": "sample",
        },
        "sanitation_methods": {
            STJ_SANITATION_METHOD: _stj_sanitation(included, metric)
        },
        "descriptive_lenses": {
            "mean_plus_minus_one_standard_deviation": {
                "label": "Média ± 1 desvio-padrão",
                "classification": "descriptive_only",
                "lower": round(mean - stdev, 2) if values else 0.0,
                "upper": round(mean + stdev, 2) if values else 0.0,
            }
        },
        "estimator_diagnostics": {
            "stj_cv_example": {
                "threshold_percent": 25.0,
                "suggested_metric": (
                    "mean" if summary["coeficiente_variacao"] <= 25.0 else "median"
                ),
                "classification": "diagnostic_only",
            }
        },
    }
