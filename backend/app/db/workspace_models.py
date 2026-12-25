from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import deferred, relationship
import uuid

from app.db.base import _utcnow
from app.db.models import Base

class Workspace(Base):
    __tablename__ = "workspaces"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    descricao_necessidade = Column(String, nullable=False)
    display_title = Column(String, nullable=True)
    criterios_json = Column(Text, nullable=False)  # Serialized search/research criteria
    estimated_value_min = Column(Float, nullable=True)
    estimated_value_max = Column(Float, nullable=True)
    total_candidates = Column(Integer, default=0)
    status = Column(String, default="ready")  # "fetching", "ready", "archived"
    tipo_busca = Column(String, default="editais") # "editais", "atas", "ambos"
    llm_batch_enabled = Column(Boolean, default=False)   # Se ativado, agrupamento de chamadas LLM por lote
    llm_batch_size = Column(Integer, default=10)         # Quantidade de candidatos por prompt LLM em lote
    maestro_instructions = Column(Text, nullable=True)   # Prompt / instruções evoluídas do Maestro para o workspace
    maestro_instructions_updated_at = Column(DateTime, nullable=True) # Timestamp da última evolução do prompt do Maestro
    # Versioned, workspace-owned experiential memory projection. Case-specific
    # decisions remain in candidate/decision state and are never copied here.
    experiential_memory_json = Column(Text, nullable=True)
    sdk_conversation_id = Column(String, nullable=True)  # SDK Antigravity Conversation ID para rastreamento de sessão do Maestro
    sdk_storage_path = Column(String, nullable=True)  # Diretório persistente exato usado pelo armazenamento do SDK
    modo_operacao = Column(String, default="pesquisa_precos")  # "pesquisa_precos", "benchmarking"
    active_referential_revision = Column(String, nullable=True)
    analysis_criteria_version = deferred(Column(Integer, nullable=False, server_default=text("0")))
    hitl_state_json = Column(Text, nullable=True)       # Serialized HitlState JSON for stateless suspension
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    candidates = relationship("WorkspaceCandidate", back_populates="workspace", cascade="all, delete-orphan")
    discovery_occurrences = relationship(
        "CandidateDiscoveryOccurrence",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    chats = relationship("WorkspaceChat", back_populates="workspace", cascade="all, delete-orphan")
    conversations = relationship(
        "WorkspaceConversation", back_populates="workspace", cascade="all, delete-orphan"
    )
    turn_activities = relationship(
        "WorkspaceTurnActivity",
        back_populates="workspace",
        cascade="all, delete-orphan",
        order_by="WorkspaceTurnActivity.sequence",
    )
    turns = relationship(
        "WorkspaceTurn",
        back_populates="workspace",
        cascade="all, delete-orphan",
        order_by="WorkspaceTurn.started_at",
    )
    decision_states = relationship(
        "CandidateDecisionState",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    decision_events = relationship(
        "CandidateDecisionEvent",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    research_cohorts = relationship(
        "ResearchCohort",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    frozen_reports = relationship(
        "FrozenReport",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    referential_revisions = relationship(
        "ResearchReferentialRevision",
        back_populates="workspace",
        cascade="all, delete-orphan",
        order_by="ResearchReferentialRevision.sequence",
    )
    referential_draft = relationship(
        "ResearchReferentialDraft",
        back_populates="workspace",
        cascade="all, delete-orphan",
        uselist=False,
    )
    referential_confirmation_receipts = relationship(
        "ReferentialConfirmationReceipt", back_populates="workspace",
        cascade="all, delete-orphan",
    )
    entry_confirmation = relationship(
        "EntryConfirmationReceipt",
        back_populates="workspace",
        cascade="all, delete-orphan",
        uselist=False,
    )
    tool_populations = relationship(
        "WorkspaceToolPopulation",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )


class WorkspaceAnalysisCriteriaVersion(Base):
    """Immutable analysis criteria saved against a confirmed Referential."""

    __tablename__ = "workspace_analysis_criteria_versions"

    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    version = Column(Integer, primary_key=True)
    referential_revision = Column(String, nullable=False)
    text = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class WorkspaceToolPopulation(Base):
    """Frozen local browser population, independent of any research question."""

    __tablename__ = "workspace_tool_populations"

    id = Column(String(68), primary_key=True)
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    query_json = Column(Text, nullable=False)
    rows_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    workspace = relationship("Workspace", back_populates="tool_populations")


class WorkspaceExpansionReceipt(Base):
    """Durable receipt for one turn-scoped PNCP acquisition."""

    __tablename__ = "workspace_expansion_receipts"

    id = Column(String(68), primary_key=True)
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_json = Column(Text, nullable=False)
    result_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ResearchReferentialRevision(Base):
    """Immutable workspace-owned snapshot of one confirmed research need."""

    __tablename__ = "research_referential_revisions"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "revision_id",
            name="uq_research_referential_workspace_revision",
        ),
        UniqueConstraint(
            "workspace_id",
            "sequence",
            name="uq_research_referential_workspace_sequence",
        ),
        Index(
            "ix_research_referential_workspace_sequence",
            "workspace_id",
            "sequence",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_id = Column(String, nullable=False)
    sequence = Column(Integer, nullable=False)
    descricao_necessidade = Column(Text, nullable=False)
    criterios_json = Column(Text, nullable=False)
    confirmed_by = Column(String, nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    workspace = relationship("Workspace", back_populates="referential_revisions")


class ResearchReferentialDraft(Base):
    """Mutable proposal owned by a Workspace, separate from confirmed revisions."""

    __tablename__ = "research_referential_drafts"

    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    draft_id = Column(String, nullable=False, unique=True, default=lambda: str(uuid.uuid4()))
    base_revision_id = Column(String, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    descricao_necessidade = Column(Text, nullable=False)
    criterios_json = Column(Text, nullable=False)
    updated_by = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    workspace = relationship("Workspace", back_populates="referential_draft")


class ReferentialConfirmationReceipt(Base):
    """Immutable result of a Workspace-scoped explicit confirmation command."""

    __tablename__ = "referential_confirmation_receipts"

    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    command_id = Column(String(128), primary_key=True)
    draft_id = Column(String, nullable=False)
    base_revision_id = Column(String, nullable=False)
    draft_version = Column(Integer, nullable=False)
    revision_id = Column(String, nullable=False)
    changed = Column(Boolean, nullable=False)
    confirmed_by = Column(String, nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    workspace = relationship("Workspace", back_populates="referential_confirmation_receipts")


class EntryConfirmationReceipt(Base):
    """Durable idempotency receipt plus initial-discovery checkpoint for Home intake."""

    __tablename__ = "entry_confirmation_receipts"
    __table_args__ = (
        UniqueConstraint(
            "preparation_id",
            name="uq_entry_confirmation_preparation",
        ),
        UniqueConstraint(
            "idempotency_key_hash",
            name="uq_entry_confirmation_idempotency_key",
        ),
        UniqueConstraint(
            "workspace_id",
            name="uq_entry_confirmation_workspace",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    preparation_id = Column(String, nullable=False, index=True)
    idempotency_key_hash = Column(String(64), nullable=False)
    token_hash = Column(String(64), nullable=False)
    command_hash = Column(String(64), nullable=False)
    snapshot_hash = Column(String(64), nullable=False)
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    referential_revision = Column(String, nullable=False, default="rev-1")
    source_manifest_json = Column(Text, nullable=False, default="[]")
    discovery_plan_json = Column(Text, nullable=False)
    discovery_status = Column(String(20), nullable=False, default="pending")
    discovery_source = Column(String(20), nullable=True)
    discovery_term_index = Column(Integer, nullable=False, default=0)
    discovery_page = Column(Integer, nullable=False, default=1)
    discovery_consumed_editais = Column(Integer, nullable=False, default=0)
    discovery_consumed_atas = Column(Integer, nullable=False, default=0)
    discovery_error = Column(Text, nullable=True)
    discovery_lease_token = Column(String, nullable=True)
    discovery_lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

    workspace = relationship("Workspace", back_populates="entry_confirmation")


class WorkspaceCandidate(Base):
    __tablename__ = "workspace_candidates"
    __table_args__ = (
        Index(
            "uq_workspace_candidate_canonical_identity",
            "workspace_id",
            "numero_controle_pncp",
            unique=True,
            sqlite_where=text("merged_into_candidate_id IS NULL"),
            postgresql_where=text("merged_into_candidate_id IS NULL"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    merged_into_candidate_id = Column(
        Integer,
        ForeignKey("workspace_candidates.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    numero_controle_pncp = Column(String, nullable=False, index=True)
    title = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    valor_estimado = Column(Float, nullable=True)
    valor_homologado = Column(Float, nullable=True)
    sigiloso = Column(Boolean, default=False, nullable=True)
    orgao_nome = Column(String, nullable=True)
    uf = Column(String, nullable=True)
    data_publicacao = Column(String, nullable=True)
    tipo_documento = Column(String, default="edital") # "edital" ou "ata"
    permite_adesao = Column(Boolean, nullable=True)   # Para Atas RP
    data_encerramento_proposta = Column(String, nullable=True) # Prazo final para recebimento de propostas
    tem_resultado = Column(Boolean, default=False, nullable=True) # Indica se edital/item possui vencedor homologado
    situacao = Column(String, nullable=True)               # Status PNCP: ATIVA, CANCELADA, ANULADA, REVOGADA, SUSPENSA, DESERTA, FRACASSADA

    
    es_rank = Column(Integer, nullable=True)           # Initial rank position from PNCP
    semantic_similarity = Column(Float, nullable=True) # Cosine similarity score (0.0 to 1.0)
    metadata_json = Column(Text, nullable=True)        # Cached metadados_contratacao
    metadata_fetched_at = Column(DateTime(timezone=True), nullable=True)
    arquivos_json = Column(Text, nullable=True)        # Cached list of attached files
    extracoes_json = Column(Text, nullable=True)       # Persisted document extraction results
    embedding_json = Column(Text, nullable=True)       # Vector embedding serialized as JSON list

    atas_json = Column(Text, nullable=True)              # Cached list of ata file metadata (raw PNCP)
    atas_fetched_at = Column(DateTime(timezone=True), nullable=True)    # Timestamp of last ata fetch
    contratos_json = Column(Text, nullable=True)         # Cached list of contrato file metadata (raw PNCP)
    contratos_fetched_at = Column(DateTime(timezone=True), nullable=True) # Timestamp of last contrato fetch
    arquivos_fetched_at = Column(DateTime(timezone=True), nullable=True) # Timestamp of last arquivo metadata fetch

    # Análise Profunda Agêntica
    potencial_aprofundamento = Column(String, nullable=True) # "ALTO", "MÉDIO", "BAIXO" (Fase 1: Varredura Rápida)
    analise_profunda_json = Column(Text, nullable=True)     # Serialized ResultadoPesquisaMercado (Fase 2)
    analise_profunda_status = Column(String, nullable=True)   # "pending", "scanning", "analyzed"
    analise_profunda_updated_at = Column(DateTime(timezone=True), nullable=True) # Data/hora da última análise realizada
    raciocinio_comparacao = Column(Text, nullable=True)     # Serialized Chain-of-Thought component comparison
    duvidas_pendentes = Column(Text, nullable=True)         # Agent doubts/questions logged during extraction

    workspace = relationship("Workspace", back_populates="candidates")
    decision_states = relationship(
        "CandidateDecisionState",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    decision_events = relationship(
        "CandidateDecisionEvent",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    cohort_memberships = relationship(
        "ResearchCohortMember",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    discovery_occurrences = relationship(
        "CandidateDiscoveryOccurrence",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )


class CandidateDiscoveryOccurrence(Base):
    """Auditable PNCP hit that resolved to one canonical contratação candidate."""

    __tablename__ = "candidate_discovery_occurrences"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "candidate_id",
            "source_type",
            "source_entity_id",
            "query_text",
            name="uq_candidate_discovery_occurrence",
        ),
        Index(
            "ix_candidate_discovery_workspace_source_rank",
            "workspace_id",
            "source_type",
            "source_rank",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id = Column(
        Integer,
        ForeignKey("workspace_candidates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_type = Column(String(24), nullable=False)
    source_entity_id = Column(String, nullable=False)
    query_text = Column(Text, nullable=False)
    source_rank = Column(Integer, nullable=False)
    criteria_json = Column(Text, nullable=True)
    payload_json = Column(Text, nullable=True)
    discovered_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    workspace = relationship("Workspace", back_populates="discovery_occurrences")
    candidate = relationship(
        "WorkspaceCandidate",
        back_populates="discovery_occurrences",
    )


class WorkspaceChat(Base):
    __tablename__ = "workspace_chats"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "conversation_id",
            "client_message_id",
            name="uq_workspace_chat_client_message",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    conversation_id = Column(
        String, ForeignKey("workspace_conversations.id"), nullable=True, index=True
    )
    candidate_id = Column(Integer, ForeignKey("workspace_candidates.id"), nullable=True)
    role = Column(String, nullable=False)               # "user", "assistant", "system"
    content = Column(Text, nullable=False)
    reasoning = Column(Text, nullable=True)
    client_message_id = Column(String(160), nullable=True, index=True)
    delivery_state = Column(String(32), nullable=True)
    # Nullable keeps legacy history valid while new assistant messages retain
    # the exact durable turn that owns their activity projection.
    turn_id = Column(String, ForeignKey("workspace_turns.id"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    workspace = relationship("Workspace", back_populates="chats")
    conversation = relationship("WorkspaceConversation", back_populates="messages")
    turn = relationship("WorkspaceTurn")


class WorkspaceConversation(Base):
    """Durable AGY conversation belonging to exactly one workspace.

    A conversation owns its UI message projection and its AGY identity/storage
    target. Research data remains attached to ``Workspace`` and its candidates.
    ``conversation_id`` on ``WorkspaceChat`` starts nullable for safe migration
    of the former workspace-wide history, then is backfilled to the default
    conversation by the migration.
    """

    __tablename__ = "workspace_conversations"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    title = Column(String(120), nullable=False, default="Conversa Principal")
    sdk_conversation_id = Column(String, nullable=True)
    sdk_storage_path = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    workspace = relationship("Workspace", back_populates="conversations")
    messages = relationship(
        "WorkspaceChat", back_populates="conversation", cascade="all, delete-orphan"
    )
    turns = relationship(
        "WorkspaceTurn", back_populates="conversation", cascade="all, delete-orphan",
        order_by="WorkspaceTurn.started_at",
    )
    activities = relationship(
        "WorkspaceTurnActivity", back_populates="conversation", cascade="all, delete-orphan",
        order_by="WorkspaceTurnActivity.sequence",
    )
    steering = relationship(
        "WorkspaceTurnSteering", back_populates="conversation", cascade="all, delete-orphan",
        order_by="WorkspaceTurnSteering.sequence",
    )


class WorkspaceConversationLease(Base):
    """Database-visible lease for one durable AGY conversation."""

    __tablename__ = "workspace_conversation_leases"

    workspace_id = Column(String, ForeignKey("workspaces.id"), primary_key=True)
    conversation_id = Column(String, primary_key=True, nullable=False)
    lease_token = Column(String, nullable=False, index=True)
    acquired_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class WorkspaceTurn(Base):
    """Durable lifecycle envelope for one assistant turn."""

    __tablename__ = "workspace_turns"
    __table_args__ = (
        Index("ix_workspace_turns_workspace_started", "workspace_id", "started_at"),
        Index("ix_workspace_turns_conversation", "workspace_id", "conversation_id"),
        UniqueConstraint(
            "parent_turn_id",
            "sdk_trajectory_id",
            name="uq_workspace_turns_parent_sdk_trajectory",
        ),
    )

    id = Column(String, primary_key=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    conversation_id = Column(
        String, ForeignKey("workspace_conversations.id"), nullable=True, index=True
    )
    started_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    execution_ready_at = Column(DateTime(timezone=True), nullable=True)
    outcome_status = Column(String, nullable=False, default="running")
    # A turn may be the main Maestro trajectory or one child trajectory
    # delegated by it.  These fields are application-owned identifiers and do
    # not expose the AGY protocol object or its private payload.
    parent_turn_id = Column(
        String, ForeignKey("workspace_turns.id"), nullable=True, index=True
    )
    trajectory_id = Column(String, nullable=True, index=True)
    trajectory_kind = Column(String, nullable=True, default="main")
    sdk_trajectory_id = Column(String, nullable=True)
    trajectory_label = Column(String, nullable=True)

    checkpoint_id = Column(String, nullable=True)
    checkpoint_question = Column(String, nullable=True)
    checkpoint_options_json = Column(Text, nullable=True)

    workspace = relationship("Workspace", back_populates="turns")
    conversation = relationship("WorkspaceConversation", back_populates="turns")
    parent = relationship(
        "WorkspaceTurn",
        remote_side=[id],
        back_populates="children",
    )
    children = relationship(
        "WorkspaceTurn",
        back_populates="parent",
        cascade="all, delete-orphan",
        order_by="WorkspaceTurn.started_at",
    )
    activities = relationship(
        "WorkspaceTurnActivity",
        back_populates="turn",
        cascade="all, delete-orphan",
        order_by="WorkspaceTurnActivity.sequence",
    )


class WorkspaceTurnSteering(Base):
    """Historical steering ledger and durable browser-queue admission."""

    __tablename__ = "workspace_turn_steering"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "idempotency_key",
            name="uq_workspace_turn_steering_idempotency",
        ),
        UniqueConstraint(
            "turn_id",
            "sequence",
            name="uq_workspace_turn_steering_sequence",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id = Column(
        String,
        ForeignKey("workspace_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    turn_id = Column(
        String, ForeignKey("workspace_turns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id = Column(String, nullable=True, index=True)
    message_id = Column(
        Integer, ForeignKey("workspace_chats.id", ondelete="CASCADE"), nullable=False, index=True
    )
    client_message_id = Column(String(160), nullable=False)
    sequence = Column(Integer, nullable=False)
    idempotency_key = Column(String(160), nullable=False)
    requested_delivery_policy = Column(String(32), nullable=False, default="auto")
    delivery_mode = Column(String(32), nullable=True)
    status = Column(String(32), nullable=False, default="pending")
    envelope_json = Column(Text, nullable=True)
    requested_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    applied_at = Column(DateTime(timezone=True), nullable=True)
    promoted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    conversation = relationship("WorkspaceConversation", back_populates="steering")
    turn = relationship("WorkspaceTurn")
    message = relationship("WorkspaceChat")


class WorkspaceTurnActivity(Base):
    """Safe, ordered UI/audit projection for one AGY workspace turn.

    This table intentionally stores only the normalized projection produced by
    ``TurnActivityService``.  Raw SDK chunks, tool arguments/results,
    provider metadata, credentials, and hidden reasoning never belong here.
    """

    __tablename__ = "workspace_turn_activities"
    __table_args__ = (
        UniqueConstraint(
            "turn_id",
            "step_id",
            name="uq_workspace_turn_activity_step",
        ),
        Index(
            "ix_workspace_turn_activities_workspace_turn",
            "workspace_id",
            "turn_id",
            "sequence",
        ),
        Index(
            "ix_workspace_turn_activities_conversation",
            "workspace_id",
            "conversation_id",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    conversation_id = Column(
        String, ForeignKey("workspace_conversations.id"), nullable=True, index=True
    )
    turn_id = Column(String, ForeignKey("workspace_turns.id"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    step_id = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    subagent_id = Column(String, nullable=True)
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    workspace = relationship("Workspace", back_populates="turn_activities")
    turn = relationship("WorkspaceTurn", back_populates="activities")
    conversation = relationship("WorkspaceConversation", back_populates="activities")
