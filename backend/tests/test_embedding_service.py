import pytest
from unittest.mock import patch, MagicMock

from app.services.embedding_service import (
    cosine_similarity,
    compute_blended_score,
    embed_texts,
    embed_single_text
)

def test_cosine_similarity():
    vec1 = [1.0, 0.0, 0.0]
    vec2 = [1.0, 0.0, 0.0]
    assert pytest.approx(cosine_similarity(vec1, vec2), 0.01) == 1.0

    vec_ortho = [0.0, 1.0, 0.0]
    assert pytest.approx(cosine_similarity(vec1, vec_ortho), 0.01) == 0.5

    assert cosine_similarity(None, vec1) == 0.0
    assert cosine_similarity(vec1, []) == 0.0

def test_compute_blended_score():
    # Rank 1 out of 2000 without similarity or flags -> base_es_score = 1.0
    score_rank1 = compute_blended_score(es_rank=1, total_count=2000)
    assert pytest.approx(score_rank1, 0.01) == 1.0

    # Rank 1000 out of 2000 -> base_es_score approx 0.50
    score_rank1000 = compute_blended_score(es_rank=1000, total_count=2000)
    assert pytest.approx(score_rank1000, 0.05) == 0.50

    # High similarity boosts score
    score_high_sim = compute_blended_score(es_rank=1000, total_count=2000, semantic_similarity=1.0)
    assert score_high_sim > score_rank1000

    # Applicable flag adds boost
    score_applicable = compute_blended_score(es_rank=1000, total_count=2000, user_flag="applicable")
    assert score_applicable == score_rank1000 + 0.50

    # Unapplicable flag decreases score
    score_unapplicable = compute_blended_score(es_rank=1000, total_count=2000, user_flag="unapplicable")
    assert score_unapplicable == score_rank1000 - 0.50

def test_embed_texts_graceful_missing_key():
    # When no API key is present, embed_texts should return None for each item without crashing
    with patch("app.services.embedding_service.get_gemini_api_key", return_value=None):
        results = embed_texts(["teste 1", "teste 2"])
        assert len(results) == 2
        assert results[0] is None
        assert results[1] is None

@patch("requests.post")
def test_embed_texts_mock_success(mock_post):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "embeddings": [
            {"values": [0.1, 0.2, 0.3]},
            {"values": [0.4, 0.5, 0.6]}
        ]
    }
    mock_post.return_value = mock_response

    results = embed_texts(["texto 1", "texto 2"], api_key="fake_key")
    assert len(results) == 2
    assert results[0] == [0.1, 0.2, 0.3]
    assert results[1] == [0.4, 0.5, 0.6]
