from app.workspace_core import WorkspaceCoreService
"""Integration seams for the additive workspace intelligence projections."""

import json
import os
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite://")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.db.price_evidence_models import PriceComparabilityAssessment, PriceObservation
from app.services.price_evidence_service import PriceEvidenceService
from app.services.workspace_context_service import WorkspaceContextService
from app.services.candidate_decision_service import CandidateDecisionService
from app.domain.agent_contract import AgentInputContext
from app.services.maestro_agent import MaestroAgentService
from app.api.workspace_endpoints import WorkspaceChatRequest, _workspace_turn_context
from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


class _NoopProcurement:
    def hydrate(self, _db, ncp, _resources, **_kwargs):
        return HydrationResult(numero_controle_pncp=ncp, resources={})


class _ProcurementFromIngestion:
    def __init__(self, ingestion):
        self.ingestion = ingestion

    def hydrate(self, _db, ncp, resources, **_kwargs):
        results = {}
        for resource in resources:
            ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
            if ref.kind != ResourceKind.CONTRATACAO_FILES:
                continue
            data = self.ingestion.buscar_arquivos_com_cache(ncp)
            results[ref.key] = ResourceResult(
                ref=ref,
                state=ResourceState.EMPTY if not data else ResourceState.FRESH,
                data=data or [],
                fetched_at=datetime.now(timezone.utc),
            )
        return HydrationResult(numero_controle_pncp=ncp, resources=results)


def test_shared_session_registers_candidate_decision_tables():
    from app.db.session import Base as SessionBase

    expected = {
        "candidate_decision_states",
        "candidate_decision_events",
        "research_cohorts",
        "research_cohort_members",
        "frozen_reports",
        "frozen_report_entries",
    }
    assert expected.issubset(SessionBase.metadata.tables)


def test_workspace_service_builds_directory_and_only_focuses_requested_candidate():
    db = _database()
    workspace = Workspace(
        id="workspace-1",
        descricao_necessidade="Computadores",
        criterios_json=json.dumps({"objeto": "computadores"}),
    )
    db.add(workspace)
    db.add_all(
        [
            WorkspaceCandidate(
                id=1,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-1",
                title="Primeiro",
                description="Resumo 1",
                es_rank=2,
                metadata_json=json.dumps({"itens": [{"descricao": "raw"}]}),
            ),
            WorkspaceCandidate(
                id=2,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-2",
                title="Segundo",
                description="Resumo 2",
                es_rank=1,
                metadata_json=json.dumps({"itens": [{"descricao": "raw"}]}),
            ),
        ]
    )
    db.commit()

    context = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(db, workspace.id)
    assert [card.candidate_id for card in context.directory.candidates] == ["2", "1"]
    assert context.focus_packet is None
    assert "raw" not in context.to_prompt()

    focused = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=1
    )
    assert focused.focus_packet is not None
    assert focused.focus_packet.candidate["candidate_id"] == "1"
    assert focused.focus_packet.items == [{"descricao": "raw"}]

    agent_context = _workspace_turn_context(
        workspace,
        "@candidate-1 confira os itens",
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=WorkspaceContextService(procurement_acquisition=_NoopProcurement()),
    )
    assert agent_context.metadata["workspace_context"].focus_packet.candidate["candidate_id"] == "1"

    ordinary = _workspace_turn_context(
        workspace,
        "continue a pesquisa",
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=WorkspaceContextService(procurement_acquisition=_NoopProcurement()),
    )
    ordinary_packet = ordinary.metadata["workspace_context"].focus_packet
    assert ordinary_packet is None

    autonomous = _workspace_turn_context(
        workspace,
        "execute the selected autonomous focus",
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=WorkspaceContextService(procurement_acquisition=_NoopProcurement()),
        autonomous_candidate_id=2,
    )
    autonomous_packet = autonomous.metadata["workspace_context"].focus_packet
    assert autonomous_packet is not None
    assert autonomous_packet.candidate["candidate_id"] == "2"


def test_workspace_context_hides_alias_and_resolves_explicit_alias_to_canonical_candidate():
    db = _database()
    workspace = Workspace(
        id="workspace-canonical-alias",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    parent = WorkspaceCandidate(
        id=101,
        workspace_id=workspace.id,
        numero_controle_pncp="parent-101",
        title="Contratação canônica",
        es_rank=2,
        metadata_json=json.dumps({"itens": [{"descricao": "parent"}]}),
    )
    alias = WorkspaceCandidate(
        id=102,
        workspace_id=workspace.id,
        numero_controle_pncp="ata-102",
        title="Alias legado",
        es_rank=1,
        merged_into_candidate_id=parent.id,
    )
    db.add_all([workspace, parent, alias])
    db.commit()

    service = WorkspaceContextService(procurement_acquisition=_NoopProcurement())
    context = service.build_workspace_turn_context(db, workspace.id)

    assert [card.candidate_id for card in context.directory.candidates] == ["101"]
    assert service.choose_autonomous_candidate_id(db, workspace.id) == 101

    focused = service.build_workspace_turn_context(
        db,
        workspace.id,
        selected_candidate_id=alias.id,
    )
    assert focused.focus_packet is not None
    assert focused.focus_packet.candidate["candidate_id"] == "101"


def test_chat_reference_ids_are_scoped_deduplicated_and_use_one_canonical_focus_packet():
    db = _database()
    workspace = Workspace(
        id="workspace-ata-reference",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    parent = WorkspaceCandidate(
        id=111,
        workspace_id=workspace.id,
        numero_controle_pncp="parent-111",
        title="Contratação canônica",
        es_rank=1,
        metadata_json=json.dumps({"itens": [{"descricao": "Edital/TR do pai"}]}),
    )
    alias = WorkspaceCandidate(
        id=112,
        workspace_id=workspace.id,
        numero_controle_pncp="ata-112",
        title="Alias histórico de ata",
        es_rank=2,
        merged_into_candidate_id=parent.id,
    )
    db.add_all([workspace, parent, alias])
    db.commit()

    request = WorkspaceChatRequest(
        message="@candidate-111 [Ata ARP 111/2026] compare os documentos",
        candidate_ids=[alias.id, parent.id, alias.id],
        conversation_id=WorkspaceCoreService().list_conversations(db, workspace.id)[0].id,
        client_message_id="reference-root",
    )
    service = WorkspaceContextService(procurement_acquisition=_NoopProcurement())
    canonical_ids = service.resolve_candidate_ids(db, workspace.id, request.candidate_ids)
    assert canonical_ids == (parent.id,)

    agent_context = _workspace_turn_context(
        workspace,
        request.message,
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=service,
        referenced_candidate_ids=request.candidate_ids,
    )
    turn_context = agent_context.metadata["workspace_context"]
    assert agent_context.metadata["referenced_candidate_ids"] == [parent.id]
    assert turn_context.focus_packet is not None
    assert turn_context.focus_packet.candidate["candidate_id"] == str(parent.id)
    assert turn_context.focus_packet.items == [{"descricao": "Edital/TR do pai"}]


def test_workspace_directory_defaults_to_neutral_without_decision_state():
    db = _database()
    workspace = Workspace(
        id="workspace-legacy-state",
        descricao_necessidade="Cadeiras",
        criterios_json="{}",
    )
    db.add(
        WorkspaceCandidate(
            id=9,
            workspace_id=workspace.id,
            numero_controle_pncp="pncp-9",
            analise_profunda_status="pending",
        )
    )
    db.add(workspace)
    db.commit()

    context = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(db, workspace.id)
    card = context.directory.candidates[0].to_dict()
    assert card["user_disposition"] == "neutral"
    assert card["analysis_status"] == "not_started"
    assert card["semantic_triage"] == "PENDENTE"
    assert context.directory.statistics["triage_counts"]["PENDENTE"] == 1
    assert context.directory.statistics["user_disposition_counts"]["neutral"] == 1


def test_workspace_directory_keeps_natural_order_while_focus_queue_uses_decision_priority():
    db = _database()
    workspace = Workspace(
        id="workspace-priority-queue",
        descricao_necessidade="Monitores",
        criterios_json="{}",
    )
    db.add(workspace)
    db.add_all(
        [
            WorkspaceCandidate(
                id=21,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-21",
                es_rank=1,
            ),
            WorkspaceCandidate(
                id=22,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-22",
                es_rank=2,
            ),
        ]
    )
    db.commit()
    decisions = CandidateDecisionService()
    service = WorkspaceContextService(
        procurement_acquisition=_NoopProcurement(), decision_service=decisions
    )
    decisions.set_user_disposition(
        db,
        workspace.id,
        22,
        "prioritized",
        "Usuário pediu revisão primeiro",
        "user-1",
        "rev-1",
    )

    directory = service.build_workspace_turn_context(db, workspace.id).directory
    assert [candidate.candidate_id for candidate in directory.candidates] == ["21", "22"]
    assert [
        candidate.id
        for candidate in decisions.get_focus_queue(db, workspace.id)
    ] == [22, 21]


def test_autonomous_chooser_honors_canonical_exclusion_and_reintroduction():
    db = _database()
    workspace = Workspace(
        id="workspace-autonomous-reintroduced",
        descricao_necessidade="Monitores",
        criterios_json="{}",
    )
    reintroduced = WorkspaceCandidate(
        id=31,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-31",
        es_rank=1,
    )
    fallback = WorkspaceCandidate(
        id=32,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-32",
        es_rank=2,
    )
    db.add_all([workspace, reintroduced, fallback])
    db.commit()
    decisions = CandidateDecisionService()
    service = WorkspaceContextService(
        procurement_acquisition=_NoopProcurement(), decision_service=decisions
    )
    decisions.set_user_disposition(
        db,
        workspace.id,
        reintroduced.id,
        "excluded",
        "Fora do escopo",
        "user-1",
        "rev-1",
    )
    decisions.record_quick_viability(
        db, workspace.id, reintroduced.id, "viable", "Revisão solicitada"
    )
    decisions.record_quick_viability(
        db, workspace.id, fallback.id, "viable", "Revisão solicitada"
    )
    decisions.reintroduce_candidate(
        db,
        workspace.id,
        reintroduced.id,
        "Usuário reintroduziu o candidato",
        "user-1",
        "rev-1",
    )

    assert service.choose_autonomous_candidate_id(db, workspace.id) == reintroduced.id


def test_autonomous_chooser_honors_canonical_priority():
    db = _database()
    workspace = Workspace(
        id="workspace-autonomous-priority",
        descricao_necessidade="Monitores",
        criterios_json="{}",
    )
    prioritized = WorkspaceCandidate(
        id=41,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-41",
        es_rank=2,
    )
    natural = WorkspaceCandidate(
        id=42,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-42",
        es_rank=1,
    )
    db.add_all([workspace, prioritized, natural])
    db.commit()
    decisions = CandidateDecisionService()
    service = WorkspaceContextService(
        procurement_acquisition=_NoopProcurement(), decision_service=decisions
    )
    for candidate in (prioritized, natural):
        decisions.record_quick_viability(
            db, workspace.id, candidate.id, "viable", "Metadados disponíveis"
        )
    decisions.set_user_disposition(
        db,
        workspace.id,
        prioritized.id,
        "prioritized",
        "Usuário solicitou prioridade",
        "user-1",
        "rev-1",
    )

    assert service.choose_autonomous_candidate_id(db, workspace.id) == prioritized.id


def test_workspace_context_projects_real_cached_counts_evidence_and_relevant_memory():
    db = _database()
    workspace = Workspace(
        id="workspace-context-details",
        descricao_necessidade="Computadores",
        criterios_json="{}",
        maestro_instructions=(
            "Regra global: preserve fontes oficiais.\n"
            "[CANDIDATO 1] Decisão: aprovar — escopo confirmado\n"
            "[CANDIDATO 2] Decisão: rejeitar — fora do escopo"
        ),
        experiential_memory_json=json.dumps(
            {
                "schema_version": 1,
                "entries": [
                    {
                        "scope": "workspace",
                        "instruction": "Regra global: preserve fontes oficiais.",
                        "confirmation_state": "confirmed",
                        "provenance": {"source": "user"},
                    },
                    {
                        "candidate_id": 1,
                        "scope": "workspace",
                        "instruction": "CANDIDATO 1",
                        "confirmation_state": "confirmed",
                        "provenance": {"source": "user"},
                    },
                    {
                        "candidate_id": 2,
                        "scope": "workspace",
                        "instruction": "CANDIDATO 2",
                        "confirmation_state": "confirmed",
                        "provenance": {"source": "user"},
                    },
                ],
            }
        ),
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-context-1",
        title="Computador",
        metadata_json=json.dumps(
            {"itens": [{"descricao": "CPU"}, {"descricao": "Monitor"}]}
        ),
        arquivos_json=json.dumps([{"id": 1, "size_bytes": 100}]),
        atas_json=json.dumps([{"id": 2, "size_bytes": 200}]),
        contratos_json=json.dumps([{"id": 3, "size_bytes": 300}]),
    )
    db.add_all([workspace, candidate])
    db.commit()

    decisions = CandidateDecisionService()
    service = WorkspaceContextService(
        procurement_acquisition=_NoopProcurement(), decision_service=decisions
    )
    decisions.record_quick_viability(
        db, workspace.id, candidate.id, "viable", "Metadados suficientes"
    )
    evidence = PriceEvidenceService().create_observation(
        db,
        workspace.id,
        candidate.id,
        source_identity="source-context-1",
        source_reference="source-context-1/item-1",
        item_key="item-1",
        description="CPU",
        quantity=1,
        unit="UN",
        unit_price=1000,
        evidence_quote="CPU — R$ 1.000,00",
        verification_state="verified",
    )

    context = service.build_workspace_turn_context(
        db,
        workspace.id,
        selected_candidate_id=candidate.id,
    )
    card = context.directory.candidates[0].to_dict()
    assert card["quick_viability"] == "viable"
    assert card["item_count"] == 2
    assert card["file_count"] == 3
    assert card["file_size_bytes"] == 600
    assert card["evidence_count"] == 1
    assert context.directory.statistics["total_items"] == 2
    assert context.directory.statistics["total_files"] == 3
    assert context.directory.statistics["total_evidence"] == 1
    assert context.directory.statistics["quick_viability_counts"]["viable"] == 1

    packet = context.focus_packet
    assert packet is not None
    assert packet.evidence[0]["id"] == evidence.id
    memory = json.dumps(packet.memory, ensure_ascii=False)
    assert "Regra global" in memory
    assert "CANDIDATO 1" in memory
    assert "CANDIDATO 2" not in memory


def test_focus_packet_hydrates_cached_extractions_and_uncached_files():
    db = _database()
    workspace = Workspace(
        id="workspace-focus-cache",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-focus-cache-1",
        metadata_json=json.dumps(
            {
                "itens": [{"descricao": "CPU"}],
                "extractions": [{"item": "CPU", "confidence": 0.9}],
            }
        ),
    )
    db.add_all([workspace, candidate])
    db.commit()

    ingestion = SimpleNamespace(
        buscar_arquivos_com_cache=lambda _pncp: [
            {
                "name": "edital.pdf",
                "type": "application/pdf",
                "cache_state": "fetched",
                "page_count": 4,
            }
        ]
    )
    service = WorkspaceContextService(
        procurement_acquisition=_ProcurementFromIngestion(ingestion),
    )
    context = service.build_workspace_turn_context(
        db,
        workspace.id,
        selected_candidate_id=candidate.id,
    )

    packet = context.focus_packet
    assert packet is not None
    assert packet.extractions == [{"item": "CPU", "confidence": 0.9}]
    assert packet.files[0]["name"] == "edital.pdf"
    assert packet.files[0]["page_count"] == 4


def test_focus_packet_materializes_remote_archive_and_exposes_deferred_state(tmp_path):
    db = _database()
    workspace = Workspace(
        id="workspace-focus-remote-archive",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-focus-remote-archive-1",
    )
    db.add_all([workspace, candidate])
    db.commit()

    archive_path = tmp_path / "anexos.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("edital.pdf", b"%PDF-1.4")

    class StubIngestion:
        def buscar_arquivos_com_cache(self, _pncp):
            return [
                {
                    "id": 7,
                    "name": "anexos.zip",
                    "url": "https://example.test/anexos.zip",
                    "type": "application/zip",
                }
            ]

    class StubDocuments:
        def cached_path(self, _db, _ref):
            return None

        def materialize_bounded(self, _db, ref, *, max_bytes):
            assert not _db.in_transaction()
            assert ref.url == "https://example.test/anexos.zip"
            assert max_bytes > 0
            return str(archive_path)

    ingestion = StubIngestion()
    packet = WorkspaceContextService(
        procurement_acquisition=_ProcurementFromIngestion(ingestion),
        procurement_documents=StubDocuments(),
    ).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert packet.files[0]["cache_state"] == "downloaded"
    assert packet.files[0]["archive_status"] == "ok"
    assert packet.archive_manifest["status"] == "ok"
    assert packet.archive_manifest["source_url"] == "https://example.test/anexos.zip"
    assert packet.archive_manifest["members"][0]["path"] == "edital.pdf"


def test_focus_packet_routes_cached_ata_archive_with_source_type_ata(tmp_path):
    db = _database()
    workspace = Workspace(
        id="workspace-focus-ata-archive",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-focus-ata-archive-1",
        atas_json=json.dumps(
            [
                {
                    "id": 9,
                    "name": "ata.zip",
                    "url": "https://example.test/ata.zip",
                    "type": "application/zip",
                    "source_entity_id": "pncp-focus-ata-archive-parent",
                }
            ]
        ),
        contratos_json=json.dumps(
            [
                {
                    "id": 10,
                    "name": "contrato.zip",
                    "url": "https://example.test/contrato.zip",
                    "type": "application/zip",
                    "source_entity_id": "pncp-focus-contrato-archive-parent",
                }
            ]
        ),
    )
    db.add_all([workspace, candidate])
    db.commit()

    archive_path = tmp_path / "ata.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("ata.pdf", b"%PDF-1.4")
    calls = []

    class StubIngestion:
        def buscar_arquivos_com_cache(self, _pncp):
            return []

    class StubDocuments:
        def cached_path(self, _db, _ref):
            return None

        def materialize_bounded(self, _db, ref, *, max_bytes):
            assert max_bytes > 0
            calls.append(ref)
            return str(archive_path)

    ingestion = StubIngestion()
    packet = WorkspaceContextService(
        procurement_acquisition=_ProcurementFromIngestion(ingestion),
        procurement_documents=StubDocuments(),
    ).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert {call.source_type for call in calls} == {"ata", "contrato"}
    assert {
        manifest["source_name"] for manifest in packet.archive_manifest["archives"]
    } == {"ata.zip", "contrato.zip"}


def test_focus_packet_normalizes_unknown_cached_source_type_before_download(tmp_path):
    db = _database()
    workspace = Workspace(
        id="workspace-focus-unknown-source-type",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-focus-unknown-source-type-1",
        arquivos_json=json.dumps(
            [
                {
                    "id": 11,
                    "name": "desconhecido.zip",
                    "url": "https://example.test/desconhecido.zip",
                    "type": "application/zip",
                    "source_type": "unknown-source",
                }
            ]
        ),
    )
    db.add_all([workspace, candidate])
    db.commit()

    archive_path = tmp_path / "desconhecido.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("edital.pdf", b"%PDF-1.4")
    calls = []

    class StubIngestion:
        def buscar_arquivos_com_cache(self, _pncp):
            return []

    class StubDocuments:
        def cached_path(self, _db, _ref):
            return None

        def materialize_bounded(self, _db, ref, *, max_bytes):
            assert max_bytes > 0
            calls.append(ref)
            return str(archive_path)

    ingestion = StubIngestion()
    packet = WorkspaceContextService(
        procurement_acquisition=_ProcurementFromIngestion(ingestion),
        procurement_documents=StubDocuments(),
    ).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert calls[0].source_type == "contratacao"
    assert packet.files[0]["source_type"] == "contratacao"


def test_focus_packet_memory_allows_only_bounded_experiential_fields():
    db = _database()
    workspace = Workspace(
        id="workspace-memory-safe-projection",
        descricao_necessidade="Computadores",
        criterios_json="{}",
        experiential_memory_json=json.dumps(
            {
                "schema_version": 1,
                "entries": [
                    {
                        "category": "geral",
                        "insight": "Use fontes oficiais.",
                        "created_at": "2026-08-30T00:00:00+00:00",
                        "candidate_id": 1,
                        "confirmation_state": "confirmed",
                        "scope": "workspace",
                        "provenance": {"source": "user"},
                        "raciocinio_comparacao": "não expor",
                        "provider_payload": {"token": "não expor"},
                        "unexpected": "não projetar",
                    }
                ],
            }
        ),
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-memory-safe-1",
    )
    db.add_all([workspace, candidate])
    db.commit()

    packet = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert packet.memory == [
        {
            "category": "geral",
            "insight": "Use fontes oficiais.",
            "created_at": "2026-08-30T00:00:00+00:00",
            "candidate_id": 1,
            "confirmation_state": "confirmed",
            "scope": "workspace",
            "provenance": {"source": "user"},
        }
    ]


def test_focus_packet_projects_persisted_child_findings_with_citations():
    db = _database()
    workspace = Workspace(
        id="workspace-child-findings",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-child-findings-1",
        metadata_json=json.dumps({"itens": []}),
        arquivos_json=json.dumps([]),
        analise_profunda_json=json.dumps(
            {
                "score": 88,
                "findings": [
                    {
                        "summary": "Prazo de entrega identificado.",
                        "status": "supported",
                        "capability": "pesquisa_precos",
                        "referential_revision": "rev-finding-1",
                        "citations": [{"file": "tr.pdf", "page": 4}],
                        "document_text": "não projetar",
                        "provider_payload": {"secret": "não projetar"},
                    }
                ],
            }
        ),
    )
    db.add_all([workspace, candidate])
    db.commit()

    packet = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert packet.findings == [
        {
            "summary": "Prazo de entrega identificado.",
            "status": "supported",
            "capability": "pesquisa_precos",
            "referential_revision": "rev-finding-1",
            "citations": [{"file": "tr.pdf", "page": 4}],
            "freshness": "fresh",
        }
    ]


def test_focus_packet_does_not_promote_assessment_revision_to_active_referential():
    db = _database()
    workspace = Workspace(
        id="workspace-evidence-revision-fallback",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-evidence-revision-fallback-1",
        metadata_json=json.dumps({"itens": []}),
        arquivos_json=json.dumps([]),
    )
    observation = PriceObservation(
        id="observation-evidence-revision-fallback",
        workspace_id=workspace.id,
        candidate_id=candidate.id,
        source_identity="source-1",
        item_key="item-1",
        description="Computador",
        unit="un",
        total_price=100.0,
        price_basis="homologated",
        evidence_quote="Preço comprovado",
        verification_state="verified",
    )
    assessment = PriceComparabilityAssessment(
        id="assessment-evidence-revision-fallback",
        workspace_id=workspace.id,
        observation_id=observation.id,
        referential_revision="rev-evidence-1",
        score=90.0,
        comparability_status="direct",
        report_visibility="primary",
        eligible_for_statistics=True,
        evidence_satisfied=True,
        unit_understood=True,
        price_basis_accepted=True,
        rationale="Comparável",
    )
    db.add_all([workspace, candidate, observation, assessment])
    db.commit()

    packet = WorkspaceContextService(procurement_acquisition=_NoopProcurement()).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert packet.active_referential_revision is None
    assert packet.evidence[0]["assessments"][0]["referential_revision"] == "rev-evidence-1"


def test_focus_packet_marks_failed_remote_archive_explicitly():
    db = _database()
    workspace = Workspace(
        id="workspace-focus-remote-archive-deferred",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-focus-remote-archive-deferred-1",
    )
    db.add_all([workspace, candidate])
    db.commit()

    class StubIngestion:
        def buscar_arquivos_com_cache(self, _pncp):
            return [
                {
                    "id": 8,
                    "name": "anexos.7z",
                    "url": "https://example.test/anexos.7z",
                    "type": "application/x-7z-compressed",
                }
            ]

        def download_e_armazenar_arquivo(self, **_kwargs):
            return None

    class UnavailableDocuments:
        def materialize_bounded(self, *_args, **_kwargs):
            return None

    ingestion = StubIngestion()
    packet = WorkspaceContextService(
        procurement_acquisition=_ProcurementFromIngestion(ingestion),
        procurement_documents=UnavailableDocuments(),
    ).build_workspace_turn_context(
        db, workspace.id, selected_candidate_id=candidate.id
    ).focus_packet

    assert packet is not None
    assert packet.files[0]["cache_state"] == "failed"
    assert packet.files[0]["archive_status"] == "failed"
    assert packet.archive_manifest["status"] == "failed"
    assert packet.archive_manifest["archive_type"] == "7z"
    assert packet.archive_manifest["source_url"] == "https://example.test/anexos.7z"


def test_workspace_turn_context_hydrates_only_explicit_autonomous_candidate():
    db = _database()
    workspace = Workspace(
        id="workspace-explicit-autonomous",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    db.add_all(
        [
            workspace,
            WorkspaceCandidate(
                id=1,
                workspace_id=workspace.id,
                numero_controle_pncp="pncp-explicit-1",
            ),
        ]
    )
    db.commit()
    service = WorkspaceContextService(procurement_acquisition=_NoopProcurement())

    ordinary = _workspace_turn_context(
        workspace,
        "mostre o panorama",
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=service,
    )
    assert ordinary.metadata["workspace_context"].focus_packet is None

    autonomous = _workspace_turn_context(
        workspace,
        "continue pelo candidato escolhido",
        conversation=WorkspaceCoreService().list_conversations(db, workspace.id)[0],
        db=db,
        context_service=service,
        autonomous_candidate_id=1,
    )
    assert autonomous.metadata["workspace_context"].focus_packet is not None
    assert (
        autonomous.metadata["workspace_context"].focus_packet.candidate["candidate_id"]
        == "1"
    )


def test_maestro_prompt_receives_one_safe_workspace_context_projection():
    context = AgentInputContext(
        workspace_id="workspace-1",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Computadores",
        criterios={},
        maestro_instructions="",
        user_message="liste candidatos",
        metadata={
            "workspace_context": {
                "directory": {"candidates": [{"candidate_id": "1"}]},
                "focus_packet": None,
            }
        },
    )

    prompt = MaestroAgentService(llm=object()).build_system_prompt(context)

    assert "DIRETÓRIO E FOCO DO WORKSPACE" in prompt
    assert '"candidate_id":"1"' in prompt
    assert "metadata_json" not in prompt
