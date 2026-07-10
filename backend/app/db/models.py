from sqlalchemy import Column, Integer, String, Float, DateTime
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
