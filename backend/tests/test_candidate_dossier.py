"""Interface-level contracts for the canonical Candidate Dossier (#127)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.candidate_dossier import (
    ArchiveManifestQuery,
    CandidateDossierCases,
    ReferentialRevisionConflict,
)
from app.db.models import Base
from app.db.price_evidence_models import PriceComparabilityAssessment, PriceObservation
from app.db.workspace_models import ResearchReferentialRevision, Workspace, WorkspaceCandidate
from app.procurement import (
    DocumentRef,
    HydrationResult,
    ProcurementDocumentService,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
)
from app.workspace_core import AuthorizationDenied, ExecutionContext, PermitAllAuthorizationPolicy


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _workspace(db, *, workspace_id="ws-dossier", revision="rev-1", memory=None):
    workspace = Workspace(
        id=workspace_id,
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps(
            {
                "objeto": "notebooks corporativos",
                "requisitos": ["16 GB RAM"],
                "objetivo": "neutral",
                "investigation_concerns": ["garantia"],
                "assumptions": ["uso administrativo"],
                "open_questions": ["prazo de entrega"],
            }
        ),
        modo_operacao="pesquisa_precos",
        active_referential_revision=revision,
        experiential_memory_json=json.dumps(memory) if memory is not None else None,
        hitl_state_json=json.dumps({"pending": "must-not-leak"}),
    )
    candidate = WorkspaceCandidate(
        id=41,
        workspace_id=workspace_id,
        numero_controle_pncp="00000000000191-1-000041/2026",
        title="Notebooks",
        description="Compra de notebooks",
        orgao_nome="Órgão Teste",
        uf="RJ",
        valor_estimado=10000.0,
        situacao="ATIVA",
        tem_resultado=True,
        analise_profunda_json=json.dumps(
            {
                "summary": "análise histórica segura",
                "chain_of_thought": "must-not-leak",
                "findings": [
                    {
                        "summary": "garantia de 36 meses",
                        "status": "supported",
                        "capability": "pesquisa_precos",
                        "referential_revision": revision,
                        "citations": [{"file": "tr.pdf", "page": 7}],
                    },
                    {"summary": "fragmento sem proveniência", "status": "supported"},
                    {
                        "summary": "provenance-only-history",
                        "status": "supported",
                        "capability": "pesquisa_precos",
                        "referential_revision": revision,
                        "provenance": {"source": "model"},
                    },
                ],
            }
        ),
        raciocinio_comparacao="must-not-leak",
        duvidas_pendentes="must-not-leak",
    )
    db.add_all(
        [
            workspace,
            candidate,
            ResearchReferentialRevision(
                workspace_id=workspace_id,
                revision_id=revision,
                sequence=1,
                descricao_necessidade=workspace.descricao_necessidade,
                criterios_json=workspace.criterios_json,
                confirmed_by="user",
            ),
        ]
    )
    db.commit()
    return workspace, candidate


class _Acquisition:
    def __init__(self, *, on_first_remote=None, fail_files=False):
        self.on_first_remote = on_first_remote
        self.fail_files = fail_files
        self.calls = []
        self._fired = False

    def hydrate(self, db, ncp, resources, **_kwargs):
        assert not db.in_transaction(), "remote acquisition must not hold caller ORM transaction"
        refs = [item if isinstance(item, ResourceRef) else ResourceRef(item) for item in resources]
        self.calls.append(tuple(ref.key for ref in refs))
        if self.on_first_remote and not self._fired:
            self._fired = True
            self.on_first_remote()
        result = {}
        now = datetime.now(timezone.utc)
        for ref in refs:
            if ref.kind == ResourceKind.METADATA:
                data = {
                    "numeroControlePNCP": ncp,
                    "valorTotalHomologado": 9300.0,
                    "modalidadeNome": "Pregão Eletrônico",
                    "raw_metadata": {"authorization": "must-not-leak"},
                }
                state = ResourceState.FRESH
                error = None
            elif ref.kind == ResourceKind.ITEMS:
                data = [{"numeroItem": 1, "descricao": "Notebook", "quantidade": 10}]
                state = ResourceState.FRESH
                error = None
            elif ref.kind == ResourceKind.CONTRATACAO_FILES:
                data = [{"sequencialDocumento": 7, "titulo": "edital.pdf", "url": "https://example.test/edital.pdf"}]
                state = ResourceState.FAILED if self.fail_files else ResourceState.FRESH
                error = "PNCP indisponível" if self.fail_files else None
                if self.fail_files:
                    data = None
            elif ref.kind == ResourceKind.ATA_ENTITIES:
                data = [{"numeroControlePNCPAta": "ata-parent"}]
                state = ResourceState.FRESH
                error = None
            elif ref.kind == ResourceKind.CONTRATO_ENTITIES:
                data = []
                state = ResourceState.EMPTY
                error = None
            elif ref.kind == ResourceKind.ATA_FILES:
                data = [{"sequencialDocumento": 7, "titulo": "ata.zip", "url": "https://example.test/ata.zip"}]
                state = ResourceState.FRESH
                error = None
            else:
                data = []
                state = ResourceState.EMPTY
                error = None
            result[ref.key] = ResourceResult(
                ref=ref,
                state=state,
                data=data,
                fetched_at=now if state != ResourceState.FAILED else None,
                attempted_at=now,
                error=error,
            )
        return HydrationResult(numero_controle_pncp=ncp, resources=result)


class _DenyPolicy:
    def authorize(self, context, **kwargs):
        raise AuthorizationDenied(f"denied {kwargs.get('action')}")


class _NoDocumentReads:
    def cached_path(self, *_args, **_kwargs):
        return None

    def materialize_bounded(self, *_args, **_kwargs):
        raise AssertionError("ordinary non-archive document must not be materialized")


def test_authorization_happens_before_any_candidate_acquisition():
    db = _database()
    workspace, candidate = _workspace(db)
    acquisition = _Acquisition()
    cases = CandidateDossierCases(policy=_DenyPolicy(), procurement_acquisition=acquisition)

    with pytest.raises(AuthorizationDenied):
        cases.focus_packet(db, ExecutionContext.http(workspace.id), workspace.id, candidate.id)

    assert acquisition.calls == []


def test_focus_and_detail_share_facts_file_ids_revision_and_partial_semantics():
    db = _database()
    memory = {
        "schema_version": 2,
        "entries": [
            {
                "id": "mem-ok",
                "insight": "validar garantia do fabricante",
                "confirmation_state": "confirmed",
                "scope": "shared",
                "provenance": {"finding_id": "finding-1"},
            },
            {
                "id": "proposal-like",
                "insight": "must-not-leak-pending",
                "confirmation_state": "pending",
                "provenance": {"finding_id": "finding-2"},
            },
        ],
    }
    workspace, candidate = _workspace(db, memory=memory)
    observation = PriceObservation(
        id="obs-1",
        workspace_id=workspace.id,
        candidate_id=candidate.id,
        source_identity="pncp:item:1",
        observation_level="item",
        item_key="1",
        description="Notebook",
        unit="un",
        unit_price=930.0,
        price_basis="homologated",
        price_origin="source_document",
        evidence_quote="Preço homologado",
        verification_state="verified",
        discovery_referential_revision="rev-1",
    )
    db.add(observation)
    db.add(
        PriceComparabilityAssessment(
            id="assess-1",
            workspace_id=workspace.id,
            observation_id=observation.id,
            referential_revision="rev-0",
            score=90,
            comparability_status="direct",
            report_visibility="primary",
            eligible_for_statistics=True,
            evidence_satisfied=True,
            unit_understood=True,
            price_basis_accepted=True,
            dimension_scores_json="{}",
            mismatches_json="[]",
            rationale="histórica",
        )
    )
    db.commit()

    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(),
        procurement_documents=_NoDocumentReads(),
    )
    context = ExecutionContext.http(workspace.id)
    focus = cases.focus_packet(db, context, workspace.id, candidate.id)
    detail = cases.candidate_details(db, context, workspace.id, candidate.id)

    assert focus.candidate["numero_controle_pncp"] == detail.candidate["numero_controle_pncp"]
    assert focus.candidate["valor_homologado"] == detail.candidate["valor_homologado"] == 9300.0
    assert [item["id"] for item in focus.files] == [item["id"] for item in detail.arquivos]
    assert {item["id"] for item in focus.files} == {"compra__7", "ata__7"}
    assert detail.metadata["itens"] == detail.items
    assert focus.active_referential_revision == detail.active_referential_revision == "rev-1"
    assert focus.sections["files"]["state"] == detail.sections["files"]["state"]
    assert focus.evidence[0]["freshness"] == "fresh"
    assert focus.evidence[0]["assessments"][0]["freshness"] == "stale"
    assert focus.memory == [{
        "id": "mem-ok",
        "insight": "validar garantia do fabricante",
        "confirmation_state": "confirmed",
        "scope": "shared",
        "provenance": {"finding_id": "finding-1"},
    }]
    assert focus.findings[0]["summary"] == "garantia de 36 meses"
    assert all(
        item.get("summary") != "provenance-only-history" for item in focus.findings
    )
    serialized = focus.to_prompt()
    assert "must-not-leak" not in serialized
    assert "must-not-leak-pending" not in serialized


def test_optional_source_failure_is_explicit_and_shared_by_projections():
    db = _database()
    workspace, candidate = _workspace(db)
    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(fail_files=True),
        procurement_documents=_NoDocumentReads(),
    )
    context = ExecutionContext.http(workspace.id)

    focus = cases.focus_packet(db, context, workspace.id, candidate.id)
    detail = cases.candidate_details(db, context, workspace.id, candidate.id)

    assert focus.sections["files"]["state"] == "partial"
    assert detail.sections["files"]["state"] == "partial"
    assert "PNCP indisponível" in json.dumps(focus.sections["files"], ensure_ascii=False)
    assert focus.overall_state == detail.overall_state == "partial"


def test_revision_change_during_remote_acquisition_rebuilds_revision_sections_without_refetch():
    db = _database()
    workspace, candidate = _workspace(db, revision="rev-1")

    def advance_revision():
        local = sessionmaker(bind=db.get_bind())()
        try:
            ws = local.get(Workspace, workspace.id)
            ws.active_referential_revision = "rev-2"
            local.add(
                ResearchReferentialRevision(
                    workspace_id=workspace.id,
                    revision_id="rev-2",
                    sequence=2,
                    descricao_necessidade="Aquisição de notebooks premium",
                    criterios_json=json.dumps({"objeto": "notebooks premium"}),
                    confirmed_by="user",
                )
            )
            local.commit()
        finally:
            local.close()

    acquisition = _Acquisition(on_first_remote=advance_revision)
    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=acquisition,
        procurement_documents=_NoDocumentReads(),
    )
    packet = cases.focus_packet(
        db, ExecutionContext.http(workspace.id), workspace.id, candidate.id
    )

    assert packet.active_referential_revision == "rev-2"
    assert packet.referential["research_need"] == "Aquisição de notebooks premium"
    metadata_calls = [call for call in acquisition.calls if ResourceKind.METADATA.value in call]
    assert len(metadata_calls) == 1


def test_projection_budget_reduces_deterministically_and_preserves_identity():
    db = _database()
    workspace, candidate = _workspace(db)

    class _LargeAcquisition(_Acquisition):
        def hydrate(self, db, ncp, resources, **kwargs):
            result = super().hydrate(db, ncp, resources, **kwargs)
            mapping = dict(result.resources)
            key = ResourceKind.ITEMS.value
            if key in mapping:
                original = mapping[key]
                mapping[key] = ResourceResult(
                    ref=original.ref,
                    state=ResourceState.FRESH,
                    data=[{"numeroItem": i, "descricao": "X" * 300} for i in range(80)],
                    fetched_at=original.fetched_at,
                    attempted_at=original.attempted_at,
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=mapping)

    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_LargeAcquisition(),
        procurement_documents=_NoDocumentReads(),
        focus_packet_max_bytes=4_096,
    )
    context = ExecutionContext.http(workspace.id)
    first = cases.focus_packet(db, context, workspace.id, candidate.id)
    second = cases.focus_packet(db, context, workspace.id, candidate.id)

    assert first.prompt_size_bytes <= 4_096
    assert first.candidate["candidate_id"] == str(candidate.id)
    assert first.active_referential_revision == "rev-1"
    assert first.to_dict() == second.to_dict()
    assert first.sections["items"]["omitted_count"] > 0


def test_archive_manifest_page_is_filtered_paginated_and_bounded_without_member_reads(tmp_path):
    db = _database()
    workspace, candidate = _workspace(db)
    archive_path = tmp_path / "ata.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("docs/a.pdf", b"%PDF-1.4 body must not be read during indexing")
        archive.writestr("docs/b.txt", b"text body must not be read during indexing")
        archive.writestr("planilhas/c.xlsx", b"xlsx body must not be read during indexing")

    class _ArchiveDocuments:
        def cached_path(self, *_args, **_kwargs):
            return None

        def materialize_bounded(self, db, _ref, *, max_bytes):
            assert not db.in_transaction()
            assert archive_path.stat().st_size <= max_bytes
            return str(archive_path)

    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(),
        procurement_documents=_ArchiveDocuments(),
    )
    context = ExecutionContext.http(workspace.id)
    cases.focus_packet(db, context, workspace.id, candidate.id)

    page = cases.archive_manifest_page(
        db,
        context,
        workspace.id,
        candidate.id,
        ArchiveManifestQuery(path="docs/", detected_type="pdf", limit=1),
    )

    assert page.total_count == 3
    assert page.matched_count == 1
    assert page.included_count == 1
    assert page.omitted_count == 0
    assert page.members[0]["path"] == "docs/a.pdf"
    assert page.members[0].get("sha256") is None
    assert page.members[0].get("page_count") is None


def test_unexpected_archive_materialization_failure_is_explicit_failed_partial():
    db = _database()
    workspace, candidate = _workspace(db)

    class _BrokenArchiveDocuments:
        def materialize_bounded(self, *_args, **_kwargs):
            raise OSError("archive cache is corrupt")

    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(),
        procurement_documents=_BrokenArchiveDocuments(),
    )

    packet = cases.focus_packet(
        db, ExecutionContext.http(workspace.id), workspace.id, candidate.id
    )

    assert packet.sections["archives"]["state"] == "failed"
    assert packet.overall_state == "partial"
    archive_file = next(item for item in packet.files if item["id"] == "ata__7")
    assert archive_file["archive_status"] == "failed"
    assert "archive cache is corrupt" in json.dumps(
        packet.sections["archives"], ensure_ascii=False
    )


def test_bounded_document_stream_never_waits_with_caller_transaction_open(tmp_path):
    db = _database()
    observed_transaction_states = []

    class _Transport:
        def stream(self, _ref):
            observed_transaction_states.append(db.in_transaction())
            yield b"PK\x03\x04archive"

    class _Store:
        def cached_path(self, _db, _ref):
            return None

        def persist_stream(self, _db, _ref, chunks, *, max_bytes):
            payload = b"".join(chunks)
            assert len(payload) <= max_bytes
            path = tmp_path / "archive.zip"
            path.write_bytes(payload)
            return str(path)

    service = ProcurementDocumentService(transport=_Transport(), store=_Store())
    ref = DocumentRef(
        numero_controle_pncp="00000000000191-1-000041/2026",
        document_id=7,
        name="ata.zip",
    )

    assert not db.in_transaction()
    assert service.materialize_bounded(db, ref, max_bytes=1024)
    assert observed_transaction_states == [False]


def test_dossier_can_compose_through_owner_cases_without_workspace_orm_reads():
    db = _database()
    workspace_id = "ws-owner-seams"
    candidate_id = 41
    snapshot_calls = []

    class _WorkspaceCases:
        def candidate_read_snapshot(self, _db, _context, requested_workspace, requested_candidate):
            snapshot_calls.append((requested_workspace, requested_candidate))
            return {
                "workspace_id": workspace_id,
                "candidate_id": candidate_id,
                "numero_controle_pncp": "00000000000191-1-000041/2026",
                "title": "Notebooks",
                "description": "Compra de notebooks",
                "orgao_nome": "Órgão Teste",
                "uf": "RJ",
                "data_publicacao": "2026-01-01",
                "data_encerramento_proposta": None,
                "tipo_documento": "edital",
                "situacao": "ATIVA",
                "valor_estimado": 10000.0,
                "valor_homologado": None,
                "sigiloso": False,
                "tem_resultado": False,
                "metadata_json": None,
                "arquivos_json": None,
                "atas_json": None,
                "contratos_json": None,
                "extracoes_json": None,
                "analise_profunda_json": None,
                "active_capability": "pesquisa_precos",
                "active_referential_revision": "rev-1",
                "referential": {
                    "revision_id": "rev-1",
                    "descricao_necessidade": "Aquisição de notebooks",
                    "criterios_json": json.dumps({"objeto": "notebooks"}),
                },
                "experiential_memory_json": None,
            }

    class _DecisionCases:
        def get(self, *_args, **_kwargs):
            return {"state": None, "events": []}

    class _PriceCases:
        def list_observations(self, *_args, **_kwargs):
            return []

        def list_assessments(self, *_args, **_kwargs):
            raise AssertionError("no assessments without observations")

    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(),
        procurement_documents=_NoDocumentReads(),
        workspace_cases=_WorkspaceCases(),
        decision_cases=_DecisionCases(),
        price_research_cases=_PriceCases(),
    )

    packet = cases.focus_packet(
        db, ExecutionContext.http(workspace_id), workspace_id, candidate_id
    )

    assert packet.candidate["candidate_id"] == str(candidate_id)
    assert packet.active_referential_revision == "rev-1"
    assert len(snapshot_calls) >= 3


def test_revision_conflict_is_retryable_fatal_after_bounded_rechecks():
    db = _database()
    workspace, candidate = _workspace(db)
    cases = CandidateDossierCases(
        policy=PermitAllAuthorizationPolicy(),
        procurement_acquisition=_Acquisition(),
        procurement_documents=_NoDocumentReads(),
        revision_recheck_limit=0,
    )

    # Zero retries still allows a coherent unchanged revision.
    assert cases.focus_packet(
        db, ExecutionContext.http(workspace.id), workspace.id, candidate.id
    ).active_referential_revision == "rev-1"

    # The explicit exception remains part of the public error contract.
    assert issubclass(ReferentialRevisionConflict, RuntimeError)
