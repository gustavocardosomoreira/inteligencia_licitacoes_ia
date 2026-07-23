from sqlalchemy import Column, Integer, String, Float, DateTime, Text, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid

from app.db.models import Base

class Workspace(Base):
    __tablename__ = "workspaces"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    descricao_necessidade = Column(String, nullable=False)
    criterios_json = Column(Text, nullable=False)  # Serialized CriteriosBusca
    estimated_value_min = Column(Float, nullable=True)
    estimated_value_max = Column(Float, nullable=True)
    total_candidates = Column(Integer, default=0)
    status = Column(String, default="ready")  # "fetching", "ready", "archived"
    tipo_busca = Column(String, default="editais") # "editais", "atas", "ambos"
    auto_triage_enabled = Column(Boolean, default=False) # Auto-triagem contínua via SLM
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    candidates = relationship("WorkspaceCandidate", back_populates="workspace", cascade="all, delete-orphan")
    chats = relationship("WorkspaceChat", back_populates="workspace", cascade="all, delete-orphan")

class WorkspaceCandidate(Base):
    __tablename__ = "workspace_candidates"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    numero_controle_pncp = Column(String, nullable=False, index=True)
    title = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    valor_estimado = Column(Float, nullable=True)
    orgao_nome = Column(String, nullable=True)
    uf = Column(String, nullable=True)
    data_publicacao = Column(String, nullable=True)
    tipo_documento = Column(String, default="edital") # "edital" ou "ata"
    permite_adesao = Column(Boolean, nullable=True)   # Para Atas RP

    
    es_rank = Column(Integer, nullable=True)           # Initial rank position from PNCP
    semantic_similarity = Column(Float, nullable=True) # Cosine similarity score (0.0 to 1.0)
    blended_rank = Column(Float, nullable=True, index=True) # Computed composite sort key
    
    triagem_resultado = Column(String, nullable=True)     # "MATCH", "COMPLETO", "PARCIAL", "DISCARD"
    triagem_justificativa = Column(Text, nullable=True)  # Justificativa de triagem IA
    triagem_avaliado_em = Column(DateTime, nullable=True)
    
    user_flag = Column(String, nullable=True)          # "applicable", "unapplicable"
    user_flag_at = Column(DateTime, nullable=True)
    
    metadata_json = Column(Text, nullable=True)        # Cached metadados_contratacao
    metadata_fetched_at = Column(DateTime, nullable=True)
    arquivos_json = Column(Text, nullable=True)        # Cached list of attached files
    embedding_json = Column(Text, nullable=True)       # Vector embedding serialized as JSON list

    workspace = relationship("Workspace", back_populates="candidates")

class WorkspaceChat(Base):
    __tablename__ = "workspace_chats"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("workspace_candidates.id"), nullable=True)
    role = Column(String, nullable=False)               # "user", "assistant", "system"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    workspace = relationship("Workspace", back_populates="chats")
