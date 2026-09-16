"""Stable domain vocabulary for research-capability selectors.

The persisted/public contract remains a string (``pesquisa_precos``,
``benchmarking``, or a future capability value).  This module centralizes
normalization and the semantics of the capabilities that exist today without
turning unknown future values into migration-breaking enum failures.
"""

from __future__ import annotations

from enum import Enum
import re
import unicodedata
from typing import Optional


class ResearchCapability(str, Enum):
    PRICE_RESEARCH = "pesquisa_precos"
    BENCHMARKING = "benchmarking"

    @classmethod
    def parse(cls, value: object) -> Optional["ResearchCapability"]:
        normalized = normalize_research_capability(value)
        try:
            return cls(normalized)
        except ValueError:
            return None


class PriceResearchFindingCategory(str, Enum):
    """Capability-owned category that controls comparability admission."""

    NEUTRAL_FACT = "neutral_fact"
    COMPARABILITY_CONCLUSION = "comparability_conclusion"
    STATISTICAL_CONCLUSION = "statistical_conclusion"

    @classmethod
    def parse(cls, value: object) -> Optional["PriceResearchFindingCategory"]:
        if isinstance(value, cls):
            return value
        normalized = "_".join(str(value or "").strip().lower().split())
        aliases = {
            "neutral": cls.NEUTRAL_FACT,
            "fact": cls.NEUTRAL_FACT,
            "comparability": cls.COMPARABILITY_CONCLUSION,
            "statistical": cls.STATISTICAL_CONCLUSION,
        }
        return aliases.get(normalized) or next(
            (item for item in cls if item.value == normalized), None
        )


_COMPARABILITY_TERMS = frozenset(
    {
        "comparabilidade",
        "comparavel",
        "comparado",
        "comparada",
        "comparar",
        "comparacao",
        "equivalente",
        "equivalencia",
        "compativel",
        "compatibilidade",
        "maior",
        "menor",
        "superior",
        "inferior",
        "melhor",
        "pior",
        "mediana",
        "media",
        "percentil",
        "amostra",
        "estatistica",
        "estatistico",
        "faixa",
        "outlier",
        "desvio",
        "aderente",
        "aderencia",
        "atende",
        "atendimento",
        "alinhado",
        "alinhada",
        "conforme",
        "conformidade",
    }
)
_CLAIM_WORD_RE = re.compile(r"p(?:25|75)|[^\W\d_]+", re.UNICODE)


def _normalize_claim_text(value: object) -> str:
    raw = unicodedata.normalize("NFKD", str(value or "").lower())
    return "".join(character for character in raw if not unicodedata.combining(character))


def _claim_requires_comparability(value: object) -> bool:
    """Detect a downgrade attempt, not the source of category semantics.

    Category is structural and capability-owned.  This narrow semantic guard
    only prevents an explicitly neutral caller value from hiding a claim that
    declares a comparison/compatibility relation in its own text.  It is not
    used to promote otherwise neutral facts and cannot waive the assessment
    gate for a structural category.
    """

    words = set(_CLAIM_WORD_RE.findall(_normalize_claim_text(value)))
    return bool(words & _COMPARABILITY_TERMS)


def normalize_price_research_finding_category(
    value: object,
    *,
    evidence_count: int,
    assessment_count: int,
    claim_text: object = None,
    requires_comparability: bool = False,
) -> PriceResearchFindingCategory:
    """Resolve a capability category and prevent caller downgrades.

    Cardinality and assessment references are structural inputs.  A caller may
    explicitly identify a conclusion kind, but can never force a neutral
    category over a multi-observation, assessed, comparison-marked or legacy
    comparability-requested Finding.
    """

    category = (
        PriceResearchFindingCategory.parse(value)
        if value is not None and str(value).strip()
        else None
    )
    if value is not None and str(value).strip() and category is None:
        raise ValueError("Categoria de Finding de Pesquisa de Preços inválida")
    structural_category = (
        PriceResearchFindingCategory.STATISTICAL_CONCLUSION
        if evidence_count > 1
        else PriceResearchFindingCategory.COMPARABILITY_CONCLUSION
        if assessment_count or requires_comparability
        else None
    )
    if structural_category is not None:
        category = structural_category
    elif category is None:
        category = (
            PriceResearchFindingCategory.COMPARABILITY_CONCLUSION
            if _claim_requires_comparability(claim_text)
            else PriceResearchFindingCategory.NEUTRAL_FACT
        )
    elif category is PriceResearchFindingCategory.NEUTRAL_FACT and _claim_requires_comparability(
        claim_text
    ):
        category = PriceResearchFindingCategory.COMPARABILITY_CONCLUSION
    return category


def category_requires_price_assessment(
    category: PriceResearchFindingCategory,
    *,
    evidence_count: int,
) -> bool:
    return category is not PriceResearchFindingCategory.NEUTRAL_FACT or evidence_count > 1


def normalize_research_capability(value: object) -> str:
    """Normalize the string boundary while preserving unknown capability values."""

    if isinstance(value, ResearchCapability):
        return value.value
    return " ".join(str(value or "").split()).lower()


def is_price_research(value: object) -> bool:
    return ResearchCapability.parse(value) is ResearchCapability.PRICE_RESEARCH


def is_benchmarking(value: object) -> bool:
    return ResearchCapability.parse(value) is ResearchCapability.BENCHMARKING


__all__ = [
    "PriceResearchFindingCategory",
    "category_requires_price_assessment",
    "ResearchCapability",
    "is_benchmarking",
    "is_price_research",
    "normalize_research_capability",
    "normalize_price_research_finding_category",
]
