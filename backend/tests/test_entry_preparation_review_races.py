"""Deterministic preparation lifecycle regressions at the HTTP/stream seams."""
import asyncio
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from app.api.entry_preparation_endpoints import (
    EntryPreparationTurnRequest,
    get_entry_confirmation_service,
    get_entry_preparation_store,
    get_initial_discovery_waker,
    run_entry_preparation_turn,
)
from app.db.session import get_db
from app.entry_preparation import EntryPreparationStore
from main import app
from tests.test_entry_preparations_174 import _price_proposal, _PublishingAgent


@pytest.mark.asyncio
async def test_closing_stream_after_first_status_releases_turn_claim(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    try:
        response = await run_entry_preparation_turn(
            preparation.preparation_id, EntryPreparationTurnRequest(expected_version=1),
            preparation_token=token, store=store, agent=_PublishingAgent(_price_proposal()))
        stream = response.body_iterator
        assert "event: status" in await anext(stream)
        await stream.aclose()
        assert preparation.state == "ready"
        assert preparation.active_task is None
        retry = await run_entry_preparation_turn(
            preparation.preparation_id, EntryPreparationTurnRequest(expected_version=1),
            preparation_token=token, store=store, agent=_PublishingAgent(_price_proposal()))
        events = [event async for event in retry.body_iterator]
        assert "event: terminal" in events[-1]
        assert preparation.active_task is None
    finally:
        store.close()


@pytest.mark.parametrize("winner", ["confirmation", "delete"])
def test_abandon_and_confirmation_have_one_winner(tmp_path, winner):
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    preparation.proposal = _price_proposal()
    arrived, release = Event(), Event()
    calls = []

    class Confirmation:
        def replay(self, *args, **kwargs):
            if winner == "delete":
                arrived.set()
                assert release.wait(5)

        def confirm(self, *args, **kwargs):
            calls.append("confirm")
            arrived.set()
            assert release.wait(5)
            return SimpleNamespace(workspace_id="confirmed", referential_revision="rev-1",
                                   modo_operacao="pesquisa_precos", discovery_status="pending")

    def database():
        yield object()

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_confirmation_service] = Confirmation
    app.dependency_overrides[get_initial_discovery_waker] = lambda: SimpleNamespace(wake=lambda _: None)
    client = TestClient(app)
    responses = []
    path = f"/api/entry-preparations/{preparation.preparation_id}"
    headers = {"X-Preparation-Token": token}

    def confirm():
        responses.append(client.post(path + "/confirm",
            headers={**headers, "Idempotency-Key": "delete-confirm-race-0001"},
            json={"expected_version": preparation.version, "escopo_pesquisa": "ampla"}))

    worker = Thread(target=confirm)
    try:
        worker.start()
        assert arrived.wait(5)
        deleted = client.delete(path, headers=headers)
        if winner == "confirmation":
            assert deleted.status_code == 409
            assert deleted.json()["detail"]["code"] == "preparation_busy"
            assert preparation.root_dir.exists()
        else:
            assert deleted.status_code == 204
    finally:
        release.set()
        worker.join(5)
        for dependency in (get_db, get_entry_preparation_store, get_entry_confirmation_service,
                           get_initial_discovery_waker):
            app.dependency_overrides.pop(dependency, None)
        store.close()


    assert not worker.is_alive()
    assert responses[0].status_code == (201 if winner == "confirmation" else 410)
    assert calls == (["confirm"] if winner == "confirmation" else [])


@pytest.mark.asyncio
async def test_turn_lock_contention_returns_busy_without_blocking_event_loop(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    held, release, heartbeat = Event(), Event(), Event()

    def extracting_upload():
        with preparation.mutation_lock:
            held.set()
            # Release even on the broken implementation so the test cannot hang.
            heartbeat.wait(2)
            release.wait(2)

    worker = Thread(target=extracting_upload)
    worker.start()
    assert held.wait(5)
    asyncio.get_running_loop().call_soon(heartbeat.set)
    try:
        with pytest.raises(HTTPException) as conflict:
            await run_entry_preparation_turn(
                preparation.preparation_id, EntryPreparationTurnRequest(expected_version=1),
                preparation_token=token, store=store, agent=_PublishingAgent(_price_proposal()))
        assert conflict.value.status_code == 409
        assert conflict.value.detail["code"] == "preparation_busy"
        await asyncio.sleep(0)
        assert heartbeat.is_set()
        assert not release.is_set()
        assert preparation.state == "ready"
    finally:
        release.set()
        worker.join(5)
        store.close()
