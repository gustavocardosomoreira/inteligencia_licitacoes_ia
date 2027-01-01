import asyncio
from io import BytesIO
from hashlib import sha256
import json
from threading import Barrier, Event, Lock, RLock, Thread
from types import SimpleNamespace
import zipfile

import pytest
from fastapi.testclient import TestClient
from google.antigravity import types as agy_types
from httpx import ASGITransport, AsyncClient
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.entry_preparation_endpoints import (
    EntryPreparationTurnRequest,
    delete_entry_preparation,
    get_entry_confirmation_service,
    get_entry_preparation_agent,
    get_entry_preparation_store,
    get_initial_discovery_waker,
    run_entry_preparation_turn,
)
from app.entry_preparation import EntryPreparationStore, PreparationSource
from app.entry_preparation.confirmation import (
    EntryConfirmationError,
    EntryConfirmationService,
    EntryReferenceService,
)
from app.entry_preparation.agent import AgyEntryPreparationAgent
from app.entry_preparation.proposal import (
    EntryProposalValidationError,
    validate_entry_proposal,
)
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    Workspace,
)
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService
from main import app


@pytest.fixture
def client(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)


def _create(client, mode="pesquisa_precos", text="Aquisição de água mineral."):
    response = client.post(
        "/api/entry-preparations",
        json={"modo_operacao": mode, "texto": text},
    )
    assert response.status_code == 201
    return response.json()


class _ContendedMutationLock:
    """Make competing request arrival observable without sleeps."""

    def __init__(self, contenders):
        self.lock = RLock()
        self._counter_lock = Lock()
        self._remaining = contenders
        self.contenders = Event()

    def __enter__(self):
        with self._counter_lock:
            self._remaining -= 1
            if self._remaining == 0:
                self.contenders.set()
        return self.lock.__enter__()

    def __exit__(self, *args):
        return self.lock.__exit__(*args)


def test_concurrent_patches_with_same_version_have_one_stale_conflict(client):
    created = _create(client)
    store = app.dependency_overrides[get_entry_preparation_store]()
    preparation = store.get(created["preparation_id"], created["token"])
    observed = _ContendedMutationLock(2)
    preparation.mutation_lock = observed
    responses = []

    def patch(text):
        responses.append(client.patch(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"], "texto": text},
        ))

    threads = [Thread(target=patch, args=(text,)) for text in ("Água revisada A", "Água revisada B")]
    try:
        with observed.lock:
            for thread in threads:
                thread.start()
            assert observed.contenders.wait(5), "PATCH bypassed preparation serialization"
            assert responses == []
    finally:
        for thread in threads:
            thread.join(5)
    assert all(not thread.is_alive() for thread in threads)
    assert sorted(response.status_code for response in responses) == [200, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["detail"]["code"] == "stale_version"
    snapshot = client.get(f"/api/entry-preparations/{created['preparation_id']}",
                          headers={"X-Preparation-Token": created["token"]}).json()
    assert snapshot["version"] == created["version"] + 1
    assert snapshot["texto"] in ("Água revisada A", "Água revisada B")


@pytest.mark.parametrize("limit, error_code", [("files", "too_many_files"), ("bytes", "session_too_large")])
def test_concurrent_uploads_at_remaining_capacity_are_serialized(tmp_path, limit, error_code):
    pdf = _pdf_bytes("Fonte de água mineral para a pesquisa de preços. " * 6)
    store = EntryPreparationStore(
        root_dir=tmp_path / "uploads",
        max_session_files=2 if limit == "files" else 20,
        max_session_bytes=2 * len(pdf) if limit == "bytes" else 100 * 1024 * 1024,
    )
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    local_client = TestClient(app)
    threads = []
    try:
        created = _create(local_client)
        url = f"/api/entry-preparations/{created['preparation_id']}"
        headers = {"X-Preparation-Token": created["token"]}
        first = local_client.post(url + "/files", headers=headers,
                                  files={"files": ("first.pdf", pdf, "application/pdf")})
        assert first.status_code == 201
        preparation = store.get(created["preparation_id"], created["token"])
        observed = _ContendedMutationLock(2)
        preparation.mutation_lock = observed
        responses = []

        def upload():
            responses.append(local_client.post(url + "/files", headers=headers,
                files={"files": ("next.pdf", pdf, "application/pdf")}))

        threads = [Thread(target=upload), Thread(target=upload)]
        try:
            with observed.lock:
                for thread in threads:
                    thread.start()
                assert observed.contenders.wait(5), "upload bypassed preparation serialization"
                assert responses == []
        finally:
            for thread in threads:
                thread.join(5)
        assert all(not thread.is_alive() for thread in threads)
        assert sorted(response.status_code for response in responses) == [201, 413]
        rejected = next(response for response in responses if response.status_code == 413)
        assert rejected.json()["detail"]["code"] == error_code
        snapshot = local_client.get(url, headers=headers).json()
        assert len(snapshot["sources"]) == 2
        assert sum(source["size_bytes"] for source in snapshot["sources"]) == 2 * len(pdf)
        assert snapshot["version"] == first.json()["version"] + 1
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        local_client.close()
        store.close()


@pytest.mark.parametrize("claimed_state", ["running", "confirming"])
@pytest.mark.parametrize("operation", ["patch", "upload", "delete", "retry"])
def test_claimed_preparation_rejects_waiting_mutations(client, monkeypatch, claimed_state, operation):
    # A deterministic document adapter supplies a failed source eligible for retry.
    monkeypatch.setattr("app.entry_preparation.extrair_de_arquivo", lambda path: {"texto": ""})
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    pdf = _pdf_bytes("Fonte")
    uploaded = client.post(url + "/files", headers=headers,
                           files={"files": ("source.pdf", pdf, "application/pdf")})
    assert uploaded.status_code == 201
    source = uploaded.json()["sources"][0]
    assert source["state"] == "failed"
    before = client.get(url, headers=headers).json()
    store = app.dependency_overrides[get_entry_preparation_store]()
    preparation = store.get(created["preparation_id"], created["token"])
    observed = _ContendedMutationLock(1)
    preparation.mutation_lock = observed
    responses = []

    def mutate():
        if operation == "patch":
            response = client.patch(url, headers=headers, json={
                "expected_version": before["version"], "texto": "Alterado",
                "modo_operacao": "benchmarking"})
        elif operation == "upload":
            response = client.post(url + "/files", headers=headers,
                                   files={"files": ("new.pdf", pdf, "application/pdf")})
        elif operation == "delete":
            response = client.delete(url + f"/files/{source['source_id']}", headers=headers)
        else:
            response = client.post(url + f"/files/{source['source_id']}/retry", headers=headers)
        responses.append(response)

    thread = Thread(target=mutate)
    try:
        with observed.lock:
            thread.start()
            assert observed.contenders.wait(5), f"{operation} bypassed preparation serialization"
            # The same lock is held when the turn/confirm endpoint claims this state.
            preparation.state = claimed_state
            assert responses == []
    finally:
        thread.join(5)
    assert not thread.is_alive()
    assert len(responses) == 1 and responses[0].status_code == 409
    assert responses[0].json()["detail"]["code"] == "preparation_busy"
    after = client.get(url, headers=headers).json()
    assert after == {**before, "state": claimed_state}


def _pdf_bytes(*lines):
    output = BytesIO()
    pdf = canvas.Canvas(output)
    for line in lines:
        pdf.drawString(72, 760, line)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def _sse_events(response):
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    event_name = None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            event_name = line.removeprefix("event: ")
        elif line.startswith("data: "):
            events.append((event_name, json.loads(line.removeprefix("data: "))))
    return events


class _PublishingAgent:
    def __init__(self, proposal):
        self.proposal = proposal
        self.calls = []

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        self.calls.append(
            {
                "preparation_id": preparation.preparation_id,
                "mode": preparation.mode,
                "message": message,
            }
        )
        publication = publish_proposal(self.proposal)
        assert publication["status"] == "ok"
        return "a" * 32


class _SequencedPublishingAgent:
    def __init__(self, initial_proposal, resumed_proposal):
        self.initial_proposal = initial_proposal
        self.resumed_proposal = resumed_proposal
        self.resume_publication = None

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        assert publish_proposal(self.initial_proposal)["status"] == "ok"
        return "s" * 32

    async def run_resume(self, preparation, publish_proposal, *, message=""):
        self.resume_publication = publish_proposal(self.resumed_proposal)
        return "s" * 32


class _RepairingAgent:
    def __init__(self, valid_proposal):
        self.valid_proposal = valid_proposal
        self.errors = []

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        duplicate_item = _price_proposal()
        duplicate = json.loads(json.dumps(duplicate_item["itens"][0]))
        duplicate["numero"] = 2
        duplicate_item["itens"].append(duplicate)
        self.errors.append(publish_proposal(duplicate_item))

        foreign_source = _price_proposal(source_ids=("foreign-source",))
        self.errors.append(publish_proposal(foreign_source))

        assert publish_proposal(self.valid_proposal)["status"] == "ok"
        return "r" * 32


class _NoPublicationAgent:
    async def run_initial(self, preparation, publish_proposal, *, message=""):
        return "n" * 32


class _NoResumePublicationAgent:
    async def run_resume(self, preparation, publish_proposal, *, message=""):
        return preparation.sdk_conversation_id


class _ResumePublishingAgent:
    def __init__(self, proposal):
        self.proposal = proposal

    async def run_resume(self, preparation, publish_proposal, *, message=""):
        assert publish_proposal(self.proposal)["status"] == "ok"
        return preparation.sdk_conversation_id


class _MissingPublicationThenResumeAgent:
    def __init__(self, resumed_proposal):
        self.resumed_proposal = resumed_proposal
        self.calls = []

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        self.calls.append(("initial", preparation.sdk_conversation_id))
        return "h" * 32

    async def run_resume(self, preparation, publish_proposal, *, message=""):
        self.calls.append(("resume", preparation.sdk_conversation_id))
        assert preparation.sdk_conversation_id == "h" * 32
        assert publish_proposal(self.resumed_proposal)["status"] == "ok"
        return "h" * 32


class _InvalidOnlyAgent:
    def __init__(self, proposal):
        self.proposal = proposal
        self.publication = None

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        self.publication = publish_proposal(self.proposal)
        return "i" * 32


class _ExplodingAgent:
    async def run_initial(self, preparation, publish_proposal, *, message=""):
        raise RuntimeError("provider secret should not leak")


class _BlockingAgent:
    def __init__(self):
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def run_initial(self, preparation, publish_proposal, *, message=""):
        self.started.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise


class _RecordingDiscoveryWaker:
    def __init__(self):
        self.workspace_ids = []

    def wake(self, workspace_id):
        self.workspace_ids.append(workspace_id)
        return True


def _price_proposal(*, source_ids=()):
    return {
        "schema_version": 1,
        "modo_operacao": "pesquisa_precos",
        "titulo_workspace": "Água mineral",
        "objeto": "Aquisição de água mineral em galões de 20 litros.",
        "fontes": list(source_ids),
        "itens": [
            {
                "item_key": "agua-20l",
                "numero": "1",
                "descricao": "Água mineral em galão de 20 litros",
                "unidade": "galão de 20 litros",
                "quantidade": None,
                "source_refs": list(source_ids),
                "base_oficial": None,
                "incluir_na_pesquisa": True,
                "confirmacao_excepcional": False,
            }
        ],
        "intencao_inicial": None,
        "termos_busca": ["água mineral galão 20 litros"],
        "lacunas": ["Quantidade não informada."],
    }


def _benchmark_proposal():
    return {
        "schema_version": 1,
        "modo_operacao": "benchmarking",
        "titulo_workspace": "Gestão de frota",
        "objeto": "Modelos de gestão de frota administrativa.",
        "fontes": [],
        "itens": [],
        "intencao_inicial": None,
        "termos_busca": ["gestão de frota administrativa"],
        "lacunas": [],
    }


def test_price_proposal_requires_at_least_one_item_for_human_review(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "price-item-required")
    preparation, _token = store.create(
        mode="pesquisa_precos",
        text="Notebook",
    )
    proposal = _price_proposal()
    proposal["objeto"] = "Notebook"
    proposal["itens"] = []

    with pytest.raises(EntryProposalValidationError) as exc_info:
        validate_entry_proposal(preparation, proposal)

    assert exc_info.value.field_errors == [
        {
            "field": "itens",
            "message": (
                "extraia ao menos um item real da entrada; se a unidade não "
                "estiver informada, use unidade=null e registre a lacuna"
            ),
        }
    ]


@pytest.mark.parametrize("catalog", ["CATMAT", "CATSER", "CATMAT 04", "catmat"])
def test_catalog_code_is_rejected_as_official_cost_basis(tmp_path, catalog):
    store = EntryPreparationStore(root_dir=tmp_path / "catalog-basis")
    preparation, _token = store.create(mode="pesquisa_precos", text="")
    source = store.add_file(
        preparation,
        filename="banco.pdf",
        fileobj=BytesIO(_pdf_bytes("Banco estofado. CATMAT 616604. Unidade UN. Quantidade 1.")),
    )
    proposal = _price_proposal(source_ids=(source.source_id,))
    item = proposal["itens"][0]
    item.update({
        "descricao": "Banco estofado de 95 cm",
        "unidade": "UN",
        "quantidade": 1,
        "incluir_na_pesquisa": False,
        "base_oficial": {
            "sistema": catalog,
            "codigo": "616604",
            "source_ref": source.source_id,
        },
    })

    with pytest.raises(EntryProposalValidationError) as exc_info:
        validate_entry_proposal(preparation, proposal)

    assert any(
        error["field"] == "itens.0.base_oficial.sistema"
        and "catálogos de classificação" in error["message"]
        for error in exc_info.value.field_errors
    )

    # Classification references are removed from the description, without exclusion.
    item.update({
        "base_oficial": None,
        "descricao": "Banco estofado de 95 cm CATMAT 616604",
        "incluir_na_pesquisa": True,
    })
    result = validate_entry_proposal(preparation, proposal)
    assert result["itens"][0]["base_oficial"] is None
    assert result["itens"][0]["incluir_na_pesquisa"] is True
    assert result["itens"][0]["quantidade"] == 1
    assert result["itens"][0]["descricao"] == "Banco estofado de 95 cm"


def _official_basis_proposal(source_id: str, *, include: bool, confirmed: bool):
    proposal = _price_proposal(source_ids=(source_id,))
    proposal["itens"][0]["base_oficial"] = {
        "sistema": "SINAPI",
        "codigo": "123456",
        "source_ref": source_id,
    }
    proposal["itens"][0]["incluir_na_pesquisa"] = include
    proposal["itens"][0]["confirmacao_excepcional"] = confirmed
    return proposal


def test_create_entry_preparation_exposes_authenticated_transient_snapshot(client):

    created = client.post(
        "/api/entry-preparations",
        json={
            "modo_operacao": "pesquisa_precos",
            "texto": "Aquisição de água mineral para as unidades administrativas.",
        },
    )

    assert created.status_code == 201
    body = created.json()
    assert body["schema_version"] == 1
    assert body["modo_operacao"] == "pesquisa_precos"
    assert body["version"] == 1
    assert body["state"] == "ready"
    assert body["sources"] == []
    assert body["proposal"] is None
    assert body["preparation_id"]
    assert body["token"]
    assert "workspace_id" not in body

    snapshot = client.get(
        f"/api/entry-preparations/{body['preparation_id']}",
        headers={"X-Preparation-Token": body["token"]},
    )
    assert snapshot.status_code == 200
    snapshot_body = snapshot.json()
    assert snapshot_body["preparation_id"] == body["preparation_id"]
    assert snapshot_body["texto"] == (
        "Aquisição de água mineral para as unidades administrativas."
    )
    assert "token" not in snapshot_body
    assert "workspace_id" not in snapshot_body


def test_upload_pdf_uses_existing_extraction_and_exposes_coverage(client):
    created = _create(client)
    pdf = _pdf_bytes(
        "TERMO DE REFERENCIA - agua mineral 20 litros para abastecimento continuo das unidades administrativas",
        "Unidade de fornecimento: galao de 20 litros, conforme especificacoes e requisitos descritos no planejamento",
    )

    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("../termo.pdf", pdf, "application/pdf")},
    )

    assert uploaded.status_code == 201
    source = uploaded.json()["sources"][0]
    assert source["name"] == "termo.pdf"
    assert source["type"] == "pdf"
    assert source["state"] == "ready"
    assert source["size_bytes"] == len(pdf)
    assert len(source["sha256"]) == 64
    assert source["coverage"]["paginas_total"] == 2
    assert source["coverage"]["paginas_processadas"] == 2
    assert source["coverage"]["limite_paginas"] == 100
    assert source["coverage"]["completa"] is True
    assert "path" not in source
    assert "text" not in source

    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == 2
    assert snapshot["sources"][0]["source_id"] == source["source_id"]


def test_token_is_scoped_to_one_preparation(client):
    first = _create(client)
    second = _create(client, text="Outra necessidade.")

    wrong_token = client.get(
        f"/api/entry-preparations/{first['preparation_id']}",
        headers={"X-Preparation-Token": second["token"]},
    )

    assert wrong_token.status_code == 403
    assert wrong_token.json()["detail"]["code"] == "preparation_access_denied"


def test_expired_preparation_returns_410_via_public_api(tmp_path):
    store = EntryPreparationStore(
        root_dir=tmp_path / "expired-preparation",
        idle_ttl_seconds=0,
    )
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    try:
        with TestClient(app) as local_client:
            created = _create(local_client)
            expired = local_client.get(
                f"/api/entry-preparations/{created['preparation_id']}",
                headers={"X-Preparation-Token": created["token"]},
            )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)

    assert expired.status_code == 410
    assert expired.json()["detail"] == {
        "code": "preparation_expired",
        "message": "A preparação expirou; reenvie a entrada para continuar.",
        "retryable": False,
    }


def test_process_loss_returns_410_for_a_well_formed_preparation_id(tmp_path):
    first_store = EntryPreparationStore(root_dir=tmp_path / "before-restart")
    app.dependency_overrides[get_entry_preparation_store] = lambda: first_store
    try:
        with TestClient(app) as local_client:
            created = _create(local_client)

            restarted_store = EntryPreparationStore(root_dir=tmp_path / "after-restart")
            app.dependency_overrides[get_entry_preparation_store] = lambda: restarted_store
            expired = local_client.get(
                f"/api/entry-preparations/{created['preparation_id']}",
                headers={"X-Preparation-Token": created["token"]},
            )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)

    assert expired.status_code == 410
    assert expired.json()["detail"]["code"] == "preparation_expired"


def test_store_close_removes_transient_session_directories(tmp_path):
    root = tmp_path / "store-close"
    store = EntryPreparationStore(root_dir=root)
    preparation, _token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    assert preparation.root_dir.exists()

    store.close()

    assert not preparation.root_dir.exists()
    assert not root.exists()


def test_upload_rejects_unsupported_content_and_sanitizes_traversal_name(client):
    created = _create(client)

    unsupported = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("nota.txt", b"texto simples", "text/plain")},
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["detail"]["code"] == "unsupported_format"

    pdf = _pdf_bytes("conteudo valido")
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("../../fora/termo.pdf", pdf, "application/pdf")},
    )
    assert uploaded.status_code == 201
    assert uploaded.json()["sources"][0]["name"] == "termo.pdf"
    assert "path" not in uploaded.json()["sources"][0]


def test_multipart_upload_rolls_back_prior_files_when_later_file_is_rejected(client):
    created = _create(client)
    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files=[
            ("files", ("valido.pdf", _pdf_bytes("conteudo valido"), "application/pdf")),
            ("files", ("invalido.txt", b"texto simples", "text/plain")),
        ],
    )

    assert response.status_code == 415
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["sources"] == []
    assert snapshot["version"] == created["version"]


def test_upload_rejects_ooxml_zip_instead_of_treating_it_as_document_container(client):
    created = _create(client)
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document>não é PDF</document>")

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={
            "files": (
                "documento.docx",
                payload.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )

    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "unsupported_format"


def test_upload_accepts_zip_container_with_real_pdf(client):
    created = _create(client)
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("pasta/referencia.pdf", _pdf_bytes("conteudo do container"))

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("referencias.zip", payload.getvalue(), "application/zip")},
    )

    assert response.status_code == 201
    source = response.json()["sources"][0]
    assert source["type"] == "zip"
    assert source["state"] == "ready"
    assert source["coverage"]


def test_long_pdf_keeps_current_100_page_limit_and_truthful_partial_warning(client):
    created = _create(client)
    pdf = _pdf_bytes(*(f"pagina {number}" for number in range(1, 102)))

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("longo.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 201
    source = response.json()["sources"][0]
    assert source["state"] == "ready"
    assert source["coverage"]["limite_paginas"] == 100
    assert source["coverage"]["completa"] is False
    assert source["warning"]

    proposal = _price_proposal(source_ids=(source["source_id"],))
    agent = _PublishingAgent(proposal)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": response.json()["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
    published = _sse_events(turn)[1][1]["proposal"]
    assert any("Fonte longo.pdf:" in gap for gap in published["lacunas"])


def test_full_context_keeps_current_100k_character_budget_and_warns(client):
    created = _create(client)
    pdf = _pdf_bytes(*(("x" * 7_000) for _ in range(20)))

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("extenso.pdf", pdf, "application/pdf")},
    )

    assert response.status_code == 201
    source = response.json()["sources"][0]
    coverage = source["coverage"]
    assert source["state"] == "ready"
    assert coverage["limite_caracteres"] == 100_000
    assert coverage["caracteres_contexto"] <= 100_000
    assert coverage["corte_contexto"] is True
    assert coverage["trechos_pendentes"]
    assert coverage["completa"] is False
    assert source["warning"]


def test_blank_pdf_is_failed_not_ready(client):
    created = _create(client)
    blank = _pdf_bytes("")

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("vazio.pdf", blank, "application/pdf")},
    )

    assert response.status_code == 201
    source = response.json()["sources"][0]
    assert source["state"] == "failed"
    assert source["error"]


def test_corrupt_zip_is_failed_not_ready(client):
    created = _create(client)
    corrupt_zip = b"PK\x03\x04this-is-not-a-valid-zip"

    response = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("corrompido.zip", corrupt_zip, "application/zip")},
    )

    assert response.status_code == 201
    source = response.json()["sources"][0]
    assert source["state"] == "failed"
    assert source["error"]


def test_upload_enforces_file_session_and_file_count_limits_via_public_api(tmp_path):
    pdf = _pdf_bytes("limites")

    cases = [
        (
            EntryPreparationStore(
                root_dir=tmp_path / "file-limit",
                max_file_bytes=len(pdf) - 1,
            ),
            "file_too_large",
            1,
        ),
        (
            EntryPreparationStore(
                root_dir=tmp_path / "session-limit",
                max_session_bytes=len(pdf) + 8,
            ),
            "session_too_large",
            2,
        ),
        (
            EntryPreparationStore(
                root_dir=tmp_path / "count-limit",
                max_session_files=1,
            ),
            "too_many_files",
            2,
        ),
    ]

    for store, expected_code, attempt in cases:
        def override_store():
            return store

        app.dependency_overrides[get_entry_preparation_store] = override_store
        try:
            with TestClient(app) as local_client:
                created = _create(local_client)
                first = local_client.post(
                    f"/api/entry-preparations/{created['preparation_id']}/files",
                    headers={"X-Preparation-Token": created["token"]},
                    files={"files": ("um.pdf", pdf, "application/pdf")},
                )
                response = first
                if attempt == 2:
                    assert first.status_code == 201
                    response = local_client.post(
                        f"/api/entry-preparations/{created['preparation_id']}/files",
                        headers={"X-Preparation-Token": created["token"]},
                        files={"files": ("dois.pdf", pdf, "application/pdf")},
                    )
        finally:
            app.dependency_overrides.pop(get_entry_preparation_store, None)

        assert response.status_code == 413
        assert response.json()["detail"]["code"] == expected_code


def test_initial_price_turn_publishes_validated_current_proposal_over_sse(client):
    created = _create(client)
    agent = _PublishingAgent(_price_proposal())
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"], "mensagem": "Interprete a necessidade."},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert response.status_code == 200
    events = _sse_events(response)
    assert [name for name, _ in events] == ["status", "proposal", "terminal"]
    proposal = events[1][1]["proposal"]
    assert proposal["modo_operacao"] == "pesquisa_precos"
    assert proposal["itens"][0]["unidade"] == "galão de 20 litros"
    assert proposal["itens"][0]["quantidade"] is None
    assert "total" not in proposal["itens"][0]
    assert proposal["version"] == 2

    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == 2
    assert snapshot["proposal"]["objeto"] == proposal["objeto"]
    assert "workspace_id" not in snapshot
    assert agent.calls == [
        {
            "preparation_id": created["preparation_id"],
            "mode": "pesquisa_precos",
            "message": "Interprete a necessidade.",
        }
    ]


@pytest.mark.asyncio
async def test_turn_claims_preparation_before_stream_body_starts(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "turn-claim")
    preparation, token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    response = await run_entry_preparation_turn(
        preparation.preparation_id,
        EntryPreparationTurnRequest(expected_version=preparation.version),
        preparation_token=token,
        store=store,
        agent=_PublishingAgent(_price_proposal()),
    )

    assert preparation.state == "running"
    async for _chunk in response.body_iterator:
        pass
    assert preparation.state == "ready"


@pytest.mark.asyncio
async def test_delete_preparation_before_stream_start_prevents_agent_execution(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "turn-delete-race")
    preparation, token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    agent = _PublishingAgent(_price_proposal())
    response = await run_entry_preparation_turn(
        preparation.preparation_id,
        EntryPreparationTurnRequest(expected_version=preparation.version),
        preparation_token=token,
        store=store,
        agent=agent,
    )

    deleted = await delete_entry_preparation(
        preparation.preparation_id,
        preparation_token=token,
        store=store,
    )
    chunks = [chunk async for chunk in response.body_iterator]

    assert deleted.status_code == 204
    assert chunks == []
    assert agent.calls == []
    assert not preparation.root_dir.exists()


def test_initial_benchmark_turn_accepts_object_with_nullable_question(client):
    created = _create(client, mode="benchmarking", text="Comparar modelos de gestão de frota.")
    agent = _PublishingAgent(_benchmark_proposal())
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert response.status_code == 200
    proposal = _sse_events(response)[1][1]["proposal"]
    assert proposal["modo_operacao"] == "benchmarking"
    assert proposal["objeto"] == "Modelos de gestão de frota administrativa."
    assert proposal["intencao_inicial"] is None
    assert proposal["itens"] == []


def test_invalid_proposal_can_be_repaired_and_foreign_sources_are_rejected(client):
    created = _create(client)
    agent = _RepairingAgent(_price_proposal())
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert response.status_code == 200
    assert [error["status"] for error in agent.errors] == ["erro", "erro"]
    assert agent.errors[0]["code"] == "invalid_proposal"
    assert any("item_key" in item["field"] for item in agent.errors[0]["field_errors"])
    assert agent.errors[1]["code"] == "invalid_proposal"
    assert "foreign-source" in agent.errors[1]["field_errors"][0]["message"]
    assert _sse_events(response)[-1][1]["status"] == "completed"


def test_prose_only_turn_does_not_replace_current_proposal(client):
    created = _create(client)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _NoPublicationAgent()
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    events = _sse_events(response)
    assert [name for name, _ in events] == ["status", "error", "terminal"]
    assert events[-1][1]["status"] == "failed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["proposal"] is None
    assert snapshot["version"] == 1


def test_invalid_initial_turn_persists_conversation_for_resume_without_accepting_proposal(client):
    created = _create(client)
    agent = _MissingPublicationThenResumeAgent(_price_proposal())
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        first_events = _sse_events(first)
        snapshot_after_failure = client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()

        second = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert first_events[-1][1]["status"] == "failed"
    assert snapshot_after_failure["version"] == created["version"]
    assert snapshot_after_failure["proposal"] is None
    assert agent.calls == [
        ("initial", None),
        ("resume", "h" * 32),
    ]
    second_events = _sse_events(second)
    assert second_events[-1][1]["status"] == "completed"
    assert second_events[1][1]["proposal"]["objeto"] == _price_proposal()["objeto"]


def test_initial_agent_cannot_self_authorize_official_basis_exception(client):
    created = _create(client)
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("fonte.pdf", _pdf_bytes("SINAPI 123"), "application/pdf")},
    ).json()
    source_id = uploaded["sources"][0]["source_id"]
    proposal = _price_proposal(source_ids=(source_id,))
    proposal["itens"][0]["base_oficial"] = {
        "sistema": "SINAPI",
        "codigo": "123",
        "source_ref": source_id,
    }
    proposal["itens"][0]["incluir_na_pesquisa"] = True
    proposal["itens"][0]["confirmacao_excepcional"] = True
    agent = _InvalidOnlyAgent(proposal)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert agent.publication["status"] == "erro"
    assert any(
        item["field"] == "itens.0.confirmacao_excepcional"
        for item in agent.publication["field_errors"]
    )
    assert _sse_events(response)[-1][1]["status"] == "failed"


def test_unexpected_agent_failure_is_sanitized_and_releases_session(client):
    created = _create(client)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _ExplodingAgent()
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    events = _sse_events(response)
    assert [name for name, _ in events] == ["status", "error", "terminal"]
    assert "secret" not in json.dumps(events, ensure_ascii=False)
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["state"] == "ready"
    assert snapshot["proposal"] is None


class _EmptyChunks:
    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class _RecordingBridge:
    model = "entry-test-model"
    harness_base_url = "http://127.0.0.1:9"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


class _RecordingAgyAgent:
    configs = []
    tool_results = []

    def __init__(self, config):
        self.config = config
        self.configs.append(config)
        self.conversation_id = "c" * 32
        self.conversation = SimpleNamespace(receive_steps=None)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def chat(self, _prompt):
        tools = {tool.__name__: tool for tool in self.config.tools}
        self.tool_results.append(tools["listar_fontes"]())
        self.tool_results.append(tools["ler_fonte"](source_id="missing-source"))
        self.tool_results.append(tools["publicar_proposta"](proposta=_price_proposal()))
        return SimpleNamespace(chunks=_EmptyChunks())


class _RepairingRecordingAgyAgent(_RecordingAgyAgent):
    publication_results = []

    async def chat(self, _prompt):
        tools = {tool.__name__: tool for tool in self.config.tools}
        invalid = _price_proposal()
        duplicate = json.loads(json.dumps(invalid["itens"][0]))
        duplicate["numero"] = 2
        invalid["itens"].append(duplicate)
        self.publication_results.append(tools["publicar_proposta"](proposta=invalid))
        self.publication_results.append(tools["publicar_proposta"](proposta=_price_proposal()))
        return SimpleNamespace(chunks=_EmptyChunks())


class _RepairingCatalogAgyAgent(_RecordingAgyAgent):
    publication_results = []

    async def chat(self, _prompt):
        tools = {tool.__name__: tool for tool in self.config.tools}
        source_id = tools["listar_fontes"]()["sources"][0]["source_id"]
        assert "616604" in tools["ler_fonte"](source_id=source_id)["conteudo"]
        proposal = _price_proposal(source_ids=(source_id,))
        item = proposal["itens"][0]
        item.update({
            "descricao": "Banco estofado de 95 cm",
            "unidade": "UN",
            "quantidade": 1,
            "incluir_na_pesquisa": False,
            "base_oficial": {
                "sistema": "CATMAT", "codigo": "616604", "source_ref": source_id,
            },
        })
        self.publication_results.append(tools["publicar_proposta"](proposta=proposal))
        item.update({
            "base_oficial": None,
            "descricao": "Banco estofado de 95 cm CATMAT 616604",
            "incluir_na_pesquisa": True,
        })
        self.publication_results.append(tools["publicar_proposta"](proposta=proposal))
        return SimpleNamespace(chunks=_EmptyChunks())


def test_agy_repairs_catalog_cost_confusion_in_the_same_turn(client):
    created = _create(client, text="")
    headers = {"X-Preparation-Token": created["token"]}
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers=headers,
        files={"files": ("banco.pdf", _pdf_bytes(
            "ITEM ESPECIFICACAO CATMAT UF QTD",
            "01 Banco estofado de 95 cm 616604 UN 1",
        ), "application/pdf")},
    ).json()
    _RepairingCatalogAgyAgent.publication_results = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge, agent_factory=_RepairingCatalogAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers=headers,
            json={"expected_version": uploaded["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    rejected, repaired = _RepairingCatalogAgyAgent.publication_results
    assert rejected["status"] == "erro"
    assert rejected["code"] == "invalid_proposal"
    assert repaired["status"] == "ok"
    events = _sse_events(response)
    assert events[-1][1]["status"] == "completed"
    published = next(payload["proposal"] for event, payload in events if event == "proposal")
    item = published["itens"][0]
    assert item["incluir_na_pesquisa"] is True
    assert item["confirmacao_excepcional"] is False
    assert item["base_oficial"] is None
    assert item["quantidade"] == 1
    assert item["descricao"] == "Banco estofado de 95 cm"
    assert "especificacao" not in item


class _ResumingRecordingAgyAgent(_RecordingAgyAgent):
    prompts = []

    def __init__(self, config):
        super().__init__(config)
        self.conversation_id = config.conversation_id or ("z" * 32)

    async def chat(self, prompt):
        self.prompts.append(prompt)
        tools = {tool.__name__: tool for tool in self.config.tools}
        proposal = _price_proposal()
        if len(self.prompts) == 2:
            proposal["objeto"] = "Aquisição de água mineral sem gás em galões de 20 litros."
        assert tools["publicar_proposta"](proposta=proposal)["status"] == "ok"
        return SimpleNamespace(chunks=_EmptyChunks())


class _ReplacingConversationAgyAgent(_ResumingRecordingAgyAgent):
    def __init__(self, config):
        super().__init__(config)
        if config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME:
            self.conversation_id = "y" * 32


class _RepairingResumeAgyAgent(_ResumingRecordingAgyAgent):
    publication_results = []

    async def chat(self, prompt):
        self.prompts.append(prompt)
        tools = {tool.__name__: tool for tool in self.config.tools}
        if self.config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME:
            invalid = _price_proposal()
            duplicate = json.loads(json.dumps(invalid["itens"][0]))
            duplicate["numero"] = 2
            invalid["itens"].append(duplicate)
            self.publication_results.append(tools["publicar_proposta"](proposta=invalid))
            repaired = _price_proposal()
            repaired["objeto"] = "Aquisição revisada de água mineral em galões de 20 litros."
            self.publication_results.append(tools["publicar_proposta"](proposta=repaired))
        else:
            assert tools["publicar_proposta"](proposta=_price_proposal())["status"] == "ok"
        return SimpleNamespace(chunks=_EmptyChunks())


class _FailingResumeAgyAgent(_ResumingRecordingAgyAgent):
    async def chat(self, prompt):
        if self.config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME:
            raise RuntimeError("provider secret must stay private")
        return await super().chat(prompt)


@pytest.mark.asyncio
async def test_agy_entry_agent_is_create_only_and_separate_from_maestro(tmp_path, monkeypatch):
    from app.core.config import settings

    storage_root = tmp_path / "sdk-storage"
    monkeypatch.setattr(settings, "AGY_STORAGE_DIR", str(storage_root))
    store = EntryPreparationStore(root_dir=tmp_path / "prep")
    preparation, _token = store.create(
        mode="pesquisa_precos",
        text="Aquisição de água mineral.",
    )
    _RecordingAgyAgent.configs = []
    _RecordingAgyAgent.tool_results = []
    published = []

    def publish(payload):
        published.append(payload)
        return {"status": "ok"}

    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_RecordingAgyAgent,
    )
    conversation_id = await agent.run_initial(preparation, publish)

    assert conversation_id == "c" * 32
    assert published == [_price_proposal()]
    config = _RecordingAgyAgent.configs[0]
    assert config.app_data_dir == str((storage_root / "_app_data").resolve())
    assert config.session_continuation_mode is agy_types.SessionContinuationMode.CREATE_ONLY
    assert {tool.__name__ for tool in config.tools} == {
        "listar_fontes",
        "ler_fonte",
        "publicar_proposta",
        "solicitar_tabela_itens",
    }
    proposal_tool = next(tool for tool in config.tools if tool.__name__ == "publicar_proposta")
    list_sources_tool = next(tool for tool in config.tools if tool.__name__ == "listar_fontes")
    read_source_tool = next(tool for tool in config.tools if tool.__name__ == "ler_fonte")
    assert list_sources_tool.input_schema == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    assert read_source_tool.input_schema == {
        "type": "object",
        "properties": {"source_id": {"type": "string", "minLength": 1}},
        "required": ["source_id"],
        "additionalProperties": False,
    }
    assert list_sources_tool(toolAction="List sources", toolSummary="Source listing") == {
        "sources": []
    }
    proposal_schema = proposal_tool.input_schema["properties"]["proposta"]
    assert set(proposal_schema["required"]) >= {
        "schema_version",
        "modo_operacao",
        "titulo_workspace",
        "objeto",
        "termos_busca",
    }
    assert "termos_de_busca" not in proposal_schema["properties"]
    item_schema = proposal_tool.input_schema["$defs"]["EntryProposalItem"]
    assert set(item_schema["required"]) >= {"item_key", "numero", "descricao"}
    assert config.subagents == []
    assert config.skills_paths == []
    assert config.capabilities.enable_subagents is False
    assert config.capabilities.enabled_tools == []
    instructions = str(config._get_system_instructions())
    assert "quantidade=1" in instructions
    assert "unidade=null" in instructions
    assert "não omita um item real" in instructions
    assert "Workspace" in instructions
    assert _RecordingAgyAgent.tool_results[1]["code"] == "source_not_found"


def test_agy_fake_runtime_can_repair_rejected_publication_without_provider(client):
    created = _create(client)
    _RepairingRecordingAgyAgent.configs = []
    _RepairingRecordingAgyAgent.publication_results = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_RepairingRecordingAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    events = _sse_events(response)
    assert events[-1][1]["status"] == "completed"
    first, second = _RepairingRecordingAgyAgent.publication_results
    assert first["status"] == "erro"
    assert first["code"] == "invalid_proposal"
    assert any("item_key" in item["field"] for item in first["field_errors"])
    assert second == {"status": "ok"}


def test_second_turn_reuses_same_agy_conversation_with_resume(client):
    created = _create(client)
    _ResumingRecordingAgyAgent.configs = []
    _ResumingRecordingAgyAgent.prompts = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_ResumingRecordingAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"], "mensagem": "Interprete."},
        )
        first_events = _sse_events(first)
        first_version = first_events[1][1]["version"]

        second = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": first_version,
                "mensagem": "Considere somente água sem gás.",
            },
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert second.status_code == 200
    assert _sse_events(second)[-1][1]["status"] == "completed"
    first_config, second_config = _ResumingRecordingAgyAgent.configs
    assert first_config.session_continuation_mode is agy_types.SessionContinuationMode.CREATE_ONLY
    assert second_config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME
    assert second_config.conversation_id == "z" * 32
    assert second_config.save_dir == first_config.save_dir
    assert "Considere somente água sem gás." in _ResumingRecordingAgyAgent.prompts[1]
    assert "Aquisição de água mineral em galões de 20 litros." in _ResumingRecordingAgyAgent.prompts[1]

    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == 3
    assert snapshot["proposal"]["objeto"] == (
        "Aquisição de água mineral sem gás em galões de 20 litros."
    )
    assert "proposal_history" not in snapshot
    assert "drafts" not in snapshot


def test_resume_rejects_silent_conversation_recreation_and_keeps_current_proposal(client):
    created = _create(client)
    _ReplacingConversationAgyAgent.configs = []
    _ReplacingConversationAgyAgent.prompts = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_ReplacingConversationAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        first_events = _sse_events(first)
        first_proposal = first_events[1][1]["proposal"]

        second = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": first_proposal["version"],
                "mensagem": "Revise sem perder a conversa.",
            },
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    events = _sse_events(second)
    assert [name for name, _ in events] == ["status", "error", "terminal"]
    assert events[-1][1]["status"] == "failed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == first_proposal["version"]
    assert snapshot["proposal"]["objeto"] == first_proposal["objeto"]


def test_resume_can_repair_structured_publication_error_and_publish_again(client):
    created = _create(client)
    _RepairingResumeAgyAgent.configs = []
    _RepairingResumeAgyAgent.prompts = []
    _RepairingResumeAgyAgent.publication_results = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_RepairingResumeAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        first_version = _sse_events(first)[1][1]["version"]
        second = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_version, "mensagem": "Revise a proposta."},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    invalid, repaired = _RepairingResumeAgyAgent.publication_results
    assert invalid["status"] == "erro"
    assert invalid["code"] == "invalid_proposal"
    assert any("item_key" in item["field"] for item in invalid["field_errors"])
    assert repaired == {"status": "ok"}
    events = _sse_events(second)
    assert [name for name, _ in events] == ["status", "proposal", "terminal"]
    assert events[1][1]["proposal"]["objeto"] == (
        "Aquisição revisada de água mineral em galões de 20 litros."
    )


def test_resume_cannot_cross_preparation_token_scope(client):
    first_preparation = _create(client)
    second_preparation = _create(client, text="Outra preparação.")
    _ResumingRecordingAgyAgent.configs = []
    _ResumingRecordingAgyAgent.prompts = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_ResumingRecordingAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{first_preparation['preparation_id']}/turns",
            headers={"X-Preparation-Token": first_preparation["token"]},
            json={"expected_version": first_preparation["version"]},
        )
        first_version = _sse_events(first)[1][1]["version"]
        forbidden = client.post(
            f"/api/entry-preparations/{first_preparation['preparation_id']}/turns",
            headers={"X-Preparation-Token": second_preparation["token"]},
            json={"expected_version": first_version, "mensagem": "Tente retomar."},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["code"] == "preparation_access_denied"
    assert len(_ResumingRecordingAgyAgent.configs) == 1


def test_resume_failure_is_recoverable_keeps_current_proposal_and_does_not_fallback(client):
    created = _create(client)
    _FailingResumeAgyAgent.configs = []
    _FailingResumeAgyAgent.prompts = []
    agent = AgyEntryPreparationAgent(
        bridge_factory=_RecordingBridge,
        agent_factory=_FailingResumeAgyAgent,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        first_events = _sse_events(first)
        first_proposal = first_events[1][1]["proposal"]
        second = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_proposal["version"], "mensagem": "Revise."},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    events = _sse_events(second)
    assert [name for name, _ in events] == ["status", "error", "terminal"]
    assert events[1][1]["code"] == "preparation_agent_failed"
    assert events[1][1]["retryable"] is True
    assert "secret" not in json.dumps(events, ensure_ascii=False)
    assert events[-1][1]["status"] == "failed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == first_proposal["version"]
    assert snapshot["proposal"]["objeto"] == first_proposal["objeto"]
    assert len(_FailingResumeAgyAgent.configs) == 2
    assert _FailingResumeAgyAgent.configs[1].session_continuation_mode is agy_types.SessionContinuationMode.RESUME


@pytest.mark.parametrize("repair", ["publication", "human_edit"])
def test_failed_correction_keeps_proposal_visible_but_blocks_confirmation_until_repaired(client, repair):
    created = _create(client)
    initial = _price_proposal()
    revised = {
        **initial,
        "objeto": "Aquisição revisada de água mineral em galões de 20 litros.",
    }
    confirmation_calls = []

    class _AcceptingConfirmationService:
        def replay(self, *args, **kwargs):
            return None

        def confirm(self, db, preparation, **kwargs):
            confirmation_calls.append(preparation.public_snapshot())
            return SimpleNamespace(
                workspace_id="workspace-after-repair",
                referential_revision="rev-1",
                modo_operacao=preparation.mode,
                discovery_status="pending",
            )

    def override_db():
        yield object()

    service = _AcceptingConfirmationService()
    waker = _RecordingDiscoveryWaker()
    try:
        app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(initial)
        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        first_proposal = next(
            payload for event, payload in _sse_events(first) if event == "proposal"
        )

        app.dependency_overrides[get_entry_preparation_agent] = lambda: _NoResumePublicationAgent()
        failed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": first_proposal["version"],
                "mensagem": "Corrija materialmente o objeto antes de confirmar.",
            },
        )
        assert _sse_events(failed)[-1][1]["status"] == "failed"

        snapshot = client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()
        assert snapshot["proposal"]["objeto"] == initial["objeto"]
        assert snapshot["proposal_confirmable"] is False

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_entry_confirmation_service] = lambda: service
        app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
        rejected = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "stale-correction-174-00001",
            },
            json={
                "expected_version": first_proposal["version"],
                "escopo_pesquisa": "ampla",
            },
        )
        assert rejected.status_code == 409
        assert rejected.json()["detail"]["code"] == "stale_proposal"
        assert confirmation_calls == []

        app.dependency_overrides[get_entry_preparation_agent] = lambda: _ResumePublishingAgent(revised)
        if repair == "human_edit":
            repaired = client.put(
                f"/api/entry-preparations/{created['preparation_id']}/proposal",
                headers={"X-Preparation-Token": created["token"]},
                json={"expected_version": first_proposal["version"], "proposal": revised,
                      "termos_busca_revisados": True},
            )
            assert repaired.status_code == 200
            repaired_proposal = repaired.json()
        else:
            repaired = client.post(
                f"/api/entry-preparations/{created['preparation_id']}/turns",
                headers={"X-Preparation-Token": created["token"]},
                json={
                    "expected_version": first_proposal["version"],
                    "mensagem": "Aplique a correção novamente.",
                },
            )
            repaired_proposal = next(
                payload for event, payload in _sse_events(repaired) if event == "proposal"
            )
        repaired_snapshot = client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()
        assert repaired_snapshot["proposal_confirmable"] is True
        assert repaired_snapshot["proposal"]["objeto"] == revised["objeto"]

        confirmed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "stale-correction-174-00002",
            },
            json={
                "expected_version": repaired_proposal["version"],
                "escopo_pesquisa": "ampla",
            },
        )
        assert confirmed.status_code == 201
        assert len(confirmation_calls) == 1
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_confirmation_service, None)
        app.dependency_overrides.pop(get_db, None)


def test_confirm_price_preparation_creates_one_workspace_and_rev1(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    client = TestClient(app)
    try:
        created = _create(client)
        agent = _PublishingAgent(_price_proposal())
        app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"], "mensagem": "Prepare."},
        )
        proposal_event = next(
            payload for event, payload in _sse_events(turn) if event == "proposal"
        )

        confirmed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "confirm-price-174-00000001",
            },
            json={
                "expected_version": proposal_event["version"],
                "escopo_pesquisa": "ampla",
            },
        )

        assert confirmed.status_code == 201
        body = confirmed.json()
        assert body["referential_revision"] == "rev-1"
        assert body["modo_operacao"] == "pesquisa_precos"
        assert body["discovery_status"] == "pending"
        assert waker.workspace_ids == [body["workspace_id"]]

        with sessions() as db:
            workspaces = db.query(Workspace).all()
            assert len(workspaces) == 1
            workspace = workspaces[0]
            assert workspace.id == body["workspace_id"]
            assert workspace.status == "fetching"
            assert workspace.tipo_busca == "ambos"
            assert workspace.modo_operacao == "pesquisa_precos"
            assert workspace.display_title == "Água mineral"
            assert workspace.active_referential_revision == "rev-1"

            criteria = json.loads(workspace.criterios_json)
            assert criteria["objeto"] == "Aquisição de água mineral em galões de 20 litros."
            assert criteria["entry_reference"]["itens"][0]["quantidade"] is None
            assert "valor_total" not in criteria["entry_reference"]["itens"][0]
            assert (
                db.query(ResearchReferentialRevision)
                .filter_by(workspace_id=workspace.id)
                .count()
                == 1
            )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_confirm_replay_survives_discard_and_rejects_divergent_command(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    client = TestClient(app)
    try:
        created = _create(client)
        app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
            _price_proposal()
        )
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )
        headers = {
            "X-Preparation-Token": created["token"],
            "Idempotency-Key": "confirm-replay-174-0000001",
        }
        command = {"expected_version": version, "escopo_pesquisa": "ampla"}

        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers=headers,
            json=command,
        )
        replay = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers=headers,
            json=command,
        )
        second_key_replay = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "confirm-replay-second-key-174",
            },
            json=command,
        )
        conflict = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers=headers,
            json={"expected_version": version, "escopo_pesquisa": "economicidade_atas"},
        )

        assert first.status_code == 201
        assert replay.status_code == 200
        assert replay.json() == first.json()
        assert second_key_replay.status_code == 200
        assert second_key_replay.json() == first.json()
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "idempotency_conflict"
        assert waker.workspace_ids == [first.json()["workspace_id"]]

        with sessions() as db:
            assert db.query(Workspace).count() == 1
            assert db.query(ResearchReferentialRevision).count() == 1
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_confirm_benchmarking_accepts_missing_initial_intent(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
        _benchmark_proposal()
    )
    client = TestClient(app)
    try:
        created = _create(client, mode="benchmarking", text="Compare modelos de gestão.")
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )

        confirmed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "confirm-benchmark-174-00001",
            },
            json={"expected_version": version, "escopo_pesquisa": "ampla"},
        )

        assert confirmed.status_code == 201
        with sessions() as db:
            workspace = db.query(Workspace).one()
            criteria = json.loads(workspace.criterios_json)
            assert workspace.modo_operacao == "benchmarking"
            assert workspace.tipo_busca == "ambos"
            assert criteria["entry_reference"]["itens"] == []
            assert criteria["entry_reference"]["intencao_inicial"] is None
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_confirm_without_current_proposal_returns_422_and_creates_nothing(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    waker = _RecordingDiscoveryWaker()
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    client = TestClient(app)
    try:
        created = _create(client)
        response = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "confirm-empty-174-000000001",
            },
            json={"expected_version": created["version"], "escopo_pesquisa": "ampla"},
        )

        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "proposal_required"
        with sessions() as db:
            assert db.query(Workspace).count() == 0
            assert db.query(ResearchReferentialRevision).count() == 0
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_confirm_revalidates_current_proposal_and_rejects_mutated_invalid_json(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_initial_discovery_waker] = lambda: _RecordingDiscoveryWaker()
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
        _price_proposal()
    )
    client = TestClient(app)
    try:
        created = _create(client)
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )
        preparation = store.get(created["preparation_id"], created["token"])
        preparation.proposal["itens"][0]["unidade"] = None

        confirmed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "confirm-invalid-current-174-01",
            },
            json={"expected_version": version, "escopo_pesquisa": "ampla"},
        )

        assert confirmed.status_code == 422
        assert confirmed.json()["detail"]["code"] == "invalid_proposal"
        with sessions() as db:
            assert db.query(Workspace).count() == 0
            assert db.query(ResearchReferentialRevision).count() == 0
            assert db.query(EntryConfirmationReceipt).count() == 0
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_confirmation_copies_source_and_preserves_manifest_metadata(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    payload = b"referencia-validada"
    source_path = preparation.root_dir / "source.upload"
    source_path.write_bytes(payload)
    source = PreparationSource(
        source_id="source-174",
        name="referencia.pdf",
        sha256=sha256(payload).hexdigest(),
        type="pdf",
        state="ready",
        size_bytes=len(payload),
        path=source_path,
        coverage={"completa": False, "paginas_lidas": 2, "paginas_total": 3},
        warning="Cobertura parcial: 2 de 3 páginas.",
    )
    preparation.sources.append(source)
    preparation.proposal = _price_proposal(source_ids=(source.source_id,))
    storage_root = tmp_path / "final-entry-references"
    decisions = CandidateDecisionService()
    service = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=storage_root,
    )

    with sessions() as db:
        result = service.confirm(
            db,
            preparation,
            token=token,
            idempotency_key="confirm-source-manifest-174-01",
            expected_version=preparation.version,
            search_scope="ampla",
        )
        receipt = db.query(EntryConfirmationReceipt).one()
        manifest = json.loads(receipt.source_manifest_json)

    assert result.created is True
    assert len(manifest) == 2
    text_entry = next(entry for entry in manifest if entry["type"] == "text")
    assert (storage_root / text_entry["relative_path"]).read_text(encoding="utf-8") == preparation.text
    entry = next(entry for entry in manifest if entry["source_id"] == source.source_id)
    assert entry["source_id"] == source.source_id
    assert entry["name"] == source.name
    assert entry["sha256"] == source.sha256
    assert entry["coverage"] == source.coverage
    assert entry["warning"] == source.warning
    assert entry["relative_path"].startswith(f"{result.workspace_id}/")
    assert "entry-preparations" not in entry["relative_path"]
    copied = storage_root / entry["relative_path"]
    assert copied.read_bytes() == payload
    store.close()
    engine.dispose()


def test_confirmation_rolls_back_workspace_revision_receipt_and_copied_source_on_failure(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    payload = b"fonte-para-rollback"
    source_path = preparation.root_dir / "source.upload"
    source_path.write_bytes(payload)
    source = PreparationSource(
        source_id="source-rollback-174",
        name="rollback.pdf",
        sha256=sha256(payload).hexdigest(),
        type="pdf",
        state="ready",
        size_bytes=len(payload),
        path=source_path,
        coverage={"completa": True},
    )
    preparation.sources.append(source)
    preparation.proposal = _price_proposal(source_ids=(source.source_id,))
    storage_root = tmp_path / "final-entry-references"
    decisions = CandidateDecisionService()
    referentials = ReferentialRevisionService(decisions)
    service = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        referentials,
        storage_root=storage_root,
    )

    def explode_after_workspace_flush(*args, **kwargs):
        raise RuntimeError("forced referential failure")

    monkeypatch.setattr(referentials, "confirm_initial", explode_after_workspace_flush)
    with sessions() as db:
        with pytest.raises(RuntimeError, match="forced referential failure"):
            service.confirm(
                db,
                preparation,
                token=token,
                idempotency_key="confirm-rollback-174-000001",
                expected_version=preparation.version,
                search_scope="ampla",
            )
        assert db.query(Workspace).count() == 0
        assert db.query(ResearchReferentialRevision).count() == 0
        assert db.query(EntryConfirmationReceipt).count() == 0

    assert preparation.root_dir.exists()
    assert not storage_root.exists() or list(storage_root.iterdir()) == []
    store.close()
    engine.dispose()


def test_confirmation_post_commit_failure_preserves_receipt_and_final_source(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    payload = b"fonte-commitada"
    source_path = preparation.root_dir / "source.upload"
    source_path.write_bytes(payload)
    source = PreparationSource(
        source_id="source-post-commit-174",
        name="commitada.pdf",
        sha256=sha256(payload).hexdigest(),
        type="pdf",
        state="ready",
        size_bytes=len(payload),
        path=source_path,
        coverage={"completa": True},
    )
    preparation.sources.append(source)
    preparation.proposal = _price_proposal(source_ids=(source.source_id,))
    storage_root = tmp_path / "final-entry-references"
    decisions = CandidateDecisionService()
    service = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=storage_root,
    )

    with sessions() as db:
        original_refresh = db.refresh

        def fail_receipt_refresh(instance, *args, **kwargs):
            if isinstance(instance, EntryConfirmationReceipt):
                raise RuntimeError("forced post-commit refresh failure")
            return original_refresh(instance, *args, **kwargs)

        monkeypatch.setattr(db, "refresh", fail_receipt_refresh)
        with pytest.raises(RuntimeError, match="forced post-commit refresh failure"):
            service.confirm(
                db,
                preparation,
                token=token,
                idempotency_key="confirm-post-commit-174-0001",
                expected_version=preparation.version,
                search_scope="ampla",
            )

    command = {
        "expected_version": preparation.version,
        "escopo_pesquisa": "ampla",
    }
    with sessions() as db:
        replay = service.replay(
            db,
            preparation_id=preparation.preparation_id,
            token=token,
            idempotency_key="confirm-post-commit-174-0001",
            command=command,
        )
        assert replay is not None
        assert replay.created is False
        path, manifest_entry = EntryReferenceService(
            storage_root=storage_root
        ).source_file(db, replay.workspace_id, source.source_id)

    assert manifest_entry["sha256"] == source.sha256
    assert path.read_bytes() == payload
    store.close()
    engine.dispose()


def test_confirmation_economicidade_persists_atas_only_current_plan(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Água mineral")
    preparation.proposal = _price_proposal()
    decisions = CandidateDecisionService()
    service = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=tmp_path / "entry-references",
    )

    with sessions() as db:
        result = service.confirm(
            db,
            preparation,
            token=token,
            idempotency_key="confirm-economicidade-174-001",
            expected_version=preparation.version,
            search_scope="economicidade_atas",
        )
        workspace = db.query(Workspace).one()
        receipt = db.query(EntryConfirmationReceipt).one()
        plan = json.loads(receipt.discovery_plan_json)

    assert result.workspace_id == workspace.id
    assert workspace.tipo_busca == "atas"
    assert plan["tipo_busca"] == "atas"
    assert plan["somente_vigentes"] is True
    assert plan["max_hits_por_fonte"] == 200
    store.close()
    engine.dispose()


def test_replay_retries_transient_cleanup_without_creating_another_workspace(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_initial_discovery_waker] = lambda: _RecordingDiscoveryWaker()
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
        _price_proposal()
    )
    client = TestClient(app)
    try:
        created = _create(client)
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )
        real_discard = store.discard
        discard_calls = []

        def flaky_discard(preparation_id):
            discard_calls.append(preparation_id)
            if len(discard_calls) == 1:
                raise RuntimeError("temporary cleanup failure")
            return real_discard(preparation_id)

        monkeypatch.setattr(store, "discard", flaky_discard)
        headers = {
            "X-Preparation-Token": created["token"],
            "Idempotency-Key": "confirm-cleanup-replay-174-01",
        }
        command = {"expected_version": version, "escopo_pesquisa": "ampla"}

        first = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers=headers,
            json=command,
        )
        replay = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers=headers,
            json=command,
        )

        assert first.status_code == 201
        assert replay.status_code == 200
        assert replay.json() == first.json()
        assert discard_calls == [created["preparation_id"], created["preparation_id"]]
        with sessions() as db:
            assert db.query(Workspace).count() == 1
            assert db.query(ResearchReferentialRevision).count() == 1
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_patch_preparation_requires_fresh_version_and_invalidates_material_proposal(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
        _price_proposal()
    )
    client = TestClient(app)
    try:
        created = _create(client)
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        current_version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )

        denied = client.patch(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": "wrong-token"},
            json={"expected_version": current_version, "texto": "Texto revisado"},
        )
        stale = client.patch(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"], "texto": "Texto revisado"},
        )
        updated = client.patch(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": current_version, "texto": "Texto revisado"},
        )

        assert denied.status_code == 403
        assert stale.status_code == 409
        assert stale.json()["detail"]["code"] == "stale_version"
        assert updated.status_code == 200
        assert updated.json()["texto"] == "Texto revisado"
        assert updated.json()["version"] == current_version + 1
        assert updated.json()["proposal"] is None
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()


def test_delete_source_preserves_other_source_and_invalidates_affected_proposal(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    client = TestClient(app)
    try:
        created = _create(client)
        uploaded = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files",
            headers={"X-Preparation-Token": created["token"]},
            files=[
                ("files", ("primeira.pdf", _pdf_bytes("fonte primeira"), "application/pdf")),
                ("files", ("segunda.pdf", _pdf_bytes("fonte segunda"), "application/pdf")),
            ],
        )
        assert uploaded.status_code == 201
        first, second = uploaded.json()["sources"]
        proposal = _price_proposal(source_ids=(first["source_id"],))
        app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(proposal)
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded.json()["version"]},
        )
        assert any(event == "proposal" for event, _payload in _sse_events(turn))

        removed = client.delete(
            f"/api/entry-preparations/{created['preparation_id']}/files/{first['source_id']}",
            headers={"X-Preparation-Token": created["token"]},
        )

        assert removed.status_code == 200
        assert [source["source_id"] for source in removed.json()["sources"]] == [second["source_id"]]
        assert removed.json()["proposal"]["fontes"] == []
        assert not removed.json()["proposal_confirmable"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()


def test_retry_reprocesses_only_failed_source_and_rejects_ready_source(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    client = TestClient(app)
    try:
        created = _create(client)
        uploaded = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files",
            headers={"X-Preparation-Token": created["token"]},
            files=[
                ("files", ("vazia.pdf", _pdf_bytes(), "application/pdf")),
                ("files", ("valida.pdf", _pdf_bytes("texto valido"), "application/pdf")),
            ],
        )
        assert uploaded.status_code == 201
        failed = next(source for source in uploaded.json()["sources"] if source["state"] == "failed")
        ready = next(source for source in uploaded.json()["sources"] if source["state"] == "ready")

        retried = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files/{failed['source_id']}/retry",
            headers={"X-Preparation-Token": created["token"]},
        )
        invalid_retry = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files/{ready['source_id']}/retry",
            headers={"X-Preparation-Token": created["token"]},
        )

        assert retried.status_code == 200
        assert retried.json()["source"]["source_id"] == failed["source_id"]
        assert invalid_retry.status_code == 422
        assert invalid_retry.json()["detail"]["code"] == "source_not_failed"
        snapshot = client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()
        assert {source["source_id"] for source in snapshot["sources"]} == {
            failed["source_id"],
            ready["source_id"],
        }
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()


def test_agent_cannot_authorize_official_basis_exception_but_human_put_can(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    client = TestClient(app)
    try:
        created = _create(client)
        uploaded = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files",
            headers={"X-Preparation-Token": created["token"]},
            files={"files": ("base.pdf", _pdf_bytes("codigo oficial 123456"), "application/pdf")},
        ).json()
        source_id = uploaded["sources"][0]["source_id"]
        agent_payload = _official_basis_proposal(source_id, include=True, confirmed=True)
        invalid_agent = _InvalidOnlyAgent(agent_payload)
        app.dependency_overrides[get_entry_preparation_agent] = lambda: invalid_agent

        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
        assert invalid_agent.publication["status"] == "erro"
        assert any(event == "error" for event, _payload in _sse_events(turn))

        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": uploaded["version"],
                "proposal": _official_basis_proposal(source_id, include=True, confirmed=True),
            },
        )
        stale = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": uploaded["version"],
                "proposal": _official_basis_proposal(source_id, include=False, confirmed=False),
            },
        )

        assert edited.status_code == 200
        item = edited.json()["proposal"]["itens"][0]
        assert item["incluir_na_pesquisa"] is True
        assert item["confirmacao_excepcional"] is True
        assert stale.status_code == 409
        assert stale.json()["detail"]["code"] == "stale_version"
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()


def test_turn_receives_human_edited_proposal_without_confirming_stale_search_terms(client):
    created = _create(client)
    initial = _price_proposal()
    edited = json.loads(json.dumps(initial))
    edited["objeto"] = "Aquisição de água mineral em garrafas de 500 ml."
    revised = {**edited, "termos_busca": ["água mineral 500 ml"]}

    class _EditedProposalAgent(_SequencedPublishingAgent):
        async def run_resume(self, preparation, publish_proposal, *, message=""):
            self.received_proposal = json.loads(json.dumps(preparation.proposal))
            self.received_conversation = preparation.sdk_conversation_id
            return await super().run_resume(preparation, publish_proposal, message=message)

    agent = _EditedProposalAgent(initial, revised)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    try:
        first = client.post(url + "/turns", headers=headers,
                            json={"expected_version": created["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first)
                       if event == "proposal")
        response = client.post(url + "/turns", headers=headers, json={
            "expected_version": version,
            "mensagem": "Atualize os itens e os termos conforme o objeto editado.",
            "proposal": edited,
        })
        assert response.status_code == 200
        assert _sse_events(response)[-1][1]["status"] == "completed"
        assert agent.received_proposal == edited
        assert agent.received_conversation == "s" * 32
        current = client.get(url, headers=headers).json()
        assert current["proposal"]["objeto"] == edited["objeto"]
        assert current["proposal"]["termos_busca"] == ["água mineral 500 ml"]
        assert current["proposal_confirmable"] is True
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


def test_failed_turn_with_human_edits_preserves_current_proposal_and_terms_guard(client):
    created = _create(client)
    initial = _price_proposal()
    edited = {**initial, "objeto": "Aquisição de água mineral em garrafas de 500 ml."}
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(initial)
    try:
        first = client.post(url + "/turns", headers=headers,
                            json={"expected_version": created["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first)
                       if event == "proposal")
        app.dependency_overrides[get_entry_preparation_agent] = lambda: _NoResumePublicationAgent()
        failed = client.post(url + "/turns", headers=headers, json={
            "expected_version": version, "proposal": edited,
        })
        assert _sse_events(failed)[-1][1]["status"] == "failed"
        current = client.get(url, headers=headers).json()
        assert current["version"] == version
        assert current["proposal"]["objeto"] == initial["objeto"]
        assert current["proposal_confirmable"] is False

        # A failed interpretation cannot silently approve the old search terms.
        rejected = client.put(url + "/proposal", headers=headers, json={
            "expected_version": version, "proposal": edited,
        })
        assert rejected.status_code == 422
        assert rejected.json()["detail"]["code"] == "stale_search_terms"
        reviewed = client.put(url + "/proposal", headers=headers, json={
            "expected_version": version, "proposal": edited, "termos_busca_revisados": True,
        })
        assert reviewed.status_code == 200
        assert reviewed.json()["proposal_confirmable"] is True
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


def test_human_material_object_edit_requires_revised_search_terms(client):
    created = _create(client)
    first_proposal = _price_proposal()
    first = client.put(
        f"/api/entry-preparations/{created['preparation_id']}/proposal",
        headers={"X-Preparation-Token": created["token"]},
        json={
            "expected_version": created["version"],
            "proposal": first_proposal,
        },
    )
    assert first.status_code == 200

    changed = json.loads(json.dumps(first_proposal))
    changed["objeto"] = "Aquisição de água mineral em garrafas de 500 ml."
    stale_terms = client.put(
        f"/api/entry-preparations/{created['preparation_id']}/proposal",
        headers={"X-Preparation-Token": created["token"]},
        json={
            "expected_version": first.json()["version"],
            "proposal": changed,
        },
    )

    assert stale_terms.status_code == 422
    assert stale_terms.json()["detail"]["code"] == "stale_search_terms"
    assert stale_terms.json()["detail"]["field_errors"] == [
        {
            "field": "termos_busca",
            "message": "revise explicitamente os termos após alterar materialmente o objeto",
        }
    ]

    reviewed = client.put(
        f"/api/entry-preparations/{created['preparation_id']}/proposal",
        headers={"X-Preparation-Token": created["token"]},
        json={
            "expected_version": first.json()["version"],
            "termos_busca_revisados": True,
            "proposal": changed,
        },
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["proposal"]["objeto"] == changed["objeto"]


def test_concurrent_proposal_puts_with_same_version_are_serialized(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    first_client = TestClient(app)
    second_client = TestClient(app)
    try:
        created = _create(first_client)
        preparation = store.get(created["preparation_id"], created["token"])
        first_proposal = _price_proposal()
        second_proposal = json.loads(json.dumps(first_proposal))
        second_proposal["titulo_workspace"] = "Água mineral revisada"
        barrier = Barrier(3)
        responses = []

        def submit(client, proposal):
            barrier.wait()
            responses.append(
                client.put(
                    f"/api/entry-preparations/{created['preparation_id']}/proposal",
                    headers={"X-Preparation-Token": created["token"]},
                    json={
                        "expected_version": created["version"],
                        "proposal": proposal,
                    },
                )
            )

        with preparation.mutation_lock:
            first_thread = Thread(target=submit, args=(first_client, first_proposal))
            second_thread = Thread(target=submit, args=(second_client, second_proposal))
            first_thread.start()
            second_thread.start()
            barrier.wait()

        first_thread.join(timeout=5)
        second_thread.join(timeout=5)
        assert not first_thread.is_alive()
        assert not second_thread.is_alive()
        assert sorted(response.status_code for response in responses) == [200, 409]
        conflict = next(response for response in responses if response.status_code == 409)
        assert conflict.json()["detail"]["code"] == "stale_version"
        snapshot = first_client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()
        assert snapshot["version"] == created["version"] + 1
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        first_client.close()
        second_client.close()
        store.close()


def test_turn_claim_and_human_proposal_edit_share_session_serialization(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    agent = _PublishingAgent(_price_proposal())
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    first_client = TestClient(app)
    second_client = TestClient(app)
    try:
        created = _create(first_client)
        preparation = store.get(created["preparation_id"], created["token"])
        edited_proposal = _price_proposal()
        edited_proposal["titulo_workspace"] = "Edição humana concorrente"
        barrier = Barrier(3)
        responses = []

        def run_turn():
            barrier.wait()
            responses.append(
                first_client.post(
                    f"/api/entry-preparations/{created['preparation_id']}/turns",
                    headers={"X-Preparation-Token": created["token"]},
                    json={"expected_version": created["version"]},
                )
            )

        def edit_proposal():
            barrier.wait()
            responses.append(
                second_client.put(
                    f"/api/entry-preparations/{created['preparation_id']}/proposal",
                    headers={"X-Preparation-Token": created["token"]},
                    json={
                        "expected_version": created["version"],
                        "proposal": edited_proposal,
                    },
                )
            )

        with preparation.mutation_lock:
            turn_thread = Thread(target=run_turn)
            edit_thread = Thread(target=edit_proposal)
            turn_thread.start()
            edit_thread.start()
            barrier.wait()

        turn_thread.join(timeout=5)
        edit_thread.join(timeout=5)
        assert not turn_thread.is_alive()
        assert not edit_thread.is_alive()
        assert sorted(response.status_code for response in responses) == [200, 409]
        conflict = next(response for response in responses if response.status_code == 409)
        assert conflict.json()["detail"]["code"] in {"stale_version", "preparation_busy"}
        snapshot = first_client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        ).json()
        assert snapshot["version"] == created["version"] + 1
        assert snapshot["proposal"] is not None
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        first_client.close()
        second_client.close()
        store.close()


def test_confirmation_claim_and_proposal_edit_cannot_snapshot_same_version(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    decisions = CandidateDecisionService()
    service = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=tmp_path / "entry-references",
    )
    waker = _RecordingDiscoveryWaker()

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_confirmation_service] = lambda: service
    app.dependency_overrides[get_initial_discovery_waker] = lambda: waker
    first_client = TestClient(app)
    second_client = TestClient(app)
    try:
        created = _create(first_client)
        published = first_client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": created["version"],
                "proposal": _price_proposal(),
            },
        )
        assert published.status_code == 200
        current_version = published.json()["version"]
        preparation = store.get(created["preparation_id"], created["token"])
        edited_proposal = _price_proposal()
        edited_proposal["titulo_workspace"] = "Edição concorrente à confirmação"
        barrier = Barrier(3)
        responses = []

        def confirm():
            barrier.wait()
            responses.append(
                first_client.post(
                    f"/api/entry-preparations/{created['preparation_id']}/confirm",
                    headers={
                        "X-Preparation-Token": created["token"],
                        "Idempotency-Key": "confirm-concurrency-174-0001",
                    },
                    json={
                        "expected_version": current_version,
                        "escopo_pesquisa": "ampla",
                    },
                )
            )

        def edit_proposal():
            barrier.wait()
            responses.append(
                second_client.put(
                    f"/api/entry-preparations/{created['preparation_id']}/proposal",
                    headers={"X-Preparation-Token": created["token"]},
                    json={
                        "expected_version": current_version,
                        "proposal": edited_proposal,
                    },
                )
            )

        with preparation.mutation_lock:
            confirm_thread = Thread(target=confirm)
            edit_thread = Thread(target=edit_proposal)
            confirm_thread.start()
            edit_thread.start()
            barrier.wait()

        confirm_thread.join(timeout=5)
        edit_thread.join(timeout=5)
        assert not confirm_thread.is_alive()
        assert not edit_thread.is_alive()
        status_codes = sorted(response.status_code for response in responses)
        assert status_codes in ([200, 409], [201, 409], [201, 410])
        assert not all(response.status_code in {200, 201} for response in responses)
    finally:
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_confirmation_service, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        first_client.close()
        second_client.close()
        store.close()
        engine.dispose()


def test_draft_allows_null_unit_but_confirmation_requires_unit(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    client = TestClient(app)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        created = _create(client)
        draft = _price_proposal()
        draft["itens"][0]["unidade"] = None
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={
                "expected_version": created["version"],
                "proposal": draft,
            },
        )

        assert edited.status_code == 200
        assert edited.json()["proposal"]["itens"][0]["unidade"] is None

        preparation = store.get(created["preparation_id"], created["token"])
        decisions = CandidateDecisionService()
        confirmation = EntryConfirmationService(
            WorkspaceCoreService(decision_service=decisions),
            ReferentialRevisionService(decisions),
            storage_root=tmp_path / "entry-references",
        )
        with sessions() as db:
            with pytest.raises(EntryConfirmationError) as caught:
                confirmation.confirm(
                    db,
                    preparation,
                    token=created["token"],
                    idempotency_key="confirm-null-unit-174-0001",
                    expected_version=edited.json()["version"],
                    search_scope="ampla",
                )
        assert caught.value.code == "invalid_proposal"
        assert caught.value.field_errors == [
            {
                "field": "itens.0.unidade",
                "message": "item incluído em Preços exige unidade",
            }
        ]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()
        engine.dispose()


def test_resume_preserves_human_authorized_official_basis_exception(client):
    created = _create(client)
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("base.pdf", _pdf_bytes("codigo oficial 123456"), "application/pdf")},
    ).json()
    source_id = uploaded["sources"][0]["source_id"]
    authorized = _official_basis_proposal(source_id, include=True, confirmed=True)
    agent = _SequencedPublishingAgent(
        _price_proposal(source_ids=(source_id,)),
        authorized,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first_turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
        first_version = _sse_events(first_turn)[1][1]["version"]
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_version, "proposal": authorized},
        )
        assert edited.status_code == 200

        resumed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": edited.json()["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert agent.resume_publication == {"status": "ok"}
    assert _sse_events(resumed)[-1][1]["status"] == "completed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    item = snapshot["proposal"]["itens"][0]
    assert item["confirmacao_excepcional"] is True
    assert item["base_oficial"] == authorized["itens"][0]["base_oficial"]


def test_resume_cannot_reuse_human_exception_consent_for_a_new_item(client):
    created = _create(client)
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("base.pdf", _pdf_bytes("codigo oficial 123456"), "application/pdf")},
    ).json()
    source_id = uploaded["sources"][0]["source_id"]
    authorized = _official_basis_proposal(source_id, include=True, confirmed=True)
    resumed_proposal = json.loads(json.dumps(authorized))
    new_item = json.loads(json.dumps(authorized["itens"][0]))
    new_item["item_key"] = "agua-20l-novo"
    new_item["numero"] = 2
    resumed_proposal["itens"].append(new_item)
    agent = _SequencedPublishingAgent(
        _price_proposal(source_ids=(source_id,)),
        resumed_proposal,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first_turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
        first_version = _sse_events(first_turn)[1][1]["version"]
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_version, "proposal": authorized},
        )
        assert edited.status_code == 200
        authorized_version = edited.json()["version"]

        resumed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": authorized_version},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert agent.resume_publication["status"] == "erro"
    assert any(
        error["field"] == "itens.1.confirmacao_excepcional"
        for error in agent.resume_publication["field_errors"]
    )
    assert _sse_events(resumed)[-1][1]["status"] == "failed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == authorized_version
    assert [item["item_key"] for item in snapshot["proposal"]["itens"]] == ["agua-20l"]


def test_resume_rejects_duplicate_item_key_before_inheriting_exception_consent(client):
    created = _create(client)
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files={"files": ("base.pdf", _pdf_bytes("codigo oficial 123456"), "application/pdf")},
    ).json()
    source_id = uploaded["sources"][0]["source_id"]
    authorized = _official_basis_proposal(source_id, include=True, confirmed=True)
    duplicated = json.loads(json.dumps(authorized))
    duplicate_item = json.loads(json.dumps(authorized["itens"][0]))
    duplicate_item["numero"] = 2
    duplicated["itens"].append(duplicate_item)
    agent = _SequencedPublishingAgent(
        _price_proposal(source_ids=(source_id,)),
        duplicated,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first_turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
        first_version = _sse_events(first_turn)[1][1]["version"]
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_version, "proposal": authorized},
        )
        assert edited.status_code == 200

        resumed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": edited.json()["version"]},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert agent.resume_publication["status"] == "erro"
    assert agent.resume_publication["code"] == "invalid_proposal"
    assert {
        "field": "itens.1.item_key",
        "message": "item_key não pode se repetir",
    } in agent.resume_publication["field_errors"]
    assert _sse_events(resumed)[-1][1]["status"] == "failed"


@pytest.mark.parametrize("changed_field", ["codigo", "source_ref"])
def test_resume_does_not_inherit_exception_consent_when_official_basis_changes(
    client,
    changed_field,
):
    created = _create(client)
    uploaded = client.post(
        f"/api/entry-preparations/{created['preparation_id']}/files",
        headers={"X-Preparation-Token": created["token"]},
        files=[
            ("files", ("base-a.pdf", _pdf_bytes("codigo oficial 123456"), "application/pdf")),
            ("files", ("base-b.pdf", _pdf_bytes("outra base oficial"), "application/pdf")),
        ],
    ).json()
    first_source_id, second_source_id = [
        source["source_id"] for source in uploaded["sources"]
    ]
    authorized = _official_basis_proposal(first_source_id, include=True, confirmed=True)
    resumed_proposal = json.loads(json.dumps(authorized))
    if changed_field == "codigo":
        resumed_proposal["itens"][0]["base_oficial"]["codigo"] = "654321"
    else:
        resumed_proposal["itens"][0]["base_oficial"]["source_ref"] = second_source_id
    agent = _SequencedPublishingAgent(
        _price_proposal(source_ids=(first_source_id,)),
        resumed_proposal,
    )
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first_turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": uploaded["version"]},
        )
        first_version = _sse_events(first_turn)[1][1]["version"]
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": first_version, "proposal": authorized},
        )
        assert edited.status_code == 200
        authorized_version = edited.json()["version"]

        resumed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": authorized_version},
        )
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

    assert agent.resume_publication["status"] == "erro"
    assert any(
        error["field"] == "itens.0.confirmacao_excepcional"
        for error in agent.resume_publication["field_errors"]
    )
    assert _sse_events(resumed)[-1][1]["status"] == "failed"
    snapshot = client.get(
        f"/api/entry-preparations/{created['preparation_id']}",
        headers={"X-Preparation-Token": created["token"]},
    ).json()
    assert snapshot["version"] == authorized_version
    assert snapshot["proposal"]["itens"][0]["base_oficial"] == (
        authorized["itens"][0]["base_oficial"]
    )


def test_upload_invalidates_old_terms_until_human_revises_proposal_then_confirm_succeeds(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    decisions = CandidateDecisionService()
    confirmation = EntryConfirmationService(
        WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions),
        storage_root=tmp_path / "entry-references",
    )

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_confirmation_service] = lambda: confirmation
    app.dependency_overrides[get_initial_discovery_waker] = lambda: _RecordingDiscoveryWaker()
    app.dependency_overrides[get_entry_preparation_agent] = lambda: _PublishingAgent(
        _price_proposal()
    )
    client = TestClient(app)
    try:
        created = _create(client)
        turn = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": created["version"]},
        )
        proposal_version = next(
            payload["version"]
            for event, payload in _sse_events(turn)
            if event == "proposal"
        )
        uploaded = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/files",
            headers={"X-Preparation-Token": created["token"]},
            files={"files": ("complemento.pdf", _pdf_bytes("complemento tecnico"), "application/pdf")},
        )
        assert uploaded.status_code == 201
        upload_version = uploaded.json()["version"]

        rejected = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "upload-invalidates-174-00001",
            },
            json={"expected_version": upload_version, "escopo_pesquisa": "ampla"},
        )
        assert proposal_version < upload_version
        assert rejected.status_code == 409
        assert rejected.json()["detail"]["code"] == "stale_proposal"

        source_id = uploaded.json()["sources"][0]["source_id"]
        revised = _price_proposal(source_ids=(source_id,))
        revised["termos_busca"] = ["água mineral 20 litros revisada"]
        edited = client.put(
            f"/api/entry-preparations/{created['preparation_id']}/proposal",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": upload_version, "proposal": revised},
        )
        assert edited.status_code == 200

        confirmed = client.post(
            f"/api/entry-preparations/{created['preparation_id']}/confirm",
            headers={
                "X-Preparation-Token": created["token"],
                "Idempotency-Key": "upload-invalidates-174-00002",
            },
            json={
                "expected_version": edited.json()["version"],
                "escopo_pesquisa": "ampla",
            },
        )
        assert confirmed.status_code == 201
        with sessions() as db:
            plan = json.loads(db.query(EntryConfirmationReceipt).one().discovery_plan_json)
            assert plan["termos_busca"] == ["água mineral 20 litros revisada"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
        app.dependency_overrides.pop(get_initial_discovery_waker, None)
        app.dependency_overrides.pop(get_entry_confirmation_service, None)
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        app.dependency_overrides.pop(get_db, None)
        store.close()
        engine.dispose()


def test_delete_preparation_abandons_session_and_token_can_no_longer_read_it(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    client = TestClient(app)
    try:
        created = _create(client)
        denied = client.delete(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": "wrong-token"},
        )
        deleted = client.delete(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        )
        gone = client.get(
            f"/api/entry-preparations/{created['preparation_id']}",
            headers={"X-Preparation-Token": created["token"]},
        )

        assert denied.status_code == 403
        assert deleted.status_code == 204
        assert gone.status_code == 410
        assert gone.json()["detail"]["code"] == "preparation_expired"
    finally:
        app.dependency_overrides.pop(get_entry_preparation_store, None)
        store.close()


@pytest.mark.asyncio
async def test_delete_preparation_cancels_active_turn_before_cleaning_temporaries(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "entry-preparations")
    agent = _BlockingAgent()
    app.dependency_overrides[get_entry_preparation_store] = lambda: store
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        try:
            created = (
                await client.post(
                    "/api/entry-preparations",
                    json={
                        "modo_operacao": "pesquisa_precos",
                        "texto": "Aquisição de água mineral.",
                    },
                )
            ).json()
            preparation = store.get(created["preparation_id"], created["token"])
            root_dir = preparation.root_dir
            turn_task = asyncio.create_task(
                client.post(
                    f"/api/entry-preparations/{created['preparation_id']}/turns",
                    headers={"X-Preparation-Token": created["token"]},
                    json={"expected_version": created["version"]},
                )
            )
            await asyncio.wait_for(agent.started.wait(), timeout=2)

            deleted = await client.delete(
                f"/api/entry-preparations/{created['preparation_id']}",
                headers={"X-Preparation-Token": created["token"]},
            )

            assert deleted.status_code == 204
            await asyncio.wait_for(agent.cancelled.wait(), timeout=2)
            await asyncio.wait_for(
                asyncio.gather(turn_task, return_exceptions=True),
                timeout=2,
            )
            assert turn_task.done()
            assert not root_dir.exists()
        finally:
            app.dependency_overrides.pop(get_entry_preparation_agent, None)
            app.dependency_overrides.pop(get_entry_preparation_store, None)
            store.close()



def test_publication_exposes_authoritative_term_review_status(client):
    created = _create(client)
    original = _price_proposal()
    changed = json.loads(json.dumps(original))
    changed["itens"][0]["descricao"] = "Água mineral de 10 litros"
    agent = _SequencedPublishingAgent(original, changed)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": created["version"]})
        first_publication = next(payload for event, payload in _sse_events(first) if event == "proposal")
        assert first_publication["terms_need_review"] is False
        second = client.post(url + "/turns", headers=headers, json={"expected_version": first_publication["version"]})
        second_publication = next(payload for event, payload in _sse_events(second) if event == "proposal")
        assert second_publication["terms_need_review"] is True
        assert client.get(url, headers=headers).json()["terms_need_review"] is True
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)



def test_benchmark_without_items_can_supply_context_when_reinterpreting_as_prices(client):
    created = _create(client, mode="benchmarking")
    original = _benchmark_proposal()
    edited = {**original, "modo_operacao": "pesquisa_precos", "objeto": "Objeto humano"}
    final = {**_price_proposal(), "objeto": edited["objeto"]}

    class _ModeSwitchAgent(_SequencedPublishingAgent):
        async def run_resume(self, preparation, publish_proposal, *, message=""):
            self.received = json.loads(json.dumps(preparation.proposal))
            self.empty_publication = publish_proposal(edited)
            return await super().run_resume(preparation, publish_proposal, message=message)

    agent = _ModeSwitchAgent(original, final)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": created["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        switched = client.patch(url, headers=headers, json={"expected_version": version,
                                                            "modo_operacao": "pesquisa_precos"})
        assert switched.status_code == 200, switched.text
        uploaded = client.post(url + "/files", headers=headers,
                               files={"files": ("tr.pdf", _pdf_bytes("Objeto formal"), "application/pdf")})
        assert uploaded.status_code == 201, uploaded.text
        resumed = client.post(url + "/turns", headers=headers,
                              json={"expected_version": uploaded.json()["version"], "proposal": edited})
        assert resumed.status_code == 200, resumed.text
        assert agent.received["objeto"] == "Objeto humano"
        assert agent.received["itens"] == []
        assert agent.empty_publication["status"] == "erro"
        assert _sse_events(resumed)[-1][1]["status"] == "completed"
        assert client.get(url, headers=headers).json()["proposal"]["itens"] == final["itens"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


def test_reinterpretation_does_not_treat_carried_terms_as_reviewed_after_text_reset(client):
    created = _create(client)
    original = _price_proposal()
    carried = {**original, "objeto": "Objeto corrigido pelo usuário"}
    agent = _SequencedPublishingAgent(original, carried)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": created["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        reset = client.patch(url, headers=headers, json={"expected_version": version, "texto": "Nova necessidade"})
        assert reset.status_code == 200, reset.text
        assert reset.json()["proposal"] is None
        resumed = client.post(url + "/turns", headers=headers,
                              json={"expected_version": reset.json()["version"], "proposal": carried})
        assert _sse_events(resumed)[-1][1]["status"] == "completed"
        assert client.get(url, headers=headers).json()["terms_need_review"] is True
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)



@pytest.mark.parametrize("mode", ["pesquisa_precos", "benchmarking"])
@pytest.mark.parametrize("still_confirmed", [False, True])
def test_resume_cannot_revoke_human_exception_for_unchanged_official_basis(client, mode, still_confirmed):
    created = _create(client, mode=mode)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    uploaded = client.post(url + "/files", headers=headers,
                           files={"files": ("base.pdf", _pdf_bytes("SINAPI 123456"), "application/pdf")})
    source_id = uploaded.json()["sources"][0]["source_id"]
    authorized = _official_basis_proposal(source_id, include=True, confirmed=True)
    authorized["modo_operacao"] = mode
    initial = _official_basis_proposal(source_id, include=False, confirmed=False)
    initial["modo_operacao"] = mode
    revoked = json.loads(json.dumps(authorized))
    revoked["itens"][0].update(incluir_na_pesquisa=False, confirmacao_excepcional=still_confirmed)
    agent = _SequencedPublishingAgent(initial, revoked)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": uploaded.json()["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        edited = client.put(url + "/proposal", headers=headers,
                            json={"expected_version": version, "proposal": authorized,
                                  "termos_busca_revisados": True})
        assert edited.status_code == 200, edited.text
        resumed = client.post(url + "/turns", headers=headers,
                              json={"expected_version": edited.json()["version"]})
        assert agent.resume_publication["status"] == "erro"
        assert _sse_events(resumed)[-1][1]["status"] == "failed"
        current = client.get(url, headers=headers).json()
        assert current["proposal"]["itens"][0]["confirmacao_excepcional"] is True
        assert current["proposal"]["itens"][0]["incluir_na_pesquisa"] is True
        # Explicit human deactivation remains available.
        revoked["itens"][0]["confirmacao_excepcional"] = False
        deactivated = client.put(url + "/proposal", headers=headers,
                                 json={"expected_version": current["version"], "proposal": revoked,
                                       "termos_busca_revisados": True})
        assert deactivated.status_code == 200, deactivated.text
        assert deactivated.json()["proposal"]["itens"][0]["confirmacao_excepcional"] is False
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


def test_resume_can_correct_official_basis_without_reusing_prior_authorization(client):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    uploaded = client.post(url + "/files", headers=headers,
                           files={"files": ("base.pdf", _pdf_bytes("SINAPI 123456 / 654321"), "application/pdf")})
    source_id = uploaded.json()["sources"][0]["source_id"]
    authorized = _official_basis_proposal(source_id, include=True, confirmed=True)
    corrected = _official_basis_proposal(source_id, include=False, confirmed=False)
    corrected["itens"][0]["base_oficial"]["codigo"] = "654321"
    agent = _SequencedPublishingAgent(_price_proposal(source_ids=(source_id,)), corrected)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": uploaded.json()["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        edited = client.put(url + "/proposal", headers=headers,
                            json={"expected_version": version, "proposal": authorized})
        assert edited.status_code == 200, edited.text
        resumed = client.post(url + "/turns", headers=headers,
                              json={"expected_version": edited.json()["version"]})
        assert _sse_events(resumed)[-1][1]["status"] == "completed"
        item = client.get(url, headers=headers).json()["proposal"]["itens"][0]
        assert item["base_oficial"]["codigo"] == "654321"
        assert item["confirmacao_excepcional"] is False
        assert item["incluir_na_pesquisa"] is False
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

@pytest.mark.parametrize("mode", ["pesquisa_precos", "benchmarking"])
@pytest.mark.parametrize("authorized", [False, True])
@pytest.mark.parametrize("keep_active", [False, True])
def test_resume_cannot_drop_official_basis_and_bypass_participation_review(client, mode, authorized, keep_active):
    created = _create(client, mode=mode)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    uploaded = client.post(url + "/files", headers=headers,
                           files={"files": ("base.pdf", _pdf_bytes("SINAPI 123456"), "application/pdf")})
    source_id = uploaded.json()["sources"][0]["source_id"]
    initial = _official_basis_proposal(source_id, include=False, confirmed=False)
    initial["modo_operacao"] = mode
    reviewed = _official_basis_proposal(source_id, include=authorized, confirmed=authorized)
    reviewed["modo_operacao"] = mode
    corrected = json.loads(json.dumps(reviewed))
    corrected["itens"][0].update(base_oficial=None, confirmacao_excepcional=False,
                                  incluir_na_pesquisa=keep_active)
    agent = _SequencedPublishingAgent(initial, corrected)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": uploaded.json()["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        edited = client.put(url + "/proposal", headers=headers,
                            json={"expected_version": version, "proposal": reviewed, "termos_busca_revisados": True})
        assert edited.status_code == 200, edited.text
        resumed = client.post(url + "/turns", headers=headers, json={"expected_version": edited.json()["version"]})
        current = client.get(url, headers=headers).json()["proposal"]["itens"][0]
        # Dropping the basis even on an inactive row loses protection on the
        # next turn. Only an explicit human review may remove it.
        assert _sse_events(resumed)[-1][1]["status"] == "failed"
        assert any(error["field"] == "itens.0.base_oficial" for error in agent.resume_publication["field_errors"])
        assert current["base_oficial"] == reviewed["itens"][0]["base_oficial"]
        assert current["confirmacao_excepcional"] is authorized
        assert current["incluir_na_pesquisa"] is authorized
        if not keep_active:
            # A later reinterpretation cannot exploit the rejected withdrawal.
            agent.resumed_proposal = json.loads(json.dumps(corrected))
            agent.resumed_proposal["itens"][0]["incluir_na_pesquisa"] = True
            latest = client.get(url, headers=headers).json()
            retried = client.post(url + "/turns", headers=headers, json={"expected_version": latest["version"]})
            assert _sse_events(retried)[-1][1]["status"] == "failed"
            # The same correction is permitted when explicitly saved by a human.
            human = client.put(url + "/proposal", headers=headers, json={
                "expected_version": latest["version"], "proposal": corrected, "termos_busca_revisados": True,
            })
            assert human.status_code == 200, human.text
            assert human.json()["proposal"]["itens"][0]["base_oficial"] is None
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)

@pytest.mark.parametrize("operation", ["agent", "manual"])
def test_reordering_same_search_terms_does_not_review_a_changed_basis(client, operation):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    original = _price_proposal()
    original["termos_busca"] = ["água mineral", "garrafão de água"]
    changed = json.loads(json.dumps(original))
    changed.update(objeto="Aquisição de outros materiais", termos_busca=["Garrafão  de água", "ÁGUA MINERAL"])
    agent = _SequencedPublishingAgent(original, changed)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        first = client.post(url + "/turns", headers=headers, json={"expected_version": created["version"]})
        version = next(payload["version"] for event, payload in _sse_events(first) if event == "proposal")
        if operation == "agent":
            resumed = client.post(url + "/turns", headers=headers, json={"expected_version": version})
            assert _sse_events(resumed)[-1][1]["status"] == "completed"
            snapshot = client.get(url, headers=headers).json()
            assert snapshot["terms_need_review"] is True
            # The order itself is preserved for discovery; only review equality is unordered.
            assert snapshot["proposal"]["termos_busca"] == changed["termos_busca"]
            version = snapshot["version"]
        else:
            rejected = client.put(url + "/proposal", headers=headers,
                                  json={"expected_version": version, "proposal": changed})
            assert rejected.status_code == 422
            assert rejected.json()["detail"]["code"] == "stale_search_terms"
        accepted = client.put(url + "/proposal", headers=headers,
                              json={"expected_version": version, "proposal": changed,
                                    "termos_busca_revisados": True})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["terms_need_review"] is False
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


@pytest.mark.parametrize("mode", ["pesquisa_precos", "benchmarking"])
def test_resume_cannot_replace_protected_item_identity(client, mode):
    created = _create(client, mode=mode)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    uploaded = client.post(url + "/files", headers=headers, files={
        "files": ("base.pdf", _pdf_bytes("SINAPI 123456"), "application/pdf"),
    }).json()
    source_id = uploaded["sources"][0]["source_id"]
    initial = _official_basis_proposal(source_id, include=False, confirmed=False)
    initial["modo_operacao"] = mode
    replacement = json.loads(json.dumps(initial))
    replacement["itens"][0].update(item_key="new-key", base_oficial=None, incluir_na_pesquisa=True)
    agent = _SequencedPublishingAgent(initial, replacement)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        events = _sse_events(client.post(url + "/turns", headers=headers, json={"expected_version": uploaded["version"]}))
        version = next(data["version"] for name, data in events if name == "proposal")
        resumed = client.post(url + "/turns", headers=headers, json={"expected_version": version})
        assert _sse_events(resumed)[-1][1]["status"] == "failed"
        current = client.get(url, headers=headers).json()["proposal"]["itens"][0]
        assert current["item_key"] == initial["itens"][0]["item_key"]
        assert current["base_oficial"] == initial["itens"][0]["base_oficial"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
