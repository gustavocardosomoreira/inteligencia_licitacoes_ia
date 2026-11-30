import os
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.endpoints import router as api_router
from app.api.hydration_endpoints import router as hydration_router
from app.api.workspace_endpoints import router as workspace_router
from app.api.agui_endpoints import create_product_agui_router
from app.services.maestro_agui_runtime import MaestroAguiRuntime
from app.api.price_evidence_endpoints import router as price_evidence_router
from app.api.e2e_endpoints import router as e2e_router
from app.api.entry_preparation_endpoints import router as entry_preparation_router
from app.entry_preparation import entry_preparation_store
from app.entry_preparation.initial_discovery import initial_discovery_waker
from app.db.session import engine, inicializar_banco
from app.core.config import settings
from app.services.scheduler import scheduler
from app.services.maestro_agent import (
    AgentStorageConfigurationError,
    check_agy_storage_readiness,
    validate_agy_storage_configuration,
)

logger = logging.getLogger(__name__)

# Railway injects $PORT at runtime; default to 8000 for local development
PORT = int(os.environ.get("PORT", "8000"))

app = FastAPI(
    title="Inteligência de Licitações IA",
    description="API para pesquisa e análise de licitações via PNCP",
    version="0.3.0",
)

# Configuração de CORS para permitir que o Frontend (Vite) acesse a API
# Obtém a lista de origens configuradas por vírgula no ALLOWED_ORIGINS
allowed_origins = [origin.strip() for origin in settings.ALLOWED_ORIGINS.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize application data and background services. Schema migrations are
# handled once per deploy by Railway's preDeployCommand.
@app.on_event("startup")
def startup_event():
    # AGY conversation files are part of the durable resume contract.  Fail
    # before opening the service to traffic when Railway has no writable
    # persistent volume configured.
    validate_agy_storage_configuration()
    inicializar_banco()
    from app.db.session import SessionLocal
    from app.services.turn_activity import TurnActivityService

    recovery_db = SessionLocal()
    try:
        reconciled_turns = TurnActivityService(recovery_db).reconcile_orphaned_turns()
    finally:
        recovery_db.close()
    if reconciled_turns:
        logger.warning(
            "Reconciled %d orphaned workspace turn(s) after process restart.",
            reconciled_turns,
        )
    if os.environ.get("E2E_TEST_MODE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        scheduler.wake(reason="startup")
        initial_discovery_waker.wake_pending()

# Registra os endpoints no app
app.include_router(api_router)
app.include_router(hydration_router)
app.include_router(workspace_router)
maestro_agui_runtime = MaestroAguiRuntime()
app.state.maestro_agui_runtime = maestro_agui_runtime
app.include_router(create_product_agui_router(maestro_agui_runtime))
app.router.add_event_handler("shutdown", maestro_agui_runtime.close)
app.include_router(price_evidence_router)
app.include_router(e2e_router)
app.include_router(entry_preparation_router)


@app.get("/")
def read_root():
    return {"message": "API de Inteligência de Licitações IA operante."}

@app.get("/health")
def health_check():
    """Health check endpoint for Railway liveness/readiness probes."""
    deploy_sha = (
        os.environ.get("APP_COMMIT_SHA")
        or os.environ.get("RAILWAY_GIT_COMMIT_SHA")
        or "local"
    )
    try:
        check_agy_storage_readiness()
    except AgentStorageConfigurationError:
        logger.exception("AGY storage readiness check failed")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "version": app.version,
                "sha": deploy_sha,
                "database": "unknown",
                "agy_storage": "unavailable",
            },
        )

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Database readiness check failed")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "version": app.version,
                "sha": deploy_sha,
                "database": "unavailable",
                "agy_storage": "ready",
            },
        )

    return {
        "status": "ok",
        "version": app.version,
        "sha": deploy_sha,
        "database": "ready",
        "agy_storage": "ready",
    }

@app.on_event("shutdown")
def shutdown_event():
    if os.environ.get("E2E_TEST_MODE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        scheduler.stop()
    entry_preparation_store.close()
