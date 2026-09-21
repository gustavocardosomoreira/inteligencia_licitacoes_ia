import pytest

from app.services.price_statistics import (
    PricePopulationEntry,
    compute_price_statistics,
)


def entry(
    observation_id: str,
    value: float | None,
    *,
    measure: str = "unit",
    relation: str = "same_basis",
    transformation_id: str | None = None,
    eligible: bool = True,
    exclusion_reason: str | None = None,
    source_identity: str | None = None,
) -> PricePopulationEntry:
    return PricePopulationEntry(
        observation_id=observation_id,
        value=value,
        measure=measure,
        relation=relation,
        transformation_id=transformation_id,
        eligible=eligible,
        exclusion_reason=exclusion_reason,
        source_identity=source_identity or observation_id,
    )


def diagnostic_codes(result: dict) -> set[str]:
    return {row["code"] for row in result["diagnostics"]}


def test_unit_population_preserves_relation_and_transformation_provenance():
    result = compute_price_statistics(
        [
            entry("same", 100, relation="same_basis"),
            entry(
                "global",
                120,
                relation="derived_from_global",
                transformation_id="tx-global",
            ),
            entry(
                "converted",
                140,
                relation="converted_basis",
                transformation_id="tx-converted",
            ),
        ],
        metric="median",
    )

    assert result["measure"] == "unit"
    assert result["included_values"] == [140.0, 120.0, 100.0]
    assert result["mediana"] == 120.0
    assert result["method"] == "deterministic_unit_price_population"
    assert result["method_version"] == "2.0"
    assert {row["relation"] for row in result["population"]} == {
        "same_basis",
        "derived_from_global",
        "converted_basis",
    }
    assert {
        row["transformation_id"]
        for row in result["population"]
        if row["transformation_id"]
    } == {"tx-global", "tx-converted"}


def test_statistics_never_accept_global_measure_or_row_level_fallback():
    with pytest.raises(ValueError, match="somente preços unitários"):
        compute_price_statistics(
            [
                entry("unit", 100),
                entry("global", 1000, measure="global"),
            ]
        )

    with pytest.raises(ValueError, match="somente a medida unit"):
        compute_price_statistics([entry("global", 1000, measure="global")], measure="global")


def test_population_is_defined_by_caller_and_exclusions_remain_auditable():
    result = compute_price_statistics(
        [
            entry("included", 100),
            entry(
                "outside",
                110,
                eligible=False,
                exclusion_reason="outside_primary_sample",
            ),
            entry("invalid", None),
        ]
    )

    assert result["included_ids"] == ["included"]
    assert result["methodology"]["population_defined_by_caller"] is True
    assert result["methodology"]["semantic_equivalence_decided_outside_statistics"] is True
    assert {row["observation_id"]: row["reason"] for row in result["exclusions"]} == {
        "invalid": "invalid_value",
        "outside": "outside_primary_sample",
    }


def test_small_sample_and_dispersion_are_explicit():
    result = compute_price_statistics(
        [entry("a", 100), entry("b", 200)],
        metric="mean",
    )

    assert result["quantidade_amostras"] == 2
    assert result["media"] == 150.0
    assert result["desvio_padrao"] == pytest.approx(70.71, abs=0.01)
    assert result["referencia_recomendada"] == 150.0
    assert "small_sample" in diagnostic_codes(result)


def test_stj_sanitation_marks_outliers_without_mutating_raw_population():
    result = compute_price_statistics(
        [
            entry("a", 100),
            entry("b", 100),
            entry("c", 100),
            entry("high", 200),
            entry("low", 10),
        ]
    )

    stj = result["sanitation_methods"]["stj_manual_4ed_example"]
    assert set(result["included_ids"]) == {"a", "b", "c", "high", "low"}
    assert stj["high_outlier_ids"] == ["high"]
    assert stj["low_outlier_ids"] == ["low"]
    assert set(stj["retained_ids"]) == {"a", "b", "c"}
    assert stj["statistics"]["media"] == 100.0
    assert result["descriptive_lenses"]["mean_plus_minus_one_standard_deviation"][
        "classification"
    ] == "descriptive_only"


def test_unknown_metric_is_rejected():
    with pytest.raises(ValueError, match="metric deve ser"):
        compute_price_statistics([entry("a", 100)], metric="mode")
