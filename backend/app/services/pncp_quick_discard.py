"""
PNCP Quick Discard — Fast rejection of irrelevant PNCP candidates.

Implements T11 from the maestro-logic epic (#75).
Performs lightweight checks to quickly reject candidates that clearly
don't match the workspace criteria before expensive deep analysis.

Refs: #75 [maestro-logic] T11: PNCP Quick Discard
"""
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Literal

logger = logging.getLogger(__name__)


@dataclass
class QuickDiscardResult:
    """Result of quick discard analysis for a single candidate."""
    candidate_id: int
    title: str
    discarded: bool
    razoes: List[str] = field(default_factory=list)
    score_rapido: float = 0.0  # 0-100, only set if not discarded


@dataclass
class QuickDiscardReport:
    """Report from batch quick discard analysis."""
    total_analisados: int
    descartados: int
    mantidos: int
    resultados: List[QuickDiscardResult]
    razoes_comuns: List[str] = field(default_factory=list)


# ── Rejection Thresholds ──────────────────────────────────────────────────

# Keywords that indicate clearly different domain (NOT procurement modality)
# These are terms from completely unrelated domains that should trigger discard
_KEYWORDS_IRRELEVANT = [
    "medicamentos hospitalares",  # Medical domain
    "veículos automotores",       # Automotive domain
    "softwares de gestão",        # IT domain (generic)
    "alimentos perecíveis",       # Food service domain
    "material hospitalar",        # Medical domain
    "equipamentos médicos",       # Medical domain
]

# Price mismatch thresholds (percentage)
_PRECO_TOLERANCIA_ALTA = 0.5  # 50% above reference
_PRECO_TOLERANCIA_BAIXA = 0.3  # 30% below reference (suspiciously cheap)

# Minimum score threshold for quick pass
_SCORE_MINIMO = 30.0


def verificar_relevancia_rapida(
    candidate_title: str,
    candidate_descricao: str,
    criterios: Dict[str, Any],
) -> List[str]:
    """
    Quick relevance check against workspace criteria.
    Returns list of rejection reasons (empty if candidate passes).
    """
    razoes = []
    texto = f"{candidate_title} {candidate_descricao}".lower()

    # Check for irrelevant keywords
    for kw in _KEYWORDS_IRRELEVANT:
        if kw in texto:
            razoes.append(f"Contém termo irrelevante: '{kw}'")

    # Check object type mismatch
    tipo_objeto = criterios.get("tipo_objeto", "").lower()
    if tipo_objeto and tipo_objeto not in texto:
        razoes.append(f"Tipo de objeto '{tipo_objeto}' não encontrado no título/descrição")

    # Check UF (state) mismatch
    ufs = criterios.get("ufs", [])
    if ufs:
        uf_match = any(uf.lower() in texto for uf in ufs)
        if not uf_match:
            razoes.append(f"UF(s) {ufs} não encontrada no título/descrição")

    return razoes


def verificar_preco_rapido(
    candidate_preco: Optional[float],
    preco_referencia: Optional[float],
) -> List[str]:
    """
    Quick price check against reference price.
    Returns list of rejection reasons (empty if price is acceptable).
    """
    razoes = []

    if candidate_preco is None or preco_referencia is None:
        return razoes  # Can't check price without reference

    if preco_referencia <= 0:
        return razoes

    diferenca = (candidate_preco - preco_referencia) / preco_referencia

    if diferenca > _PRECO_TOLERANCIA_ALTA:
        razoes.append(
            f"Preço {diferenca*100:.1f}% acima do referencial "
            f"(máx. {_PRECO_TOLERANCIA_ALTA*100:.0f}%)"
        )
    elif diferenca < -_PRECO_TOLERANCIA_BAIXA:
        razoes.append(
            f"Preço suspeitosamente baixo ({diferenca*100:.1f}% abaixo do referencial)"
        )

    return razoes


def verificar_score_rapido(
    candidate_data: Dict[str, Any],
    criterios: Dict[str, Any],
) -> float:
    """
    Calculate a quick relevance score (0-100) without LLM calls.
    Uses simple heuristics for fast screening.
    """
    score = 50.0  # Base score

    # Title match bonus
    title = candidate_data.get("title", "").lower()
    descricao = candidate_data.get("descricao", "").lower()
    texto = f"{title} {descricao}"

    # Check for key terms from criteria
    palavras_chave = criterios.get("palavras_chave", [])
    if palavras_chave:
        matches = sum(1 for p in palavras_chave if p.lower() in texto)
        score += min(30.0, matches * 10.0)

    # Check for object type match
    tipo_objeto = criterios.get("tipo_objeto", "").lower()
    if tipo_objeto and tipo_objeto in texto:
        score += 15.0

    # Check for UF match
    ufs = criterios.get("ufs", [])
    if ufs and any(uf.lower() in texto for uf in ufs):
        score += 10.0

    # Check price if available
    preco = candidate_data.get("preco")
    preco_ref = criterios.get("preco_referencia")
    if preco and preco_ref and preco_ref > 0:
        diferenca = abs(preco - preco_ref) / preco_ref
        if diferenca < 0.2:
            score += 15.0  # Close to reference
        elif diferenca < 0.5:
            score += 5.0   # Reasonable range

    return min(100.0, max(0.0, score))


class PNCPQuickDiscard:
    """
    Performs fast rejection of irrelevant PNCP candidates.

    Usage:
        discard = PNCPQuickDiscard()
        report = discard.analisar_rapido(candidates, criterios)
    """

    def analisar_rapido(
        self,
        candidates: List[Dict[str, Any]],
        criterios: Dict[str, Any],
        preco_referencia: Optional[float] = None,
    ) -> QuickDiscardReport:
        """
        Analyze candidates and quickly reject irrelevant ones.

        Args:
            candidates: List of candidate dicts with:
                - id, title, descricao, preco (optional)
            criterios: Workspace criteria for matching
            preco_referencia: Reference price for price checks

        Returns:
            QuickDiscardReport with discarded/maintained candidates
        """
        resultados = []
        razoes_counter = {}

        for cand in candidates:
            cid = cand.get("id", 0)
            title = cand.get("title", f"Candidato {cid}")
            descricao = cand.get("descricao", "")

            # Relevance check
            razoes = verificar_relevancia_rapida(title, descricao, criterios)

            # Price check
            preco_razoes = verificar_preco_rapido(
                cand.get("preco"), preco_referencia
            )
            razoes.extend(preco_razoes)

            # Quick score
            score = verificar_score_rapido(cand, criterios)

            # Determine if discarded
            discarded = len(razoes) > 0 or score < _SCORE_MINIMO

            # Count rejection reasons
            for razao in razoes:
                razoes_counter[razao] = razoes_counter.get(razao, 0) + 1

            resultados.append(QuickDiscardResult(
                candidate_id=cid,
                title=title,
                discarded=discarded,
                razoes=razoes,
                score_rapido=score,
            ))

        # Common rejection reasons (appearing in >30% of discarded)
        discarded_count = sum(1 for r in resultados if r.discarded)
        threshold = max(1, int(discarded_count * 0.3))
        razoes_comuns = [r for r, count in razoes_counter.items() if count >= threshold]

        return QuickDiscardReport(
            total_analisados=len(resultados),
            descartados=discarded_count,
            mantidos=len(resultados) - discarded_count,
            resultados=resultados,
            razoes_comuns=razoes_comuns,
        )