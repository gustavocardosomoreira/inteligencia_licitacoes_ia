"""
Schemas for PNCP Quick Discard (T11 / Issue #75).
Implements the Reason-First autoregressive schema ordering.
"""
from typing import List, Literal
from pydantic import BaseModel, Field


class AvaliacaoItem(BaseModel):
    """
    Avaliação individual de descarte de um candidato PNCP.
    A ordem dos campos é estritamente Reason-First para forçar o LLM
    a gerar a cadeia de raciocínio (Chain-of-Thought) antes da decisão booleana.
    """
    candidate_id: int = Field(description="ID único do candidato no banco de dados")
    reason: str = Field(description="Justificativa minuciosa e fundamentada da análise preliminar de pertinência")
    confidence: Literal["low", "medium", "high"] = Field(default="low", description="Nível de confiança da avaliação")
    is_irrelevant: bool = Field(description="Verdadeiro se o candidato deve ser descartado imediatamente por ser claramente irrelevante (0% match)")


class AvaliacaoLoteResponse(BaseModel):
    """
    Resposta estruturada do lote de avaliações (até 15 candidatos por requisição).
    """
    avaliacoes: List[AvaliacaoItem] = Field(description="Lista contendo exatamente uma avaliação por candidato fornecido")
