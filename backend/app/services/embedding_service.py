import os
import math
import logging
from typing import List, Optional
import requests

logger = logging.getLogger(__name__)

GEMINI_EMBEDDING_URL = "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:embedContent"
GEMINI_BATCH_EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:batchEmbedContents"

def get_gemini_api_key() -> Optional[str]:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

def embed_single_text(text: str, api_key: Optional[str] = None) -> Optional[List[float]]:
    """
    Computes embedding vector for a single text using Gemini text-embedding-004.
    Returns None gracefully if API key is missing, tier is exhausted, or request fails.
    """
    key = api_key or get_gemini_api_key()
    if not key:
        logger.warning("No Gemini API Key provided for embedding computation.")
        return None

    url = f"{GEMINI_EMBEDDING_URL}?key={key}"
    payload = {
        "model": "models/text-embedding-004",
        "content": {
            "parts": [{"text": text[:2048]}]  # Truncate text if excessively long
        }
    }

    try:
        response = requests.post(url, json=payload, timeout=10)
        if response.status_code == 200:
            data = response.json()
            return data.get("embedding", {}).get("values")
        else:
            logger.warning(f"Embedding API returned status {response.status_code}: {response.text}")
            return None
    except Exception as e:
        logger.error(f"Error computing embedding: {e}")
        return None

def embed_texts(texts: List[str], api_key: Optional[str] = None) -> List[Optional[List[float]]]:
    """
    Batch computes embeddings for a list of texts.
    Falls back gracefully to individual requests if batch fails or returns None per text.
    """
    if not texts:
        return []
    
    key = api_key or get_gemini_api_key()
    if not key:
        return [None] * len(texts)

    results: List[Optional[List[float]]] = []
    # Process in chunks of 50 to avoid payload size limits
    chunk_size = 50
    for i in range(0, len(texts), chunk_size):
        chunk = texts[i:i + chunk_size]
        url = f"{GEMINI_BATCH_EMBED_URL}?key={key}"
        requests_payload = [
            {
                "model": "models/text-embedding-004",
                "content": {"parts": [{"text": t[:2048]}]}
            }
            for t in chunk
        ]
        
        try:
            res = requests.post(url, json={"requests": requests_payload}, timeout=15)
            if res.status_code == 200:
                embeddings_data = res.json().get("embeddings", [])
                for emb in embeddings_data:
                    results.append(emb.get("values"))
            else:
                logger.warning(f"Batch embedding failed ({res.status_code}), falling back to single requests.")
                for t in chunk:
                    results.append(embed_single_text(t, key))
        except Exception as e:
            logger.error(f"Batch embedding error: {e}")
            for t in chunk:
                results.append(embed_single_text(t, key))

    return results

def cosine_similarity(vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
    """
    Computes cosine similarity between two vectors.
    Returns 0.0 if either vector is None or empty.
    """
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0

    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    # Clamp result between 0.0 and 1.0 (assuming normalized/positive similarity space)
    similarity = dot_product / (norm_a * norm_b)
    return max(0.0, min(1.0, (similarity + 1.0) / 2.0))

def compute_blended_score(
    es_rank: int,
    total_count: int = 2000,
    semantic_similarity: Optional[float] = None,
    user_flag: Optional[str] = None,
    triagem_resultado: Optional[str] = None,
    slm_tier: Optional[str] = None
) -> float:
    """
    Computes composite blended score.
    ES rank is primary foundation. Semantic similarity acts as a +/- 0.20 nudge modifier.
    User flags act as an aggressive modifier (+0.50 for applicable, -0.50 for unapplicable).
    Triagem resultado acts as a strong re-ranking modifier (+0.50 for MATCH/COMPLETO, +0.20 for PARCIAL, -1.0 for DISCARD).
    """
    effective_triagem = triagem_resultado or slm_tier
    safe_total = max(total_count, 1)
    base_es_score = 1.0 - ((es_rank - 1) / safe_total)  # 1.0 for rank 1 down to 0.0 for max rank
    
    # Semantic boost modifier (+/- 0.20)
    semantic_modifier = 0.0
    if semantic_similarity is not None:
        semantic_modifier = (semantic_similarity - 0.5) * 0.4

    # User flag boost (+0.50 / -0.50)
    flag_modifier = 0.0
    if user_flag == "applicable":
        flag_modifier = 0.50
    elif user_flag == "unapplicable":
        flag_modifier = -0.50

    # Triagem resultado re-ranking modifier (+0.50 MATCH/COMPLETO, +0.20 PARCIAL, -1.0 DISCARD)
    tier_modifier = 0.0
    if effective_triagem in ("MATCH", "COMPLETO"):
        tier_modifier = 0.50
    elif effective_triagem == "PARCIAL":
        tier_modifier = 0.20
    elif effective_triagem == "DISCARD":
        tier_modifier = -1.0

    return base_es_score + semantic_modifier + flag_modifier + tier_modifier

