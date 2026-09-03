import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate, WorkspaceChat

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_workspace_creation(db_session):
    ws = Workspace(
        descricao_necessidade="Contratação de empresa para fornecimento de água mineral 20L",
        criterios_json='{"objeto": "água mineral", "sinonimos_tecnicos": ["água potável"]}',
        estimated_value_min=10000.0,
        estimated_value_max=500000.0
    )
    db_session.add(ws)
    db_session.commit()

    retrieved = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert retrieved is not None
    assert retrieved.descricao_necessidade == "Contratação de empresa para fornecimento de água mineral 20L"
    assert retrieved.estimated_value_min == 10000.0

def test_workspace_candidate_relationship(db_session):
    ws = Workspace(
        descricao_necessidade="Serviços de TI",
        criterios_json='{"objeto": "suporte de ti"}'
    )
    db_session.add(ws)
    db_session.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345678000199-1-000001/2026",
        title="Prestação de serviços de TI",
        description="Suporte técnico presencial e remoto",
        valor_estimado=150000.0,
        es_rank=1,
        blended_rank=1.0,
        triagem_resultado="MATCH",
        triagem_justificativa="Escopo e valor compatíveis"
    )
    db_session.add(cand)
    db_session.commit()

    retrieved_ws = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert len(retrieved_ws.candidates) == 1
    assert retrieved_ws.candidates[0].numero_controle_pncp == "12345678000199-1-000001/2026"
    assert retrieved_ws.candidates[0].triagem_resultado == "MATCH"


def test_workspace_candidate_extractions_persist_across_sessions(db_session):
    ws = Workspace(
        descricao_necessidade="Estações de trabalho",
        criterios_json='{"objeto": "computadores"}',
    )
    db_session.add(ws)
    db_session.flush()

    candidate = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="12345678000199-1-000002/2026",
        extracoes_json='[{"descricao": "Desktop", "preco_unitario": 1249.0}]',
    )
    db_session.add(candidate)
    db_session.commit()
    candidate_id = candidate.id

    other_session = sessionmaker(bind=db_session.get_bind())()
    try:
        persisted = other_session.get(WorkspaceCandidate, candidate_id)
        assert persisted is not None
        assert persisted.extracoes_json == candidate.extracoes_json
    finally:
        other_session.close()
