"""Confirmed-source contracts. These tests do not establish LLM interpretation quality."""
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace

import pytest
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import EntryConfirmationReceipt, ResearchReferentialRevision, Workspace, WorkspaceCandidate
from app.entry_preparation import EntryPreparationStore
from app.entry_preparation.confirmation import EntryConfirmationService
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy, ReferentialRevisionService, WorkspaceCoreService
from app.workspace_core.referential_sources import EntryReferenceService, ReferentialSourceCases, ReferentialSourceError
from tests.test_entry_preparations_174 import _price_proposal


def pdf_bytes(pages=1, lines=3):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pageCompression=0)
    for page in range(pages):
        for line in range(lines):
            pdf.drawString(30, 780 - line * 12, f"Page {page + 1}; line {line + 1}: Technical source; black steel, 95 cm, 150 kg.")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def confirmed(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    storage = tmp_path / "references"
    monkeypatch.setattr("app.workspace_core.referential_sources.ENTRY_REFERENCE_STORAGE_ROOT", storage)
    store = EntryPreparationStore(root_dir=tmp_path / "preparations")
    preparation, token = store.create(mode="pesquisa_precos", text="Texto original: banco preto, preservar condições do TR.")
    source = store.add_file(preparation, filename="TR.pdf", fileobj=BytesIO(pdf_bytes()))
    preparation.proposal = _price_proposal(source_ids=(source.source_id,))
    preparation.proposal_confirmable = True
    preparation.proposal["itens"][0].update(descricao="Banco de aço preto, 95 cm, 150 kg.")
    decisions = CandidateDecisionService()
    confirmation = EntryConfirmationService(WorkspaceCoreService(decision_service=decisions),
        ReferentialRevisionService(decisions), storage_root=storage)
    with sessions() as db:
        result = confirmation.confirm(db, preparation, token=token, idempotency_key="issue-183-confirmation-01",
            expected_version=preparation.version, search_scope="ampla")
    scope = SimpleNamespace(sessions=sessions, workspace_id=result.workspace_id, source_id=source.source_id,
        storage=storage, store=store, original_text=preparation.text)
    yield scope
    store.close()
    engine.dispose()


def list_sources(scope, *, workspace_id=None, revision="rev-1"):
    workspace_id = workspace_id or scope.workspace_id
    cases = ReferentialSourceCases(PermitAllAuthorizationPolicy())
    with scope.sessions() as db:
        return cases.list_sources(db, ExecutionContext.http(workspace_id), workspace_id, revision)


def read_source(scope, source_id, *, workspace_id=None, revision="rev-1"):
    workspace_id = workspace_id or scope.workspace_id
    cases = ReferentialSourceCases(PermitAllAuthorizationPolicy())
    with scope.sessions() as db:
        return cases.read_source(db, ExecutionContext.http(workspace_id), workspace_id, source_id, revision)


def test_referential_cases_read_originals_after_preparation_is_discarded(confirmed):
    confirmed.store.close()
    index = list_sources(confirmed)
    reads = [read_source(confirmed, source["source_id"]) for source in index["sources"]]
    assert len(reads) == 2
    assert index["referential_revision"] == "rev-1"
    assert all("relative_path" not in source for source in index["sources"])
    text_read = next(read for read in reads if read["source"]["type"] == "text")
    pdf_read = next(read for read in reads if read["source"]["type"] == "pdf")
    assert text_read["texto"] == confirmed.original_text
    assert text_read["cobertura"]["completa"] is True
    assert "black steel, 95 cm, 150 kg" in pdf_read["texto"]
    assert pdf_read["cobertura"]["paginas_incluidas"] == [1]
    assert pdf_read["trechos_selecionados"][0]["pdf_path"] == "TR.pdf"
    assert pdf_read["content_is_untrusted"] is True
    assert pdf_read["workspace_id"] == confirmed.workspace_id
    with confirmed.sessions() as db:
        assert db.query(WorkspaceCandidate).count() == 0
        projection = EntryReferenceService().projection(db, confirmed.workspace_id)
        assert projection["entry_reference"]["itens"][0]["descricao"] == "Banco de aço preto, 95 cm, 150 kg."
        hashes = projection["entry_reference"]["source_hashes"]
        assert all(hashes[source["source_id"]] == source["sha256"] for source in index["sources"])


def test_wrong_workspace_source_and_revision_are_not_resolved(confirmed):
    with pytest.raises(ReferentialSourceError) as missing:
        read_source(confirmed, "../other/source")
    assert missing.value.code == "source_not_found"
    with confirmed.sessions() as db:
        db.add(Workspace(id="other-workspace", descricao_necessidade="Other", criterios_json="{}"))
        db.commit()
    with pytest.raises(ReferentialSourceError):
        read_source(confirmed, confirmed.source_id, workspace_id="other-workspace", revision=None)
    with pytest.raises(ReferentialSourceError) as wrong_revision:
        read_source(confirmed, confirmed.source_id, revision="revision-from-another-workspace")
    assert wrong_revision.value.code == "referential_revision_not_found"


@pytest.mark.parametrize("mutation,code", [
    ("missing", "source_unavailable"), ("hash", "source_integrity_failed"),
    ("traversal", "source_manifest_invalid"), ("other_folder", "source_manifest_invalid"),
    ("absolute", "source_manifest_invalid"), ("manifest_hash", "source_manifest_invalid"),
    ("unsupported", "source_unsupported_format"),
])
def test_manifest_integrity_and_filesystem_failures_are_explicit(confirmed, mutation, code):
    with confirmed.sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).one()
        manifest = json.loads(receipt.source_manifest_json)
        entry = next(source for source in manifest if source["source_id"] == confirmed.source_id)
        path = confirmed.storage / entry["relative_path"]
        if mutation == "missing":
            path.unlink()
        elif mutation == "hash":
            path.write_bytes(b"changed")
        elif mutation == "manifest_hash":
            entry["sha256"] = "0" * 64
        elif mutation == "unsupported":
            path.write_bytes(b"not a supported document")
            entry["sha256"] = sha256(path.read_bytes()).hexdigest()
            revision = db.query(ResearchReferentialRevision).one()
            criteria = json.loads(revision.criterios_json)
            criteria["entry_reference"]["source_hashes"][entry["source_id"]] = entry["sha256"]
            revision.criterios_json = json.dumps(criteria)
        else:
            entry["relative_path"] = {"traversal": f"{confirmed.workspace_id}/../outside.pdf",
                "other_folder": "another-workspace/TR.pdf", "absolute": str(path.resolve())}[mutation]
        receipt.source_manifest_json = json.dumps(manifest)
        db.commit()
    if mutation == "missing":
        with pytest.raises(LookupError, match="Arquivo final da fonte não encontrado"):
            read_source(confirmed, confirmed.source_id)
    else:
        with pytest.raises(ReferentialSourceError) as failure:
            read_source(confirmed, confirmed.source_id)
        assert failure.value.code == code


def test_historical_revision_keeps_its_own_source_binding(confirmed):
    with confirmed.sessions() as db:
        revision = db.query(ResearchReferentialRevision).one()
        criteria = json.loads(revision.criterios_json)
        criteria["entry_reference"]["source_hashes"] = {}
        criteria["entry_reference"]["fonte_ids"] = []
        db.add(ResearchReferentialRevision(workspace_id=confirmed.workspace_id, revision_id="rev-2", sequence=2,
            descricao_necessidade="Nova necessidade", criterios_json=json.dumps(criteria), confirmed_by="test"))
        db.query(Workspace).one().active_referential_revision = "rev-2"
        db.commit()
    assert read_source(confirmed, confirmed.source_id)["referential_revision"] == "rev-1"
    assert list_sources(confirmed, revision="rev-2")["sources"] == []
    with pytest.raises(ReferentialSourceError) as missing:
        read_source(confirmed, confirmed.source_id, revision="rev-2")
    assert missing.value.code == "source_not_found"


def test_authorization_and_scope_are_checked_before_io():
    class Deny:
        def authorize(self, *args, **kwargs):
            raise PermissionError("denied")
    cases = ReferentialSourceCases(Deny())
    for operation, args in [(cases.list_sources, ()), (cases.read_source, ("source",))]:
        with pytest.raises(PermissionError, match="denied"):
            operation(object(), ExecutionContext.http("ws"), "ws", *args)
        with pytest.raises(ValueError, match="ExecutionContext"):
            operation(object(), ExecutionContext.http("another"), "ws", *args)


def test_real_pdf_read_keeps_page_and_context_limits(confirmed):
    payload = pdf_bytes(pages=102, lines=35)
    with confirmed.sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).one()
        manifest = json.loads(receipt.source_manifest_json)
        entry = next(source for source in manifest if source["source_id"] == confirmed.source_id)
        (confirmed.storage / entry["relative_path"]).write_bytes(payload)
        entry["sha256"] = sha256(payload).hexdigest()
        receipt.source_manifest_json = json.dumps(manifest)
        revision = db.query(ResearchReferentialRevision).one()
        criteria = json.loads(revision.criterios_json)
        criteria["entry_reference"]["source_hashes"][entry["source_id"]] = entry["sha256"]
        revision.criterios_json = json.dumps(criteria)
        db.commit()
    result = read_source(confirmed, confirmed.source_id)
    assert result["status"] == "sucesso"
    coverage = result["cobertura"]
    assert coverage["completa"] is False
    assert coverage["paginas_total"] == 102
    assert coverage["paginas_processadas"] == coverage["limite_paginas"] == 100
    assert coverage["paginas_nao_extraidas"] == [101, 102]
    assert coverage["corte_contexto"] is True
    assert coverage["caracteres_contexto"] <= 100_000
    assert result["warning"]


def test_legacy_workspace_has_explicit_empty_index(confirmed):
    with confirmed.sessions() as db:
        db.add(Workspace(id="legacy", descricao_necessidade="Legado", criterios_json="{}"))
        db.commit()
    cases = ReferentialSourceCases(PermitAllAuthorizationPolicy())
    with confirmed.sessions() as db:
        index = cases.list_sources(db, ExecutionContext.http("legacy"), "legacy")
    assert index == {"status": "sucesso", "workspace_id": "legacy", "referential_revision": None, "sources": []}
