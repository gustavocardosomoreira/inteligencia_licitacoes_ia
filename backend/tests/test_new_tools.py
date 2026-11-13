"""Admission proposals carry facts, never server authority or default units."""

import pytest
from pydantic import ValidationError

from app.price_research.source_observations import PriceObservationProposal


def proposal(**changes):
    return {"item_key": "1", "observation_level": "item", "description": "Papel A4",
            "price_basis": "homologated", "passage_ids": ["source:passage"], **changes}


def test_missing_numbers_and_unit_remain_unknown():
    parsed = PriceObservationProposal.model_validate(proposal())
    assert parsed.quantity is None
    assert parsed.unit is None
    assert parsed.unit_price is None
    assert parsed.total_price is None


@pytest.mark.parametrize("field", ["verified", "pdf_path", "candidate_id", "source_hash", "workspace_id"])
def test_proposal_cannot_supply_server_authority(field):
    with pytest.raises(ValidationError):
        PriceObservationProposal.model_validate(proposal(**{field: "invented"}))


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), -1, 0])
def test_non_prices_are_rejected(value):
    with pytest.raises(ValidationError):
        PriceObservationProposal.model_validate(proposal(unit_price=value))
