import json
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.domain.tools import create_domain_tools

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_salvar_aprendizado_database(db_session):
    # Setup workspace
    ws = Workspace(
        id="ws-mem-123",
        descricao_necessidade="Test Workspace for Memory",
        criterios_json="{}",
        status="ready"
    )
    db_session.add(ws)
    db_session.commit()
    db_session.refresh(ws)

    tools = create_domain_tools(db=db_session, workspace_id=ws.id)
    salvar_aprendizado_fn = next((t for t in tools if t.__name__ == "salvar_aprendizado"), None)
    assert salvar_aprendizado_fn is not None

    res1 = salvar_aprendizado_fn(
        insight="Estufa agrícola é frequentemente cotada junto com sistema de irrigação",
        categoria="especificacao"
    )

    assert res1["status"] == "sucesso"
    assert res1["workspace_id"] == ws.id
    assert res1["total_aprendizados"] == 1

    # Verify database persistence
    db_session.refresh(ws)
    assert ws.maestro_instructions is not None
    data = json.loads(ws.maestro_instructions)
    assert len(data) == 1
    assert data[0]["insight"] == "Estufa agrícola é frequentemente cotada junto com sistema de irrigação"
    assert data[0]["categoria"] == "especificacao"

    # Test duplicate prevention
    res2 = salvar_aprendizado_fn(
        insight="Estufa agrícola é frequentemente cotada junto com sistema de irrigação",
        categoria="especificacao"
    )
    assert res2["total_aprendizados"] == 1
