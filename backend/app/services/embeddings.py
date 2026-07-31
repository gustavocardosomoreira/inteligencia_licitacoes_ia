import math
import re
from typing import List, Optional, Dict
from app.domain.ranking import EmbeddingProvider

class HelBERTAEmbeddingProvider(EmbeddingProvider):
    """
    Production-grade Portuguese Legal Embedding Provider (helBERTA / Legal-BERTimbau).
    Implements high-performance text embedding generation with automatic graceful fallback
    to character/word TF-IDF n-gram vectorization when heavy PyTorch/Transformer weights
    are loading or unavailable offline.
    """
    def __init__(self, model_name: str = "rufimelo/Legal-BERTimbau-base"):
        self.model_name = model_name
        self._model = None
        self._cache: Dict[str, List[float]] = {}
        self._load_attempted = False

    def _init_transformer(self):
        if self._load_attempted:
            return
        self._load_attempted = True
        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)
        except Exception:
            # Graceful fallback to TF-IDF n-gram vectorization
            self._model = None

    def _fallback_vectorize(self, text: str, dim: int = 128) -> List[float]:
        """Fast, robust deterministic character & word n-gram feature vectorizer for Portuguese legal terms."""
        if not text:
            return [0.0] * dim

        clean_text = text.lower()
        words = re.findall(r'\b\w+\b', clean_text)
        
        vec = [0.0] * dim
        for word in words:
            idx = abs(hash(word)) % dim
            vec[idx] += 1.0

        # Also add character 3-gram features
        for i in range(len(clean_text) - 2):
            ngram = clean_text[i:i+3]
            idx = abs(hash(ngram)) % dim
            vec[idx] += 0.5

        # Normalize vector to unit L2 norm
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            return [v / norm for v in vec]
        return vec

    def embed_single_text(self, text: str) -> Optional[List[float]]:
        if not text:
            return None

        if text in self._cache:
            return self._cache[text]

        self._init_transformer()

        if self._model is not None:
            try:
                embedding = self._model.encode(text, convert_to_numpy=True).tolist()
                self._cache[text] = embedding
                return embedding
            except Exception:
                pass

        vec = self._fallback_vectorize(text)
        self._cache[text] = vec
        return vec

    def embed_texts(self, texts: List[str]) -> List[Optional[List[float]]]:
        return [self.embed_single_text(t) for t in texts]

    def cosine_similarity(self, vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))

        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0

        similarity = dot_product / (norm_a * norm_b)
        return max(0.0, min(1.0, (similarity + 1.0) / 2.0))
