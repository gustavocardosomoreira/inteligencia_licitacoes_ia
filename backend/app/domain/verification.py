from typing import List, Optional

from pydantic import BaseModel
from app.services.evidence_verification import (
    DEFAULT_EVIDENCE_QUOTE_VERIFIER,
    normalize_evidence_text,
)

class VerificationResult(BaseModel):
    verified: bool
    pagina: Optional[int] = None
    match_details: Optional[str] = None

class ItemExtraido(BaseModel):
    descricao: str
    quantidade: Optional[float] = None
    unidade: Optional[str] = None
    valor_unitario: Optional[float] = None
    valor_total: Optional[float] = None
    modo_adjudicacao: Optional[str] = "Por Item"
    item_key: Optional[str] = None
    evidence_quote: str
    verificado: bool = False
    pagina: Optional[int] = None

def _normalize_text(text: str) -> str:
    return normalize_evidence_text(text)


def _verificar_evidencia(quotes: List[str], pdf_text: str | dict) -> List[VerificationResult]:
    return [
        VerificationResult(
            verified=decision.verified,
            pagina=decision.page,
            match_details=decision.details,
        )
        for decision in (
            DEFAULT_EVIDENCE_QUOTE_VERIFIER.verify(quote, pdf_text)
            for quote in quotes
        )
    ]

