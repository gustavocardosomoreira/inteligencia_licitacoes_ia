import io
import zipfile
import json
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
from app.services.workspace_document_download import WorkspaceDocumentDownloadService
from app.workspace_core.service import WorkspaceCoreService


PARENT = "00394411000109-1-000042/2026"
ATA_1 = f"{PARENT}-000001"
ATA_2 = f"{PARENT}-000002"
DIRECT_CONTRACT = "00394411000109-2-000101/2026"
ATA_CONTRACT_1 = "00394411000109-2-000102/2026"
ATA_CONTRACT_2 = "00394411000109-2-000103/2026"


def _database():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


class _RelatedFilesAcquisition:
    def hydrate(self, _db, numero_controle_pncp, resources, **_kwargs):
        assert numero_controle_pncp == PARENT
        results = {}
        for resource in resources:
            ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
            data = self._data(ref)
            state = ResourceState.EMPTY if data == [] else ResourceState.FRESH
            results[ref.key] = ResourceResult(ref=ref, state=state, data=data)
        return HydrationResult(numero_controle_pncp=PARENT, resources=results)

    @staticmethod
    def _data(ref):
        if ref.kind == ResourceKind.CONTRATACAO_FILES:
            return [{"sequencialDocumento": 1, "titulo": "edital.pdf"}]
        if ref.kind == ResourceKind.ATA_ENTITIES:
            return [
                {"numeroControlePNCP": ATA_1},
                {"numeroControlePNCP": ATA_2},
            ]
        if ref.kind == ResourceKind.CONTRATO_ENTITIES:
            return [{"numeroControlePNCP": DIRECT_CONTRACT}]
        if ref.kind == ResourceKind.ATA_FILES:
            return [{"sequencialDocumento": 1, "titulo": f"{ref.entity_id}.pdf"}]
        if ref.kind == ResourceKind.ATA_CONTRACTS:
            return {
                ATA_1: [{"numeroControlePNCP": ATA_CONTRACT_1}],
                ATA_2: [{"numeroControlePNCP": ATA_CONTRACT_2}],
            }[ref.entity_id]
        if ref.kind == ResourceKind.CONTRATO_FILES:
            return [{"sequencialDocumento": 1, "titulo": f"{ref.entity_id}.pdf"}]
        raise AssertionError(f"unexpected resource {ref.key}")


class _RecordingDocuments:
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.refs = []

    def materialize(self, _db, ref):
        self.refs.append(ref)
        path = self.tmp_path / f"doc-{len(self.refs)}.pdf"
        path.write_bytes(f"document-{len(self.refs)}".encode())
        return str(path)


@pytest.mark.parametrize('scope', ['candidate', 'workspace'])
def test_zip_preserves_available_documents_when_one_download_fails(tmp_path, scope):
    db = _database()
    workspace = Workspace(id='ws-partial-zip', descricao_necessidade='Equipamentos', criterios_json='{}')
    candidate = WorkspaceCandidate(workspace_id=workspace.id, numero_controle_pncp=PARENT, title='Edital')
    db.add_all([workspace, candidate])
    db.commit()
    documents = _RecordingDocuments(tmp_path)
    materialize = documents.materialize

    def fail_one(db, ref):
        if ref.source_entity_id == ATA_1:
            raise RuntimeError('provider failed; secret must not be exposed')
        return materialize(db, ref)

    documents.materialize = fail_one
    service = WorkspaceDocumentDownloadService(
        workspace_core=WorkspaceCoreService(), procurement_acquisition=_RelatedFilesAcquisition(),
        procurement_documents=documents,
    )
    result = (service.download_candidate_files_zip(db, workspace.id, candidate.id)
              if scope == 'candidate' else service.download_all_files_zip(db, workspace.id))
    with zipfile.ZipFile(io.BytesIO(result[0])) as archive:
        omitted = json.loads(archive.read('omitted_files.json'))['omitted_files']
        assert len(archive.namelist()) == 6
        assert len(omitted) == 1
        assert 'secret' not in str(omitted)
        assert 'PNCP' in omitted[0]['reason']


def test_candidate_zip_preserves_internal_identity_for_repeated_document_sequences(tmp_path):
    db = _database()
    workspace = Workspace(
        id="ws-files-161",
        descricao_necessidade="Equipamentos",
        criterios_json="{}",
    )
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=PARENT,
        title="Edital",
        es_rank=1,
    )
    db.add_all([workspace, candidate])
    db.commit()

    documents = _RecordingDocuments(tmp_path)
    service = WorkspaceDocumentDownloadService(
        workspace_core=WorkspaceCoreService(),
        procurement_acquisition=_RelatedFilesAcquisition(),
        procurement_documents=documents,
    )

    result = service.download_candidate_files_zip(db, workspace.id, candidate.id)

    assert result is not None
    zip_bytes, _filename = result
    observed = {
        (ref.source.value, ref.source_entity_id, ref.document_id)
        for ref in documents.refs
    }
    assert observed == {
        ("contratacao", PARENT, 1),
        ("ata", ATA_1, 1),
        ("ata", ATA_2, 1),
        ("contrato", DIRECT_CONTRACT, 1),
        ("contrato", ATA_CONTRACT_1, 1),
        ("contrato", ATA_CONTRACT_2, 1),
    }
    assert len(documents.refs) == 6
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        assert len(archive.namelist()) == 6
