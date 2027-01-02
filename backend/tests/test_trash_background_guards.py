from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.entry_preparation.initial_discovery import InitialDiscoveryService
from app.services.workspace_document_export import WorkspaceDocumentExportService, DocumentExportSelectionInvalid
from app.workspace_core.service import WorkspaceCoreService


def test_trashed_workspace_rejects_new_work_and_hydration():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Workspace(id="w", descricao_necessidade="x", criterios_json="{}", deleted_at=datetime.now(timezone.utc)))
    db.add(WorkspaceCandidate(id=1, workspace_id="w", numero_controle_pncp="pncp"))
    db.commit()
    core = WorkspaceCoreService()
    assert core.get_workspace(db, "w") is None
    assert core.background_workspace_order(db) == []
    assert list(core.background_candidate_batches(db, "w")) == []
    assert not core.apply_background_hydration(db, "w", 1, {})
    discovery = InitialDiscoveryService(core, gateway=None)
    assert discovery._claim(db, "w") is None
    with pytest.raises(ValueError):
        discovery.retry(db, "w")
    with pytest.raises(DocumentExportSelectionInvalid):
        WorkspaceDocumentExportService().create_export(db, "w", scope="selected", candidate_ids=[1])
    db.close()
    engine.dispose()
