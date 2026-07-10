from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()

class CacheContratacao(Base):
    __tablename__ = "cache_contratacoes"

    id = Column(Integer, primary_key=True, index=True)
    numero_controle_pncp = Column(String, unique=True, index=True)
    dados_json = Column(String)  # Armazenará o JSON serializado retornado pela API
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class CacheArquivo(Base):
    __tablename__ = "cache_arquivos"

    id = Column(Integer, primary_key=True, index=True)
    numero_controle_pncp = Column(String, index=True)
    id_documento = Column(Integer)
    nome_arquivo = Column(String)
    caminho_disco = Column(String)
    download_date = Column(DateTime, default=datetime.utcnow)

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
    enabled = Column(Boolean, default=True)
    priority = Column(Integer, default=0)
