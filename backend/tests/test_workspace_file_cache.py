"""Regression tests for the workspace candidate-detail file-cache seam."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import MagicMock

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.services.workspace_service import WorkspaceService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_candidate_detail_fetches_files_through_shared_cache_and_records_freshness(
    db_session,
):
    workspace = Workspace(id="workspace-files", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="00000000000191-1-000001/2026",
        title="Edital",
    )
    db_session.add_all([workspace, candidate])
    db_session.commit()

    ingestion = MagicMock()
    ingestion.buscar_arquivos_com_cache.return_value = [{"id": 1, "titulo": "Edital.pdf"}]
    service = WorkspaceService(ingestion_service=ingestion)

    detail = service.get_candidate_detail(
        db_session, workspace.id, candidate.id, fetch_files=True
    )

    assert detail["arquivos"] == [{"id": 1, "titulo": "Edital.pdf"}]
    ingestion.buscar_arquivos_com_cache.assert_called_once_with(candidate.numero_controle_pncp)
    ingestion.listar_arquivos.assert_not_called()
    db_session.refresh(candidate)
    assert candidate.arquivos_fetched_at is not None
