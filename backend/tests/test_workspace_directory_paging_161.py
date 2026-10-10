from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.procurement import (
    ExecutionClass,
    HydrationResult,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
)
from app.services.candidate_decision_service import CandidateDecisionService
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


def _candidate_payload(rank: int) -> dict:
    identity = f"00000000000191-1-{rank:06d}/2026"
    return {
        "numero_controle_pncp": identity,
        "title": f"Contratação {rank}",
        "description": f"Objeto {rank}",
        "valor_estimado": None,
        "valor_homologado": None,
        "sigiloso": False,
        "orgao_nome": "Órgão",
        "uf": "RJ",
        "data_publicacao": "2026-01-01",
        "tipo_documento": "edital",
        "permite_adesao": None,
        "tem_resultado": False,
        "situacao": "publicada",
        "natural_rank": rank,
        "discovery_occurrences": [
            {
                "source_type": "edital" if rank <= 200 else "ata",
                "source_entity_id": identity,
                "query_text": "equipamentos",
                "source_rank": rank if rank <= 200 else rank - 200,
            }
        ],
    }


class _Discovery:
    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    def discover(self, **_kwargs):
        self.calls += 1
        return list(self.candidates)


class _VisiblePageAcquisition:
    def __init__(self):
        self.calls = []

    def hydrate(self, _db, ncp, resources, *, execution_class):
        refs = [item if isinstance(item, ResourceRef) else ResourceRef(item) for item in resources]
        self.calls.append((ncp, tuple(ref.kind for ref in refs), execution_class))
        now = datetime.now(timezone.utc)
        results = {}
        for ref in refs:
            if ref.kind == ResourceKind.METADATA:
                data = {"numeroControlePNCP": ncp, "valorTotalEstimado": 100.0}
                state = ResourceState.FRESH
            elif ref.kind == ResourceKind.ITEMS:
                data = [{"numeroItem": 1, "descricao": "Item"}]
                state = ResourceState.FRESH
            else:
                data = []
                state = ResourceState.EMPTY
            results[ref.key] = ResourceResult(
                ref=ref,
                state=state,
                data=data,
                fetched_at=now,
                attempted_at=now,
            )
        return HydrationResult(numero_controle_pncp=ncp, resources=results)


def test_directory_pages_beyond_200_without_rediscovery_and_hydrates_only_visible_page(db_session):
    discovery = _Discovery([_candidate_payload(rank) for rank in range(1, 226)])
    acquisition = _VisiblePageAcquisition()
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)
    cases = WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
        discovery=discovery,
        procurement_acquisition=acquisition,
    )
    context = ExecutionContext.http()

    workspace = cases.create(
        db_session,
        context,
        descricao_necessidade="Equipamentos",
        criterios={"objeto": "equipamentos"},
        max_pncp_results=400,
        tipo_busca="ambos",
    )
    assert discovery.calls == 1
    assert workspace.total_candidates == 225

    first_page = cases.list_candidates(
        db_session,
        ExecutionContext.http(workspace.id),
        workspace.id,
        limit=25,
        offset=0,
    )
    assert len(first_page) == 25
    assert workspace.total_candidates == 225
    assert discovery.calls == 1
    assert [call[0] for call in acquisition.calls] == [
        row.numero_controle_pncp for row in first_page
    ]

    acquisition.calls.clear()
    page_after_200 = cases.list_candidates(
        db_session,
        ExecutionContext.http(workspace.id),
        workspace.id,
        limit=25,
        offset=200,
    )

    assert len(page_after_200) == 25
    assert page_after_200[0].es_rank == 201
    assert page_after_200[-1].es_rank == 225
    assert workspace.total_candidates == 225
    assert discovery.calls == 1
    assert len(acquisition.calls) == 25
    assert [call[0] for call in acquisition.calls] == [
        row.numero_controle_pncp for row in page_after_200
    ]
    assert all(call[2] == ExecutionClass.FOREGROUND for call in acquisition.calls)
    assert all(
        set(call[1])
        == {
            ResourceKind.METADATA,
            ResourceKind.ITEMS,
            ResourceKind.ATA_ENTITIES,
            ResourceKind.CONTRATO_ENTITIES,
        }
        for call in acquisition.calls
    )
    assert all(
        ResourceKind.CONTRATACAO_FILES not in call[1]
        and ResourceKind.ATA_FILES not in call[1]
        and ResourceKind.CONTRATO_FILES not in call[1]
        for call in acquisition.calls
    )
