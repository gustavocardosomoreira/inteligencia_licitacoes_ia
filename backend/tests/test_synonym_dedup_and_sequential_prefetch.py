import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.domain.models import AtaRegistroPrecoPNCP, ContratacaoPNCP
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.workspace_core import (
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


def _cases(ingestion: IngestionService) -> WorkspaceLifecycleCases:
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        ingestion_service=ingestion,
        decision_service=decisions,
    )
    return WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
    )


def test_synonym_dedup_and_multi_term_search(db_session, monkeypatch):
    ingestion = IngestionService(db_session=db_session)
    cases = _cases(ingestion)

    edital_1 = ContratacaoPNCP(
        numero_controle_pncp="111",
        modalidade_id=14,
        title="Edital Uniformes 1",
        description="Uniformes",
        valorTotalEstimado=100.0,
        orgao_nome="Org A",
        uf="SP",
        data_publicacao_pncp="2026-01-01",
    )
    edital_2 = ContratacaoPNCP(
        numero_controle_pncp="222",
        modalidade_id=14,
        title="Edital Fardamento 2",
        description="Fardamento",
        valorTotalEstimado=200.0,
        orgao_nome="Org B",
        uf="RJ",
        data_publicacao_pncp="2026-01-02",
    )

    def mock_buscar(termo_busca, max_resultados=100, **kwargs):
        if "uniformes" in termo_busca:
            return [edital_1]
        if "fardamento" in termo_busca:
            return [edital_1, edital_2]
        return [edital_2]

    monkeypatch.setattr(ingestion, "buscar_lista_contratacoes", mock_buscar)
    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Compra de uniformes escolares e fardamento",
        criterios={
            "objeto": "uniformes",
            "sinonimos_tecnicos": ["fardamento", "vestuário"],
            "criterio_completo": "Fornecimento de uniformes",
            "criterio_parcial": "Camisetas",
        },
        max_pncp_results=50,
        tipo_busca="editais",
    )

    assert workspace.total_candidates == 2
    candidates = cases.list_candidates(
        db_session,
        ExecutionContext.http(workspace.id),
        workspace.id,
    )
    assert [candidate.numero_controle_pncp for candidate in candidates] == ["111", "222"]


def test_search_scope_atas(db_session, monkeypatch):
    ingestion = IngestionService(db_session=db_session)
    cases = _cases(ingestion)
    ata = AtaRegistroPrecoPNCP(
        numero_controle_pncp_ata="00000000000191-1-000999/2026-000001",
        numero_controle_pncp_compra="00000000000191-1-000999/2026",
        sequencial_compra=999,
        sequencial_ata=1,
        numero_ata="999/2026",
        objeto="Ata de Registro de Preço de Computadores",
        valor_estimado=120000.0,
        orgao_nome="Órgão X",
        uf="DF",
        vigencia_inicio="2026-03-01",
        permite_adesao=True,
    )
    monkeypatch.setattr(ingestion, "buscar_atas_rp", lambda **_kwargs: [ata])

    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Aquisição de computadores via ata",
        criterios={"objeto": "computadores"},
        tipo_busca="atas",
    )
    candidates = cases.list_candidates(
        db_session,
        ExecutionContext.http(workspace.id),
        workspace.id,
    )

    assert workspace.tipo_busca == "atas"
    assert len(candidates) == 1
    assert candidates[0].numero_controle_pncp == "00000000000191-1-000999/2026"
    assert candidates[0].tipo_documento == "edital"
    assert candidates[0].permite_adesao is None
    assert len(candidates[0].discovery_occurrences) == 1
    occurrence = candidates[0].discovery_occurrences[0]
    assert occurrence.source_type == "ata"
    assert occurrence.source_entity_id == ata.numero_controle_pncp_ata
    assert json.loads(occurrence.payload_json)["permite_adesao"] is True
