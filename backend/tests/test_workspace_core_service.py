import json
from unittest.mock import MagicMock

import pytest
from sqlalchemy import Column, MetaData, String, Table, create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.candidate_decision_models import CandidateDecisionEvent
from app.db.session import Base
from app.db.workspace_models import (
    CandidateDiscoveryOccurrence,
    Workspace,
    WorkspaceCandidate,
    WorkspaceChat,
)
from app.domain.models import ContratacaoPNCP
from app.services.candidate_decision_service import CandidateDecisionService
from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
from app.workspace_core import (
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def workspace_stack():
    ingestion = MagicMock()
    ingestion.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-07-01",
            modalidade_id=1,
            uf="SP",
        ),
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000002/2026",
            orgao_nome="Prefeitura de SP",
            title="Locação de Caminhão Pipa",
            description="Caminhão pipa para transporte de água bruta",
            valorTotalEstimado=200000.0,
            data_publicacao_pncp="2026-07-02",
            modalidade_id=1,
            uf="SP",
        ),
    ]
    ingestion.buscar_pagina_contratacoes.return_value = {
        "items": list(ingestion.buscar_lista_contratacoes.return_value),
        "item_positions": [1, 2],
        "page": 1,
        "page_size": 10,
        "raw_count": 2,
        "total": 2,
        "has_more": False,
    }
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        ingestion_service=ingestion,
        decision_service=decisions,
    )
    cases = WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
    )
    return core, decisions, cases


def test_workspace_lifecycle_persists_discovery_in_natural_order(
    db_session, workspace_stack
):
    core, _, cases = workspace_stack
    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Água mineral para consumo",
        criterios={"objeto": "água mineral", "sinonimos_tecnicos": ["água potável"]},
        max_pncp_results=10,
    )

    candidates = core.get_candidates(db_session, workspace.id)
    assert workspace.status == "ready"
    assert workspace.total_candidates == 2
    assert [candidate.numero_controle_pncp for candidate in candidates] == [
        "00000000000191-1-000001/2026",
        "00000000000191-1-000002/2026",
    ]


def test_persist_discovery_keeps_editais_and_atas_as_occurrences(db_session):
    core = WorkspaceCoreService(ingestion_service=MagicMock())
    workspace = core.create_workspace(
        db_session,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
        tipo_busca="ambos",
    )
    identity = "00394411000109-1-000042/2026"
    payload = {
        "numero_controle_pncp": identity,
        "title": "Edital 42/2026",
        "description": "Aquisição de equipamentos",
        "valor_estimado": 100,
        "valor_homologado": 90,
        "sigiloso": False,
        "orgao_nome": "Órgão",
        "uf": "DF",
        "data_publicacao": "2026-01-01",
        "tipo_documento": "edital",
        "permite_adesao": None,
        "tem_resultado": True,
        "situacao": "encerrada",
        "discovery_occurrences": [
            {
                "source_type": "edital",
                "source_entity_id": identity,
                "query_text": "equipamentos",
                "source_rank": 1,
            },
            {
                "source_type": "ata",
                "source_entity_id": f"{identity}-000001",
                "query_text": "equipamentos",
                "source_rank": 1,
            },
        ],
    }

    core.persist_discovered_candidates(
        db_session,
        workspace.id,
        [payload],
        descricao_necessidade="Equipamentos",
    )
    # Replaying discovery must remain idempotent while preserving the existing
    # canonical candidate.
    core.persist_discovered_candidates(
        db_session,
        workspace.id,
        [payload],
        descricao_necessidade="Equipamentos",
    )

    candidates = db_session.query(WorkspaceCandidate).all()
    occurrences = (
        db_session.query(CandidateDiscoveryOccurrence)
        .order_by(CandidateDiscoveryOccurrence.source_type.asc())
        .all()
    )
    assert [candidate.numero_controle_pncp for candidate in candidates] == [identity]
    assert [row.source_type for row in occurrences] == ["ata", "edital"]
    assert {row.source_entity_id for row in occurrences} == {
        identity,
        f"{identity}-000001",
    }
    assert all(row.query_text == "equipamentos" for row in occurrences)
    projection = core.get_candidate_projection(
        db_session,
        workspace.id,
        candidates[0].id,
    )
    assert [row["source_type"] for row in projection["discovery_occurrences"]] == [
        "edital",
        "ata",
    ]

    # A malformed historical criteria envelope must not make the candidate
    # unreadable while the remaining provenance is still valid.
    occurrences[0].criteria_json = "not-json"
    db_session.commit()
    projection = core.get_candidate_projection(
        db_session,
        workspace.id,
        candidates[0].id,
    )
    assert projection["discovery_occurrences"][1]["criteria"] == {}


@pytest.mark.parametrize("has_result", [False, True])
@pytest.mark.parametrize("caller_commits", [False, True])
def test_discovered_batch_and_wake_are_atomic_and_replay_does_not_duplicate_wake(
    db_session, has_result, caller_commits,
):
    signals = Table(
        "test_hydration_signals", MetaData(),
        Column("workspace_id", String, primary_key=True),
    )
    signals.create(db_session.get_bind())
    notifications = []

    def recorder(db, workspace_id):
        db.execute(signals.insert().values(workspace_id=workspace_id))
        return True

    def unavailable_notifier(workspace_id):
        notifications.append(workspace_id)
        raise RuntimeError("hydrator unavailable")

    core = WorkspaceCoreService(
        candidate_commit_recorder=recorder,
        candidate_commit_notifier=unavailable_notifier,
    )
    workspace = core.create_workspace(
        db_session, descricao_necessidade="Água", criterios={"objeto": "água"},
    )
    workspace_id = workspace.id
    batch = [{
        "numero_controle_pncp": f"00394411000109-1-{i:06d}/2026",
        "title": "Água", "description": "Água mineral",
        "valor_estimado": None, "orgao_nome": "Órgão", "uf": "DF",
        "data_publicacao": "2026-01-01", "tipo_documento": "edital",
        "permite_adesao": None, "tem_resultado": has_result,
    } for i in range(1, 4)]

    if caller_commits:
        core.persist_discovered_candidates(
            db_session, workspace_id, batch,
            descricao_necessidade="Água", commit=False,
        )
        db_session.rollback()
        assert db_session.query(WorkspaceCandidate).count() == 0
        assert db_session.execute(select(signals.c.workspace_id)).scalars().all() == []

    for _ in range(2):
        core.persist_discovered_candidates(
            db_session, workspace_id, batch,
            descricao_necessidade="Água", commit=not caller_commits,
        )
        if caller_commits:
            db_session.commit()

    assert db_session.query(WorkspaceCandidate).count() == 3
    assert db_session.execute(select(signals.c.workspace_id)).scalars().all() == [workspace_id]
    assert notifications == ([] if caller_commits else [workspace_id])


def test_candidate_wake_intent_is_recorded_before_commit_and_survives_dispatch_failure(
    db_session,
    monkeypatch,
):
    events = []

    def recorder(_db, workspace_id):
        events.append(("record", workspace_id))
        return True

    def notifier(workspace_id):
        events.append(("notify", workspace_id))
        raise RuntimeError("hydrator unavailable")

    core = WorkspaceCoreService(
        ingestion_service=MagicMock(),
        candidate_commit_recorder=recorder,
        candidate_commit_notifier=notifier,
    )
    workspace = core.create_workspace(
        db_session,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
    )
    original_commit = db_session.commit

    def observed_commit():
        events.append(("commit", workspace.id))
        return original_commit()

    monkeypatch.setattr(db_session, "commit", observed_commit)

    rows = core.upsert_candidate_discoveries(
        db_session,
        workspace.id,
        [{
            "numero_controle_pncp": "00394411000109-1-000099/2026",
            "title": "Edital 99/2026",
            "source_type": "edital",
        }],
    )

    assert rows[0]["new_candidate"] is True
    assert [event[0] for event in events] == ["record", "commit", "notify"]
    assert db_session.query(WorkspaceCandidate).filter_by(
        workspace_id=workspace.id,
        numero_controle_pncp="00394411000109-1-000099/2026",
    ).one() is not None


def test_legacy_ata_candidate_keeps_historical_identity_when_parent_is_absent(
    db_session,
):
    core = WorkspaceCoreService(ingestion_service=MagicMock())
    workspace = core.create_workspace(
        db_session,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
        tipo_busca="atas",
    )
    parent = "00394411000109-1-000042/2026"
    ata_id = f"{parent}-000001"
    legacy = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=ata_id,
        tipo_documento="ata",
        title="Ata 1/2026",
        es_rank=1,
    )
    db_session.add(legacy)
    db_session.commit()

    core.persist_discovered_candidates(
        db_session,
        workspace.id,
        [],
        descricao_necessidade="Equipamentos",
    )

    db_session.refresh(legacy)
    canonical = (
        db_session.query(WorkspaceCandidate)
        .filter_by(
            workspace_id=workspace.id,
            numero_controle_pncp=parent,
            merged_into_candidate_id=None,
        )
        .one()
    )
    assert legacy.numero_controle_pncp == ata_id
    assert legacy.tipo_documento == "ata"
    assert legacy.merged_into_candidate_id == canonical.id
    assert canonical.id != legacy.id
    assert canonical.title == legacy.title
    occurrence = db_session.query(CandidateDiscoveryOccurrence).one()
    assert occurrence.candidate_id == canonical.id
    assert occurrence.source_type == "ata"
    assert occurrence.source_entity_id == ata_id


def test_legacy_ata_duplicate_becomes_preserved_alias_of_existing_parent(db_session):
    core = WorkspaceCoreService(ingestion_service=MagicMock())
    workspace = core.create_workspace(
        db_session,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
        tipo_busca="ambos",
    )
    parent_id = "00394411000109-1-000042/2026"
    parent = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=parent_id,
        tipo_documento="edital",
        title="Edital 42/2026",
        es_rank=1,
    )
    alias = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=f"{parent_id}-000001",
        tipo_documento="ata",
        title="Ata 1/2026",
        es_rank=2,
        analise_profunda_json='{"preservar": true}',
    )
    db_session.add_all([parent, alias])
    db_session.commit()
    db_session.add(
        CandidateDecisionEvent(
            workspace_id=workspace.id,
            candidate_id=alias.id,
            dimension="user_disposition",
            new_value="keep",
        )
    )
    db_session.commit()

    core.persist_discovered_candidates(
        db_session,
        workspace.id,
        [],
        descricao_necessidade="Equipamentos",
    )

    db_session.refresh(alias)
    db_session.refresh(parent)
    assert alias.merged_into_candidate_id == parent.id
    assert alias.analise_profunda_json == '{"preservar": true}'
    assert parent.analise_profunda_json == '{"preservar": true}'
    preserved_event = (
        db_session.query(CandidateDecisionEvent)
        .filter_by(dimension="user_disposition", new_value="keep")
        .one()
    )
    assert preserved_event.candidate_id == alias.id
    assert [row.id for row in core.get_candidates(db_session, workspace.id)] == [
        parent.id
    ]
    occurrence = db_session.query(CandidateDiscoveryOccurrence).one()
    assert occurrence.candidate_id == parent.id
    assert occurrence.source_entity_id == f"{parent_id}-000001"

    alias.es_rank = None
    db_session.commit()
    core.update_criteria(db_session, workspace.id, {"objeto": "equipamentos novos"})
    db_session.refresh(alias)
    assert alias.es_rank is None


def test_background_hydration_preserves_file_projections_and_explicit_zero(db_session):
    core = WorkspaceCoreService(ingestion_service=MagicMock())
    workspace = core.create_workspace(
        db_session,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
    )
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="00394411000109-1-000042/2026",
        title="Edital",
        atas_json='[{"id": 1, "titulo": "ata.pdf"}]',
        contratos_json='[{"id": 2, "titulo": "contrato.pdf"}]',
    )
    db_session.add(candidate)
    db_session.commit()

    def result(kind, data):
        ref = ResourceRef(kind)
        return ResourceResult(ref=ref, state=ResourceState.FRESH, data=data)

    hydration = HydrationResult(
        numero_controle_pncp=candidate.numero_controle_pncp,
        resources={
            ResourceKind.METADATA.value: result(
                ResourceKind.METADATA,
                {"valorTotalEstimado": 0},
            ),
            ResourceKind.ATA_ENTITIES.value: result(
                ResourceKind.ATA_ENTITIES,
                [{"numeroControlePNCP": f"{candidate.numero_controle_pncp}-000001"}],
            ),
            ResourceKind.CONTRATO_ENTITIES.value: result(
                ResourceKind.CONTRATO_ENTITIES,
                [{"numeroControlePNCP": "00394411000109-2-000347/2026"}],
            ),
        },
    )

    assert core.apply_background_hydration(
        db_session,
        workspace.id,
        candidate.id,
        hydration,
    )
    db_session.refresh(candidate)
    assert candidate.valor_estimado == 0
    assert json.loads(candidate.atas_json) == [{"id": 1, "titulo": "ata.pdf"}]
    assert json.loads(candidate.contratos_json) == [
        {"id": 2, "titulo": "contrato.pdf"}
    ]


def test_quick_viability_remains_separate_from_user_and_semantic_decisions(
    db_session, workspace_stack
):
    core, decisions, cases = workspace_stack
    core.get_ingestion_service().buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000099/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de água mineral",
            description="Fornecimento de água mineral",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-07-01",
            modalidade_id=1,
            uf="SP",
            situacao="CANCELADA",
        )
    ]
    core.get_ingestion_service().buscar_pagina_contratacoes.return_value = {
        "items": list(core.get_ingestion_service().buscar_lista_contratacoes.return_value),
        "item_positions": [1],
        "page": 1,
        "page_size": 10,
        "raw_count": 1,
        "total": 1,
        "has_more": False,
    }
    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10,
    )
    candidate = db_session.query(WorkspaceCandidate).filter_by(
        workspace_id=workspace.id
    ).one()
    state = decisions.get_state(db_session, workspace.id, candidate.id)

    assert state is not None
    assert state.quick_viability == "discarded"
    assert state.quick_viability_reason
    assert core.get_candidates(
        db_session, workspace.id, exclude_discarded=True
    ) == []


def test_chat_history_rejects_invalid_sdk_identity(db_session):
    core = WorkspaceCoreService()
    workspace = Workspace(
        id="workspace-chat-invalid-identity",
        descricao_necessidade="Água mineral",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.commit()

    with pytest.raises(ValueError, match="inválida"):
        core.save_workspace_chat_history(
            db_session,
            workspace.id,
            [WorkspaceChat(role="user", content="oi")],
            sdk_conversation_id="x" * 31 + "_",
        )

    assert db_session.get(Workspace, workspace.id).sdk_conversation_id is None
