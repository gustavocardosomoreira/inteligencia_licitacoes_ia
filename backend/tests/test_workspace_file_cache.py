"""Regression tests for the workspace candidate-detail file-cache seam."""

import pytest
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import MagicMock
from types import SimpleNamespace

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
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
    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=candidate.numero_controle_pncp,
        resources={
            ResourceKind.CONTRATACAO_FILES.value: ResourceResult(
                ref=ResourceRef(ResourceKind.CONTRATACAO_FILES),
                state=ResourceState.FRESH,
                data=[{"id": 1, "titulo": "Edital.pdf"}],
                fetched_at=datetime.now(timezone.utc),
            )
        },
    )
    service = WorkspaceService(ingestion_service=ingestion, procurement_acquisition=procurement)

    detail = service.get_candidate_detail(
        db_session, workspace.id, candidate.id, fetch_files=True
    )

    assert detail["arquivos"] == [{"id": 1, "titulo": "Edital.pdf"}]
    requested = procurement.hydrate.call_args.args[2]
    assert ResourceKind.CONTRATACAO_FILES in requested
    ingestion.buscar_arquivos_com_cache.assert_not_called()
    ingestion.listar_arquivos.assert_not_called()
    db_session.refresh(candidate)
    assert candidate.arquivos_fetched_at is not None


def test_candidate_detail_projects_homologated_value_from_serialized_metadata(
    db_session,
):
    workspace = Workspace(id="workspace-values", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="43052497000102-1-000095/2024",
        title="Edital",
        valor_estimado=None,
        valor_homologado=None,
    )
    db_session.add_all([workspace, candidate])
    db_session.commit()

    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=candidate.numero_controle_pncp,
        resources={
            ResourceKind.METADATA.value: ResourceResult(
                ref=ResourceRef(ResourceKind.METADATA),
                state=ResourceState.FRESH,
                data={
                    "valorTotalEstimado": None,
                    "valorTotalHomologado": 8798.0,
                    "sigiloso": False,
                },
            ),
            ResourceKind.ITEMS.value: ResourceResult(
                ref=ResourceRef(ResourceKind.ITEMS),
                state=ResourceState.EMPTY,
                data=[],
            ),
        },
    )
    ingestion = MagicMock()
    service = WorkspaceService(ingestion_service=ingestion, procurement_acquisition=procurement)

    detail = service.get_candidate_detail(db_session, workspace.id, candidate.id)

    assert detail["metadata"]["valorTotalHomologado"] == 8798.0
    assert detail["candidate"]["valor_homologado"] == 8798.0


def test_candidate_detail_backfills_projection_from_existing_metadata_cache(
    db_session,
):
    workspace = Workspace(id="workspace-existing-metadata", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp="43052497000102-1-000095/2024",
        title="Edital",
        valor_estimado=None,
        valor_homologado=None,
        sigiloso=True,
        metadata_json=(
            '{"valorTotalEstimado": null, "valorTotalHomologado": 8798.0, '
            '"sigiloso": false, "itens": []}'
        ),
    )
    db_session.add_all([workspace, candidate])
    db_session.commit()

    ingestion = MagicMock()
    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=candidate.numero_controle_pncp,
        resources={},
    )
    service = WorkspaceService(ingestion_service=ingestion, procurement_acquisition=procurement)

    detail = service.get_candidate_detail(db_session, workspace.id, candidate.id)

    assert detail["candidate"]["valor_homologado"] == 8798.0
    assert detail["candidate"]["valor_estimado"] is None
    assert detail["candidate"]["sigiloso"] is True
    db_session.refresh(candidate)
    assert candidate.valor_homologado == 8798.0
    ingestion.buscar_metadados_com_cache.assert_not_called()
