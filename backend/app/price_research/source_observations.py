"""Typed proposals at the source-grounded Price Research admission interface."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PriceObservationProposal(BaseModel):
    """An interpretation of explicit source facts, never a verification decision."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    item_key: str = Field(min_length=1, max_length=200)
    observation_level: Literal["item", "lot"]
    description: str = Field(min_length=1)
    price_basis: Literal["homologated", "estimated"]
    passage_ids: list[str] = Field(min_length=1)
    unit: str | None = None
    quantity: float | None = Field(default=None, gt=0)
    unit_price: float | None = Field(default=None, gt=0)
    total_price: float | None = Field(default=None, gt=0)

    @field_validator("item_key", "description", "unit", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("quantity", "unit_price", "total_price", mode="before")
    @classmethod
    def require_number(cls, value):
        if isinstance(value, bool):
            raise ValueError("Informe um número explícito da fonte, não um booleano")
        return value
