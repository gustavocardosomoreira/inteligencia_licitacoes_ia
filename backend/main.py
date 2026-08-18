import os
import logging
import subprocess
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.endpoints import router as api_router
from app.api.workspace_endpoints import router as workspace_router
from app.api.analysis_stream import router as analysis_stream_router
from app.db.session import inicializar_banco
from app.core.config import settings
from app.services.scheduler import scheduler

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

# Inicializa Alembic migrations e tabelas na inicialização do servidor
@app.on_event("startup")
def startup_event():
    # Run Alembic migrations before creating tables or starting the scheduler
    try:
        alembic_dir = os.path.join(os.path.dirname(__file__), "alembic")
        if os.path.isdir(alembic_dir):
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=os.path.dirname(__file__),
                check=True,
                capture_output=True,
                text=True,
            )
            logger.info("Alembic migrations applied successfully.")
    except subprocess.CalledProcessError as e:
        logger.error("Alembic migration failed: %s\n%s", e.stderr, e.stdout)
    except Exception as e:
        logger.error("Could not run Alembic migrations: %s", e)

    inicializar_banco()
    scheduler.start()

# Registra os endpoints no app
app.include_router(api_router)
app.include_router(workspace_router)
app.include_router(analysis_stream_router)


@app.get("/")
def read_root():
    return {"message": "API de Inteligência de Licitações IA operante."}

@app.get("/health")
def health_check():
    """Health check endpoint for Railway liveness/readiness probes."""
    return {
        "status": "ok",
        "version": app.version,
        "database": "postgresql",
    }

@app.on_event("shutdown")
def shutdown_event():
    scheduler.stop()
