import os
import tempfile
from urllib.parse import quote

import pytest

# Set DATABASE_URL before any app modules are imported. Ordinary tests stay on
# SQLite; the PostgreSQL sleep-transition suite opts into its disposable Railway
# database explicitly without changing production/test defaults.
sleep_test_url = os.environ.get("POSTGRES_SLEEP_TEST_URL")
if not sleep_test_url and os.environ.get("POSTGRES_SLEEP_USE_RAILWAY_PROXY") == "1":
    sleep_database = os.environ.get("POSTGRES_SLEEP_DB_NAME", "sleep_stage3_20261121")
    sleep_user = quote(os.environ["POSTGRES_USER"], safe="")
    sleep_password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
    sleep_host = os.environ["RAILWAY_TCP_PROXY_DOMAIN"]
    sleep_port = os.environ["RAILWAY_TCP_PROXY_PORT"]
    sleep_test_url = (
        f"postgresql://{sleep_user}:{sleep_password}@"
        f"{sleep_host}:{sleep_port}/{sleep_database}"
    )
    os.environ["POSTGRES_SLEEP_TEST_URL"] = sleep_test_url

os.environ["DATABASE_URL"] = sleep_test_url or "sqlite://"
if sleep_test_url:
    sleep_storage = os.path.join(tempfile.gettempdir(), "inteligencia-licitacoes-pg-sleep")
    os.makedirs(sleep_storage, exist_ok=True)
    os.environ.setdefault("AGY_STORAGE_DIR", sleep_storage)

from tests.mocks import RouterLLM, MockCompiledGraph, MockMemorySaver


@pytest.fixture
def valid_models_config():
    return [
        {"model": "gemini/gemini-1.5-flash", "api_key": "gemini-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"},
        {"model": "openai/gpt-4o", "api_key": "openai-key"}
    ]


@pytest.fixture
def mock_router(valid_models_config):
    return RouterLLM(models_config=valid_models_config)


@pytest.fixture
def mock_workflow(mock_router):
    return MockCompiledGraph(router=mock_router)


@pytest.fixture
def qualitative_assessment():
    """Seed a recorded qualitative judgment for projection/HTTP tests."""
    from app.domain.maestro_acervo import reference_item_id
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core import ReferentialRevisionService

    def record(service, db, workspace_id, observation_id, revision, target,
               *, use="principal", relation="mesma_base", supersedes=None):
        scale = ReferentialRevisionService(CandidateDecisionService()).comparability_scale(
            db, workspace_id, revision,
        )
        return service.assess_qualitative(
            db, workspace_id, observation_id,
            referential_revision=revision, reference_target_key=target,
            evaluation={
                "observacao": observation_id,
                "alvo": reference_item_id(workspace_id, target),
                "escala": scale["referencia"], "grau": "Alta",
                "justificativa": "Objeto e unidade conferidos.",
                "uso": use, "justificativa_uso": "Seleção explícita no teste.",
                "dimensoes": [], "diferencas": [],
                "unidade_compreendida": True, "relacao_base": relation,
            },
            supersedes=supersedes,
        )
    return record


@pytest.fixture(scope="session", autouse=True)
def mock_background_scheduler():
    """Prevents the background thread from running and locking the database during tests."""
    from unittest.mock import patch
    with patch("app.services.scheduler.scheduler.start"), \
         patch("app.services.scheduler.scheduler.wake"), \
         patch("app.services.scheduler.scheduler.stop"):
        yield
