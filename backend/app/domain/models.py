from pydantic import BaseModel, Field
from typing import List, Literal, Optional
from datetime import datetime

class ContratacaoPNCP(BaseModel):
    numero_controle_pncp: str
    orgao_nome: str
    unidade_nome: Optional[str] = None
    esfera_nome: Optional[str] = None
    municipio: Optional[str] = None
    uf: Optional[str] = None
    modalidade_id: int
    modalidade_nome: Optional[str] = None
    data_publicacao_pncp: str
    data_atualizacao_pncp: Optional[str] = None
    srp: Optional[bool] = None
    valorTotalEstimado: Optional[float] = None
    valorTotalHomologado: Optional[float] = None
    linkSistemaOrigem: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    data_encerramento_proposta: Optional[str] = None
    existe_resultado: Optional[bool] = False
    sigiloso: Optional[bool] = False
    situacao: Optional[str] = None
    resultados: Optional[List[dict]] = None
    itens: Optional[List[dict]] = None

class DocumentoLicitatorio(BaseModel):
    id: int
    nome_arquivo: str
    caminho_local: Optional[str] = None
    score_relevancia: int = 0
    baixado_em: Optional[datetime] = None

class LLMProviderPublicSchema(BaseModel):
    id: Optional[int] = None
    name: str
    model: str
    api_base: Optional[str] = None
    input_token_limit: Optional[int] = None
    output_token_limit: Optional[int] = None
    monthly_cost_limit: Optional[float] = None
    timeout: Optional[int] = 30
    retries: Optional[int] = 1
    max_retries: Optional[int] = 3
    base_backoff_seconds: Optional[float] = 1.0
    circuit_state: Optional[str] = "closed"
    circuit_failure_count: Optional[int] = 0
    circuit_last_failure_at: Optional[datetime] = None
    circuit_opened_at: Optional[datetime] = None
    enabled: bool = True
    priority: int = 0
    tier: Optional[str] = "any"  # "maestro", "worker", or "any"


    class Config:
        from_attributes = True


class LLMProviderSchema(LLMProviderPublicSchema):
    api_key: Optional[str] = None

class LLMProviderOrderSchema(BaseModel):
    ids: List[int]

class LLMToggleSchema(BaseModel):
    enabled: bool


class AGYProviderProbeRequest(BaseModel):
    rounds: Literal[1, 5] = 1

class LLMUsagePeriodSchema(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost: float = 0.0
    call_count: int = 0

class LLMUsageSummarySchema(BaseModel):
    today: LLMUsagePeriodSchema = Field(default_factory=LLMUsagePeriodSchema)
    week: LLMUsagePeriodSchema = Field(default_factory=LLMUsagePeriodSchema)
    month: LLMUsagePeriodSchema = Field(default_factory=LLMUsagePeriodSchema)

class LLMProviderStatusSchema(BaseModel):
    id: int
    name: str
    model: str
    enabled: bool
    priority: int
    circuit_state: str = "closed"
    circuit_failure_count: int = 0
    circuit_cooldown_remaining: Optional[float] = None
    rate_limited: bool = False
    rate_limit_reason: Optional[str] = None
    rate_limit_remaining_seconds: Optional[float] = None
    usage: LLMUsageSummarySchema = Field(default_factory=LLMUsageSummarySchema)
    last_call: Optional[dict] = None
    dashboard_url: Optional[str] = None

class LLMStatusResponseSchema(BaseModel):
    providers: List[LLMProviderStatusSchema]

class AtaRegistroPrecoPNCP(BaseModel):
    numero_controle_pncp_ata: str
    numero_controle_pncp_compra: Optional[str] = None
    sequencial_compra: Optional[int] = None
    sequencial_ata: Optional[int] = None
    numero_ata: Optional[str] = None
    objeto: str
    valor_estimado: Optional[float] = None
    valor_homologado: Optional[float] = None
    orgao_nome: str
    modalidade_nome: Optional[str] = None
    cnpj_orgao: Optional[str] = None
    uf: Optional[str] = None
    municipio: Optional[str] = None
    data_assinatura: Optional[str] = None
    data_publicacao_pncp_ata: Optional[str] = None
    data_atualizacao: Optional[str] = None
    vigencia_inicio: Optional[str] = None
    vigencia_fim: Optional[str] = None
    cancelado: bool = False
    situacao: Optional[str] = None
    permite_adesao: Optional[bool] = None

    @property
    def numero_controle_pncp(self) -> str:
        return self.numero_controle_pncp_ata

    @property
    def title(self) -> str:
        return f"Ata de RP nº {self.numero_ata or ''} - {self.orgao_nome}"

    @property
    def description(self) -> str:
        return self.objeto

    @property
    def data_publicacao_pncp(self) -> str:
        return (
            self.data_publicacao_pncp_ata
            or self.vigencia_inicio
            or self.data_assinatura
            or ""
        )



class ArquivoPNCP(BaseModel):
    id: int
    titulo: str
    url: Optional[str] = None
    tipo_documento_id: Optional[int] = None
    tipo_documento_nome: Optional[str] = None
    sequencial_documento: Optional[int] = None


class ValorExtraido(BaseModel):
    descricao_item: str = Field(..., description="Descrição resumida do item precificado")
    quantidade: Optional[float] = Field(None, description="Quantidade total estipulada")
    unidade: Optional[str] = Field(None, description="Unidade de medida (un, serv, m², etc.)")
    valor_unitario: Optional[float] = Field(None, description="Valor estimado unitário")
    valor_total: Optional[float] = Field(None, description="Valor estimado total do item")
    referencia_clausula: Optional[str] = Field(None, description="Trecho/cláusula/anexo de onde o valor foi extraído")


class ResultadoPesquisaMercado(BaseModel):
    escopo_contratado: str = Field(..., description="Resumo do escopo em 2-3 frases")
    especificacoes_tecnicas: List[str] = Field(default_factory=list, description="Especificações chave que impactam preço")
    valores_encontrados: bool = Field(..., description="True se o documento contém valores monetários explicitados")
    valores_em_anexo_externo: bool = Field(default=False, description="True se a planilha é anexo não incluído no texto")
    itens_precificados: List[ValorExtraido] = Field(default_factory=list)
    valor_global_estimado: Optional[float] = Field(None, description="Valor global consolidado se houver")
    regime_execucao: Optional[str] = Field(None, description="Regime de execução (empreitada global, unitário, etc.)")
    vigencia_meses: Optional[int] = Field(None, description="Duração do contrato em meses")
    observacoes: Optional[str] = Field(None, description="Ressalvas, premissas ou incompatividades")
    compatibilidade_referencia: str = Field(..., description="ALTA | MÉDIA | BAIXA - grau de comparabilidade com o objeto referência")

