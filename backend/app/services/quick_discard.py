"""
PNCP Quick Viability — deterministic advisory heuristics for candidates.

Evaluates candidates with fast, LLM-free rules and records an advisory
signal before deeper analysis. The result never removes a candidate from the
directory, never creates a user exclusion, and never decides report
eligibility. ``DiscardEvaluation.discard`` is retained as a compatibility
field name for the historical API; ``True`` means "attention advised".

Rules (in evaluation order):
  1. Status check — CANCELADA, ANULADA, REVOGADA, SUSPENSA → attention
  2. Date window — publication older than max_age_days → attention
  3. Closed proposal window — data_encerramento_proposta in the past → attention
  4. Object keyword mismatch — title/description share zero keywords
     with the user’s search query → attention
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Set

logger = logging.getLogger(__name__)

# PNCP status values that indicate the procurement is no longer active
# (normalized to uppercase for comparison)
_TERMINAL_STATUSES: Set[str] = {
    "CANCELADA",
    "ANULADA",
    "REVOGADA",
    "SUSPENSA",
    "CANCELADO",
    "ANULADO",
    "REVOGADO",
    "SUSPENSO",
    "DESERTA",
    "FRACASSADA",
    "INEXIGIVEL",
    "INEXIGÍVEL",
}

# Stop-words to strip from search queries before keyword matching
_STOP_WORDS: Set[str] = {
    "compra", "contratacao", "contratação", "empresa", "especializada",
    "prestacao", "prestação", "servicos", "serviços", "para", "festa",
    "cidade", "estado", "orgao", "órgão", "municipio", "município",
    "aquisicao", "aquisição", "projeto", "fornecimento", "tipo",
    "atraves", "através", "objeto", "processo", "licitacao", "licitação",
    "pregao", "pregão", "ata", "registro", "preco", "preço",
    "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "um", "uma", "uns", "umas", "o", "a", "os", "as", "e", "ou",
    "que", "com", "por", "se", "ao", "à", "pelo", "pela",
}


class DiscardReason(str, Enum):
    """Reasons why a candidate was discarded by the quick filter."""
    STATUS_TERMINAL = "status_terminal"
    DATE_EXPIRED = "date_expired"
    PROPOSAL_CLOSED = "proposal_closed"
    KEYWORD_MISMATCH = "keyword_mismatch"


@dataclass
class DiscardEvaluation:
    """Compatibility result for an advisory quick-viability evaluation."""
    discard: bool
    reason: Optional[DiscardReason] = None
    justification: Optional[str] = None


def _normalize_status(situacao: Optional[str]) -> Optional[str]:
    """Normalize a PNCP status string for comparison."""
    if not situacao:
        return None
    return situacao.strip().upper()


def _normalize_date(date_str: Optional[str]) -> Optional[datetime]:
    """Parse common PNCP date formats into datetime."""
    if not date_str:
        return None
    date_str = str(date_str).strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return None


def _extract_keywords(query: str) -> Set[str]:
    """Extract meaningful keywords from a search query."""
    words = re.findall(r"\b[a-zA-ZáéíóúãõâêîôûçÁÉÍÓÚÃÕÂÊÎÔÛÇ]{3,}\b", query.lower())
    return {w for w in words if w not in _STOP_WORDS}


def avaliar_descarte_rapido(
    *,
    situacao: Optional[str] = None,
    data_publicacao: Optional[str] = None,
    data_encerramento_proposta: Optional[str] = None,
    title: Optional[str] = None,
    description: Optional[str] = None,
    sigiloso: bool = False,
    arquivos_json: Optional[str] = None,
    query_text: Optional[str] = None,
    max_age_days: int = 180,
) -> DiscardEvaluation:
    """
    Evaluate a candidate against deterministic discard heuristics.

    All parameters are keyword-only for clarity. Callers should pass the
    candidate's fields directly to avoid coupling to the ORM model.

    Returns:
        DiscardEvaluation with discard=True and a reason if the candidate
        should be skipped, or discard=False if it should proceed to triage.
    """
    # Rule 1: Terminal status
    norm_status = _normalize_status(situacao)
    if norm_status and norm_status in _TERMINAL_STATUSES:
        return DiscardEvaluation(
            discard=True,
            reason=DiscardReason.STATUS_TERMINAL,
            justification=f"Situação PNCP '{situacao}' indica que a contratação não está mais ativa.",
        )

    # Rule 2: Date window — publication too old
    pub_date = _normalize_date(data_publicacao)
    if pub_date:
        cutoff = datetime.utcnow() - timedelta(days=max_age_days)
        if pub_date < cutoff:
            return DiscardEvaluation(
                discard=True,
                reason=DiscardReason.DATE_EXPIRED,
                justification=f"Publicação ({data_publicacao}) é anterior a {max_age_days} dias.",
            )

    # Rule 3: Proposal window closed
    enc_date = _normalize_date(data_encerramento_proposta)
    if enc_date and enc_date < datetime.utcnow():
        return DiscardEvaluation(
            discard=True,
            reason=DiscardReason.PROPOSAL_CLOSED,
            justification=f"Prazo de propostas encerrado em {data_encerramento_proposta}.",
        )

    # Rule 4: Object keyword mismatch (only if query is provided)
    if query_text:
        query_keywords = _extract_keywords(query_text)
        if query_keywords:
            candidate_text = f"{title or ''} {description or ''}".lower()
            if not any(kw in candidate_text for kw in query_keywords):
                return DiscardEvaluation(
                    discard=True,
                    reason=DiscardReason.KEYWORD_MISMATCH,
                    justification="Título/descrição não contém nenhuma palavra-chave da busca.",
                )

    # All checks passed — candidate is viable
    return DiscardEvaluation(discard=False)
