"""Terms-only publication preserves the human-reviewed preparation."""
from copy import deepcopy
import json

import pytest
from fastapi import HTTPException

from app.api.entry_preparation_endpoints import EntryPreparationTurnRequest, run_entry_preparation_turn
from app.entry_preparation import EntryPreparationStore
from tests.test_entry_preparations_174 import _PublishingAgent, _price_proposal, _benchmark_proposal


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["pesquisa_precos", "benchmarking"])
async def test_terms_only_ignores_other_model_changes_and_keeps_human_edits(tmp_path, mode):
    store = EntryPreparationStore(root_dir=tmp_path / "terms")
    preparation, token = store.create(mode=mode, text="Texto original completo")
    original = _price_proposal() if mode == "pesquisa_precos" else _benchmark_proposal()
    preparation.proposal = deepcopy(original)
    reviewed = deepcopy(original)
    reviewed["objeto"] = "Objeto corrigido pelo usuário"
    if mode == "pesquisa_precos":
        reviewed["itens"][0]["descricao"] = "Descrição completa revisada, sem cortes"
        reviewed["itens"][0]["quantidade"] = 7
    generated = {"termos_busca": ["termo atualizado"], "objeto": "REESCRITA INDEVIDA",
                 "itens": [], "fontes": ["fonte-inexistente"], "lacunas": ["dúvida inventada"]}
    try:
        response = await run_entry_preparation_turn(
            preparation.preparation_id,
            EntryPreparationTurnRequest(expected_version=1, proposal=reviewed, search_terms_only=True,
                                        mensagem="Atualize somente os termos"),
            preparation_token=token, store=store, agent=_PublishingAgent(generated),
        )
        events = "".join([event async for event in response.body_iterator])
        assert json.loads(events.rsplit("data: ", 1)[1])["status"] == "completed"
        assert preparation.proposal == {**reviewed, "termos_busca": ["termo atualizado"]}
        assert preparation.text == "Texto original completo"
        assert preparation.proposal_confirmable
    finally:
        store.close()


@pytest.mark.asyncio
async def test_terms_only_failure_keeps_previous_proposal_and_releases_claim(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "terms")
    preparation, token = store.create(mode="pesquisa_precos", text="Água")
    original = _price_proposal()
    preparation.proposal = deepcopy(original)
    try:
        response = await run_entry_preparation_turn(
            preparation.preparation_id, EntryPreparationTurnRequest(expected_version=1, search_terms_only=True),
            preparation_token=token, store=store, agent=_PublishingAgent({"termos_busca": []}),
        )
        events = "".join([event async for event in response.body_iterator])
        assert json.loads(events.rsplit("data: ", 1)[1])["status"] == "failed"
        assert preparation.proposal == original
        assert preparation.state == "ready"
        assert preparation.active_task is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_terms_only_requires_an_existing_proposal(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "terms")
    preparation, token = store.create(mode="pesquisa_precos", text="Água")
    try:
        with pytest.raises(HTTPException) as error:
            await run_entry_preparation_turn(
                preparation.preparation_id, EntryPreparationTurnRequest(expected_version=1, search_terms_only=True),
                preparation_token=token, store=store, agent=_PublishingAgent(_price_proposal()),
            )
        assert error.value.status_code == 422
        assert preparation.state == "ready"
    finally:
        store.close()
