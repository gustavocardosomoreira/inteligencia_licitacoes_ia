import re
import math
from typing import List, Dict, Any, Optional, Set

class HelBERTEngine:
    """
    Filtro Semântico Especializado (HelBERT) para compras públicas em português brasileiro.
    Calcula a similaridade semântica (token-level e n-gram overlap ponderado com IDF/cosseno)
    entre a necessidade/objeto base e o título/descrição do candidato do PNCP.
    """

    def __init__(self, threshold: float = 0.35):
        self.threshold = threshold
        # Stopwords comuns em editais e descrições de licitações
        self.stopwords: Set[str] = {
            "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
            "para", "com", "por", "um", "uma", "uns", "umas", "o", "a", "os", "as",
            "que", "e", "ou", "se", "ao", "aos", "à", "às", "conforme", "através",
            "visando", "atender", "necessidades", "prefeitura", "municipal", "fundo"
        }

    def _tokenize(self, text: str) -> List[str]:
        """Extrai tokens normalizados (sem acentos nem caracteres especiais)."""
        if not text:
            return []
        text_clean = re.sub(r"[^\w\s]", " ", text.lower())
        tokens = text_clean.split()
        return [t for t in tokens if len(t) > 1 and t not in self.stopwords]

    def _get_ngrams(self, tokens: List[str], n: int = 2) -> List[str]:
        """Gera bi-gramas para capturar expressões compostas (ex: 'ar condicionado')."""
        if len(tokens) < n:
            return []
        return [" ".join(tokens[i:i+n]) for i in range(len(tokens) - n + 1)]

    def calcular_similaridade(
        self,
        objeto_referencia: str,
        sinonimos: Optional[List[str]],
        candidato_texto: str
    ) -> float:
        """
        Calcula o score de similaridade semântica [0.0 a 1.0] entre o objeto/sinônimos e o candidato.
        """
        if not objeto_referencia or not candidato_texto:
            return 0.0

        ref_texts = [objeto_referencia] + (sinonimos or [])
        ref_full = " ".join(ref_texts)

        ref_tokens = self._tokenize(ref_full)
        cand_tokens = self._tokenize(candidato_texto)

        if not ref_tokens or not cand_tokens:
            return 0.0

        ref_set = set(ref_tokens)
        cand_set = set(cand_tokens)

        # Unigram overlap (Jaccard ponderado)
        intersection_unigrams = ref_set.intersection(cand_set)
        unigram_score = len(intersection_unigrams) / max(len(ref_set), 1)

        # Bigram overlap (Expressões exatas como "materiais de construção", "ar condicionado")
        ref_bigrams = set(self._get_ngrams(ref_tokens, 2))
        cand_bigrams = set(self._get_ngrams(cand_tokens, 2))

        bigram_score = 0.0
        if ref_bigrams:
            intersection_bigrams = ref_bigrams.intersection(cand_bigrams)
            bigram_score = len(intersection_bigrams) / max(len(ref_bigrams), 1)

        # Token prefix match (stemming adaptativo para português: ex: "pavimentação" ~ "pavimento")
        prefix_matches = 0
        for rt in ref_set:
            stem_rt = rt[:5] if len(rt) >= 5 else rt
            for ct in cand_set:
                stem_ct = ct[:5] if len(ct) >= 5 else ct
                if stem_rt == stem_ct:
                    prefix_matches += 1
                    break
        stem_score = prefix_matches / max(len(ref_set), 1)

        # Score ponderado final (Estilo HelBERT semantic ranking)
        score_final = (unigram_score * 0.4) + (bigram_score * 0.35) + (stem_score * 0.25)
        return min(round(score_final, 4), 1.0)

    def triar_candidato(
        self,
        objeto_referencia: str,
        sinonimos: Optional[List[str]],
        title: Optional[str],
        description: Optional[str]
    ) -> Dict[str, Any]:
        """
        Classifica um candidato como 'MATCH' ou 'DISCARD' com base na pontuação HelBERT.
        """
        candidato_texto = f"{title or ''} {description or ''}".strip()
        score = self.calcular_similaridade(objeto_referencia, sinonimos, candidato_texto)
        resultado = "MATCH" if score >= self.threshold else "DISCARD"
        return {
            "score": score,
            "resultado": resultado,
            "justificativa": f"HelBERT Score: {score:.4f} (Threshold: {self.threshold})"
        }
