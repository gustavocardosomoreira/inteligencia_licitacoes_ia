from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
from app.db.base import _utcnow

Base = declarative_base()


class CacheContratacao(Base):
    __tablename__ = "cache_contratacoes"

    __table_args__ = (
        UniqueConstraint("numero_controle_pncp", "source_type", name="uq_cache_contratacao_ncp_source"),
    )

    id = Column(Integer, primary_key=True, index=True)
    numero_controle_pncp = Column(String, index=True)
    source_type = Column(String, default="metadata")  # "metadata", "arquivos", "atas", "contratos"
    dados_json = Column(String)  # JSON serializado retornado pela API
    cache_version = Column(Integer, nullable=True)
    cache_state = Column(String, nullable=True)
    cache_fetched_at = Column(DateTime(timezone=True), nullable=True)
    cache_attempted_at = Column(DateTime(timezone=True), nullable=True)
    cache_is_empty = Column(Boolean, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

class CacheArquivo(Base):
    __tablename__ = "cache_arquivos"

    id = Column(Integer, primary_key=True, index=True)
    numero_controle_pncp = Column(String, index=True)
    id_documento = Column(Integer)
    nome_arquivo = Column(String)
    caminho_disco = Column(String)
    download_date = Column(DateTime(timezone=True), default=_utcnow)

class LLMProvider(Base):
    __tablename__ = "llm_providers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    model = Column(String, nullable=False)
    api_key = Column(String, nullable=True)
    api_base = Column(String, nullable=True)
    input_token_limit = Column(Integer, nullable=True)
    output_token_limit = Column(Integer, nullable=True)
    monthly_cost_limit = Column(Float, nullable=True)
    timeout = Column(Integer, nullable=True, default=30)
    retries = Column(Integer, nullable=True, default=1)
    max_retries = Column(Integer, nullable=True, default=3)
    base_backoff_seconds = Column(Float, nullable=True, default=1.0)
    circuit_state = Column(String, nullable=False, default="closed")
    circuit_failure_count = Column(Integer, nullable=False, default=0)
    circuit_last_failure_at = Column(DateTime(timezone=True), nullable=True)
    circuit_opened_at = Column(DateTime(timezone=True), nullable=True)
    enabled = Column(Boolean, default=True)
    priority = Column(Integer, default=0)
    tier = Column(String, default="any")  # "maestro", "worker", or "any"


class LLMCallLog(Base):
    __tablename__ = "llm_call_logs"

    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, index=True, nullable=True)
    model = Column(String, nullable=False)
    attempt = Column(Integer, nullable=False)
    status = Column(String, nullable=False)  # "pending", "success", "failed"
    error = Column(String, nullable=True)
    prompt_tokens = Column(Integer, nullable=True)
    completion_tokens = Column(Integer, nullable=True)
    estimated_cost = Column(Float, nullable=True)
    latency = Column(Float, nullable=True)
    timestamp = Column(DateTime(timezone=True), default=_utcnow)

class WorkflowProgress(Base):
    __tablename__ = "workflow_progress"

    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, unique=True, index=True, nullable=False)
    current_step = Column(String, nullable=False)  # "criteria", "triage", "completed"
    total_items = Column(Integer, default=0)
    processed_items = Column(Integer, default=0)
    status = Column(String, nullable=False)  # "running", "paused", "completed", "error"
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

