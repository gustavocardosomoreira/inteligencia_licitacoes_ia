from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
import os

from app.db.models import Base
import app.db.workspace_models
from app.core.config import settings

# Determina a URL do banco de dados baseada nas configurações
if settings.DATABASE_URL:
    DATABASE_URL = settings.DATABASE_URL
    # Se for SQLite, cria as pastas pai automaticamente caso necessário
    if DATABASE_URL.startswith("sqlite:///"):
        # Extrai o caminho do arquivo sqlite da URL
        db_file_path = DATABASE_URL.replace("sqlite:///", "")
        # Em Windows/Linux, resolve o diretório pai do banco
        db_dir = os.path.dirname(db_file_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
else:
    # Caminho para o banco de dados SQLite local
    # Salvará o arquivo em inteligencia-licitacoes-ia/data/db/sqlite.db
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    DB_DIR = os.path.abspath(os.path.join(BASE_DIR, '..', 'data', 'db'))
    DB_PATH = os.path.join(DB_DIR, 'sqlite.db')
    
    # Garante que a pasta data/db/ exista fisicamente
    os.makedirs(DB_DIR, exist_ok=True)
    DATABASE_URL = f"sqlite:///{DB_PATH}"

# Cria o engine. O argumento check_same_thread=False é exigido pelo SQLite
# para permitir que múltiplas requisições do FastAPI usem a mesma conexão
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(DATABASE_URL, connect_args=connect_args)

# Cria a fábrica de sessões do banco de dados
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def inicializar_banco():
    """Cria as tabelas no banco de dados se elas não existirem e popula dados iniciais se necessário"""
    Base.metadata.create_all(bind=engine)
    
    # Safe migration for new columns on existing SQLite databases
    from sqlalchemy import text
    with engine.connect() as conn:
        for stmt in [
            "ALTER TABLE workspaces ADD COLUMN tipo_busca VARCHAR DEFAULT 'editais'",
            "ALTER TABLE workspaces ADD COLUMN auto_triage_enabled BOOLEAN DEFAULT 0",
            "ALTER TABLE workspaces ADD COLUMN llm_batch_enabled BOOLEAN DEFAULT 0",
            "ALTER TABLE workspaces ADD COLUMN llm_batch_size INTEGER DEFAULT 10",
            "ALTER TABLE workspace_candidates ADD COLUMN tipo_documento VARCHAR DEFAULT 'edital'",
            "ALTER TABLE workspace_candidates ADD COLUMN permite_adesao BOOLEAN",
            "ALTER TABLE workspace_candidates ADD COLUMN data_encerramento_proposta VARCHAR",
            "ALTER TABLE workspace_candidates ADD COLUMN tem_resultado BOOLEAN DEFAULT 0",
            "ALTER TABLE workspace_candidates ADD COLUMN triagem_resultado VARCHAR",
            "ALTER TABLE workspace_candidates ADD COLUMN triagem_justificativa VARCHAR",
            "ALTER TABLE workspace_candidates ADD COLUMN triagem_avaliado_em DATETIME",
            "ALTER TABLE workspace_candidates ADD COLUMN analise_profunda_json TEXT",
            "ALTER TABLE workspace_candidates ADD COLUMN analise_profunda_status VARCHAR",
            "ALTER TABLE workspace_candidates ADD COLUMN analise_profunda_updated_at DATETIME",
            "ALTER TABLE workspace_candidates ADD COLUMN valor_homologado FLOAT",
            "ALTER TABLE workspace_candidates ADD COLUMN sigiloso BOOLEAN DEFAULT 0",
            "ALTER TABLE workspaces ADD COLUMN maestro_instructions TEXT",
            "ALTER TABLE workspaces ADD COLUMN maestro_instructions_updated_at DATETIME",
            "ALTER TABLE workspaces ADD COLUMN hitl_state_json TEXT",
            "ALTER TABLE workspace_candidates ADD COLUMN raciocinio_comparacao TEXT",
            "ALTER TABLE workspace_candidates ADD COLUMN duvidas_pendentes TEXT",
            "ALTER TABLE llm_providers ADD COLUMN max_retries INTEGER DEFAULT 3",

            "ALTER TABLE llm_providers ADD COLUMN base_backoff_seconds FLOAT DEFAULT 1.0",
            "ALTER TABLE llm_providers ADD COLUMN circuit_state VARCHAR DEFAULT 'closed'",
            "ALTER TABLE llm_providers ADD COLUMN circuit_failure_count INTEGER DEFAULT 0",
            "ALTER TABLE llm_providers ADD COLUMN circuit_last_failure_at DATETIME",
            "ALTER TABLE llm_providers ADD COLUMN circuit_opened_at DATETIME",
            "ALTER TABLE llm_providers ADD COLUMN tier VARCHAR DEFAULT 'any'",
            "ALTER TABLE llm_call_logs ADD COLUMN estimated_cost FLOAT",
            "ALTER TABLE workspace_candidates ADD COLUMN atas_json TEXT",
            "ALTER TABLE workspace_candidates ADD COLUMN atas_fetched_at DATETIME",
            "ALTER TABLE workspace_candidates ADD COLUMN contratos_json TEXT",
            "ALTER TABLE workspace_candidates ADD COLUMN contratos_fetched_at DATETIME",
            "ALTER TABLE workspace_candidates ADD COLUMN arquivos_fetched_at DATETIME",
            "ALTER TABLE cache_contratacoes ADD COLUMN source_type VARCHAR DEFAULT 'metadata'",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_cache_contratacao_ncp_source ON cache_contratacoes (numero_controle_pncp, source_type)",
            "ALTER TABLE workspaces ADD COLUMN modo_operacao VARCHAR DEFAULT 'pesquisa_precos'",
        ]:

            try:
                conn.execute(text(stmt))
            except Exception:
                pass
        conn.commit()

    db: Session = SessionLocal()

    try:
        from app.db.models import LLMProvider
        if db.query(LLMProvider).count() == 0:
            default_providers = [
                LLMProvider(
                    name="Xiaomi MiMo (mimo-v2.5)",
                    model="xiaomi_mimo/mimo-v2.5",
                    api_key="",  # Editable in GUI / Stored in DB
                    enabled=True,
                    priority=0,
                    timeout=30,
                    retries=1
                ),
                LLMProvider(
                    name="xAI (Grok)",
                    model="xai/grok-4.5",
                    api_key="mock-grok-key",
                    enabled=True,
                    priority=1,
                    timeout=30,
                    retries=1
                ),
                LLMProvider(
                    name="Google AI Studio (Gemini Flash)",
                    model="gemini/gemini-1.5-flash",
                    api_key="",  # Editable in GUI
                    enabled=True,
                    priority=2,
                    timeout=30,
                    retries=1
                ),
                LLMProvider(
                    name="OpenRouter Qwen (Free)",
                    model="openrouter/qwen/qwen-2.5-72b-instruct:free",
                    api_key="",  # Editable in GUI
                    enabled=True,
                    priority=3,
                    timeout=30,
                    retries=1
                ),
                LLMProvider(
                    name="Ollama Local (llama3)",
                    model="ollama/llama3",
                    api_base="http://localhost:11434",
                    enabled=True,
                    priority=4,
                    timeout=30,
                    retries=1
                )
            ]
            db.bulk_save_objects(default_providers)
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"Erro ao inicializar/popular banco de dados: {e}")
    finally:
        db.close()

def get_db():
    """
    Função geradora (dependência) para obter uma sessão de banco de dados
    a cada requisição da API FastAPI e fechar após o uso.
    """
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
