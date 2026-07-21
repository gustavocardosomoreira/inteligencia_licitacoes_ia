import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from app.db.session import get_db, Base
from app.api.workspace_endpoints import get_workspace_service
from app.domain.models import ContratacaoPNCP
from app.services.workspace_service import WorkspaceService

from sqlalchemy.pool import StaticPool

@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    yield session
    session.close()

@pytest.fixture
def mock_ingestion():
    mock = MagicMock()
    mock.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-01-01",
            modalidade_id=1,
            uf="SP"
        )
    ]
    return mock

@pytest.fixture
def client(db_session, mock_ingestion):
    service = WorkspaceService(ingestion_service=mock_ingestion)

    def override_get_db():
        yield db_session

    def override_get_service():
        return service

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_workspace_service] = override_get_service
    
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()

def test_create_and_get_workspace_endpoints(client):
    # Create workspace
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    response = client.post("/api/workspace", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    ws_id = data["id"]
    assert data["descricao_necessidade"] == "Água mineral"

    # Get workspace details
    get_res = client.get(f"/api/workspace/{ws_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == ws_id

    # Get workspace candidates
    cands_res = client.get(f"/api/workspace/{ws_id}/candidates")
    assert cands_res.status_code == 200
    cands = cands_res.json()
    assert len(cands) == 1
    assert cands[0]["numero_controle_pncp"] == "00000000000191-1-000001/2026"

def test_flag_candidate_endpoint(client):
    # Create workspace first
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    cands_res = client.get(f"/api/workspace/{ws_id}/candidates")
    cand_id = cands_res.json()[0]["id"]

    # Flag candidate
    flag_res = client.post(f"/api/workspace/{ws_id}/flag", json={
        "candidate_id": cand_id,
        "user_flag": "applicable"
    })
    assert flag_res.status_code == 200
    assert flag_res.json()["user_flag"] == "applicable"

def test_update_criteria_endpoint(client):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    patch_res = client.patch(f"/api/workspace/{ws_id}/criteria", json={
        "criterios": {"objeto": "água potável"}
    })
    assert patch_res.status_code == 200
    assert "água potável" in patch_res.json()["criterios_json"]


def test_download_all_files_zip_endpoint(client, mock_ingestion):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    # Mock candidate file listing and download
    mock_file = MagicMock()
    mock_file.model_dump.return_value = {"id": 1, "titulo": "Edital.pdf", "url": "http://example.com/edital.pdf"}
    mock_ingestion.listar_arquivos.return_value = [mock_file]
    mock_ingestion.download_e_armazenar_arquivo.return_value = "/tmp/fake_edital.pdf"

    with patch("os.path.exists", return_value=True), \
         patch("zipfile.ZipFile.write"):
        dl_res = client.get(f"/api/workspace/{ws_id}/download-all-files")
        assert dl_res.status_code == 200
        assert dl_res.headers["content-type"] == "application/zip"


def test_download_candidate_files_zip_endpoint(client, mock_ingestion):
    payload = {
        "descricao_necessidade": "Água mineral",
        "criterios": {"objeto": "água mineral"},
        "max_pncp_results": 10
    }
    create_res = client.post("/api/workspace", json=payload)
    ws_id = create_res.json()["id"]

    cands_res = client.get(f"/api/workspace/{ws_id}/candidates")
    cand_id = cands_res.json()[0]["id"]

    # Mock candidate file listing and download
    mock_file = MagicMock()
    mock_file.model_dump.return_value = {"id": 1, "titulo": "Edital.pdf", "url": "http://example.com/edital.pdf"}
    mock_ingestion.listar_arquivos.return_value = [mock_file]
    mock_ingestion.download_e_armazenar_arquivo.return_value = "/tmp/fake_edital.pdf"

    with patch("os.path.exists", return_value=True), \
         patch("zipfile.ZipFile.write"):
        dl_res = client.get(f"/api/workspace/{ws_id}/candidate/{cand_id}/download-files")
        assert dl_res.status_code == 200
        assert dl_res.headers["content-type"] == "application/zip"
