from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum
from datetime import datetime

class TipoClassificacao(int, Enum):
    SIMPLES = 1
    COMPLEXO = 2
    OBRAS = 3

class ResultadoTriagemEnum(str, Enum):
    MATCH = "MATCH"
    COMPLETO = "COMPLETO"
    PARCIAL = "PARCIAL"
    DISCARD = "DISCARD"

class CriteriosBusca(BaseModel):
    objeto: str = Field(..., description="Objeto padronizado de busca.")
    sinonimos_tecnicos: List[str] = Field(default_factory=list, description="Lista de sinônimos técnicos.")
    tipo_classificacao: TipoClassificacao = Field(default=TipoClassificacao.SIMPLES, description="Tipo de complexidade.")
    criterio_completo: str = Field(default="", description="Descrição de escopo completo.")
    criterio_parcial: str = Field(default="", description="Descrição de escopo parcial aceitável.")

class ContratacaoPNCP(BaseModel):
    numero_controle_pncp: str
    orgao_nome: str
    unidade_nome: Optional[str] = None
    esfera_nome: Optional[str] = None
    uf: Optional[str] = None
    modalidade_id: int
    data_publicacao_pncp: str
    valorTotalEstimado: Optional[float] = None
    valorTotalHomologado: Optional[float] = None
    linkSistemaOrigem: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    data_encerramento_proposta: Optional[str] = None
    existe_resultado: Optional[bool] = False
    sigiloso: Optional[bool] = False
    resultados: Optional[List[dict]] = None
    itens: Optional[List[dict]] = None

class ResultadoTriagem(BaseModel):
    triagem_justificativa: str = Field(..., alias="analysis", description="Explicação da análise em 1 parágrafo curto.")
    triagem_resultado: ResultadoTriagemEnum = Field(..., alias="resultado", description="A classificação de triagem final.")

    @property
    def analysis(self) -> str:
        return self.triagem_justificativa

    @property
    def resultado(self) -> ResultadoTriagemEnum:
        return self.triagem_resultado

class ItemResultadoTriagemBatch(BaseModel):
    candidate_id: str = Field(..., description="ID do candidato fornecido no lote.")
    triagem_justificativa: str = Field(..., alias="analysis", description="Explicação da análise em 1 parágrafo curto.")
    triagem_resultado: ResultadoTriagemEnum = Field(..., alias="resultado", description="A classificação de triagem final.")

    @property
    def analysis(self) -> str:
        return self.triagem_justificativa

    @property
    def resultado(self) -> ResultadoTriagemEnum:
        return self.triagem_resultado

class ResultadoTriagemBatch(BaseModel):
    avaliacoes: List[ItemResultadoTriagemBatch] = Field(..., description="Lista contendo as avaliações de cada candidato do lote.")

class DocumentoLicitatorio(BaseModel):
    id: int
    nome_arquivo: str
    caminho_local: Optional[str] = None
    score_relevancia: int = 0
    baixado_em: Optional[datetime] = None

class LLMProviderSchema(BaseModel):
    id: Optional[int] = None
    name: str
    model: str
    api_key: Optional[str] = None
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

class LLMProviderOrderSchema(BaseModel):
    ids: List[int]

class LLMToggleSchema(BaseModel):
    enabled: bool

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
    numero_ata: Optional[str] = None
    objeto: str
    valor_estimado: Optional[float] = None
    valor_homologado: Optional[float] = None
    orgao_nome: str
    cnpj_orgao: Optional[str] = None
    uf: Optional[str] = None
    municipio: Optional[str] = None
    data_assinatura: Optional[str] = None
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
        return self.vigencia_inicio or self.data_assinatura or ""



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


class VerificationResult(BaseModel):
    verified: bool
    pagina: Optional[int] = None
    match_details: Optional[str] = None


class ItemExtraido(BaseModel):
    descricao: str = Field(..., description="Descrição do item extraído")
    quantidade: Optional[float] = Field(None, description="Quantidade estipulada")
    unidade: Optional[str] = Field(None, description="Unidade de medida")
    valor_unitario: Optional[float] = Field(None, description="Valor unitário")
    valor_total: Optional[float] = Field(None, description="Valor total")
    evidence_quote: str = Field(..., description="Trecho textual exato do documento fonte")
    verificado: bool = Field(False, description="Status da verificação programática do quote")
    pagina: Optional[int] = Field(None, description="Número da página (1-indexed) onde a evidência foi localizada")


