"""Scoped Price Research application cases."""

from typing import TYPE_CHECKING

from .cases import PriceResearchCases

if TYPE_CHECKING:
    from .retention import PriceResearchAdmittedStateAdapter

__all__ = ["PriceResearchAdmittedStateAdapter", "PriceResearchCases"]


def __getattr__(name: str) -> object:
    if name == "PriceResearchAdmittedStateAdapter":
        from .retention import PriceResearchAdmittedStateAdapter

        return PriceResearchAdmittedStateAdapter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
