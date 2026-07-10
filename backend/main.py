from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.endpoints import router as api_router
from app.db.session import inicializar_banco

app = FastAPI(
    title="Inteligência de Licitações IA",
    description="API para pesquisa e análise de licitações via PNCP",
    version="0.1.0",
)

# Configuração de CORS para permitir que o Frontend (Vite) acesse a API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Em produção, restringir para a URL do frontend
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Inicializa as tabelas do SQLite na inicialização do servidor
@app.on_event("startup")
def startup_event():
    inicializar_banco()

# Registra os endpoints no app
app.include_router(api_router)

@app.get("/")
def read_root():
    return {"message": "API de Inteligência de Licitações IA operante."}

@app.get("/health")
def health_check():
    return {"status": "ok"}
