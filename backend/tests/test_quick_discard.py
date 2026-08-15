"""Tests for PNCP Quick Discard heuristics (Issue #75)."""

import pytest
from datetime import datetime, timedelta

from app.services.quick_discard import (
    avaliar_descarte_rapido,
    DiscardEvaluation,
    DiscardReason,
    _normalize_status,
    _normalize_date,
    _extract_keywords,
)


# ---------------------------------------------------------------------------
# _normalize_status
# ---------------------------------------------------------------------------

class TestNormalizeStatus:
    def test_none_returns_none(self):
        assert _normalize_status(None) is None

    def test_empty_string_returns_none(self):
        assert _normalize_status("") is None

    def test_uppercase_normalization(self):
        assert _normalize_status("cancelada") == "CANCELADA"
        assert _normalize_status("  Ativa  ") == "ATIVA"

    def test_already_uppercase(self):
        assert _normalize_status("CANCELADA") == "CANCELADA"


# ---------------------------------------------------------------------------
# _normalize_date
# ---------------------------------------------------------------------------

class TestNormalizeDate:
    def test_none_returns_none(self):
        assert _normalize_date(None) is None

    def test_yyyymmdd_format(self):
        result = _normalize_date("20260101")
        assert result == datetime(2026, 1, 1)

    def test_iso_format(self):
        result = _normalize_date("2026-01-15")
        assert result == datetime(2026, 1, 15)

    def test_br_format(self):
        result = _normalize_date("15/01/2026")
        assert result == datetime(2026, 1, 15)

    def test_invalid_returns_none(self):
        assert _normalize_date("not-a-date") is None
        assert _normalize_date("99/99/9999") is None


# ---------------------------------------------------------------------------
# _extract_keywords
# ---------------------------------------------------------------------------

class TestExtractKeywords:
    def test_basic_keywords(self):
        kw = _extract_keywords("Ar condicionado split inverter")
        assert "condicionado" in kw
        assert "split" in kw
        assert "inverter" in kw

    def test_stop_words_excluded(self):
        kw = _extract_keywords("compra de servicos para orgao")
        # All are stop words
        assert len(kw) == 0

    def test_empty_query(self):
        assert _extract_keywords("") == set()


# ---------------------------------------------------------------------------
# avaliar_descarte_rapido — Status Terminal
# ---------------------------------------------------------------------------

class TestStatusTerminal:
    def test_cancelada_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="CANCELADA")
        assert result.discard is True
        assert result.reason == DiscardReason.STATUS_TERMINAL
        assert "CANCELADA" in result.justification

    def test_anulada_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="ANULADA")
        assert result.discard is True
        assert result.reason == DiscardReason.STATUS_TERMINAL

    def test_revogada_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="REVOGADA")
        assert result.discard is True
        assert result.reason == DiscardReason.STATUS_TERMINAL

    def test_suspensa_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="SUSPENSA")
        assert result.discard is True
        assert result.reason == DiscardReason.STATUS_TERMINAL

    def test_case_insensitive(self):
        result = avaliar_descarte_rapido(situacao="cancelada")
        assert result.discard is True

    def test_ativa_is_not_discarded(self):
        result = avaliar_descarte_rapido(situacao="ATIVA")
        assert result.discard is False

    def test_none_status_is_not_discarded(self):
        result = avaliar_descarte_rapido(situacao=None)
        assert result.discard is False

    def test_deserta_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="DESERTA")
        assert result.discard is True

    def test_fracassada_is_discarded(self):
        result = avaliar_descarte_rapido(situacao="FRACASSADA")
        assert result.discard is True


# ---------------------------------------------------------------------------
# avaliar_descarte_rapido — Date Expired
# ---------------------------------------------------------------------------

class TestDateExpired:
    def test_old_publication_is_discarded(self):
        old_date = (datetime.utcnow() - timedelta(days=200)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(data_publicacao=old_date)
        assert result.discard is True
        assert result.reason == DiscardReason.DATE_EXPIRED

    def test_recent_publication_is_not_discarded(self):
        recent_date = (datetime.utcnow() - timedelta(days=30)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(data_publicacao=recent_date)
        assert result.discard is False

    def test_boundary_at_max_age(self):
        # 179 days ago should NOT be discarded (well within window)
        boundary_date = (datetime.utcnow() - timedelta(days=179)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(data_publicacao=boundary_date)
        assert result.discard is False

    def test_one_day_past_boundary_is_discarded(self):
        past_date = (datetime.utcnow() - timedelta(days=181)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(data_publicacao=past_date)
        assert result.discard is True

    def test_custom_max_age(self):
        old_date = (datetime.utcnow() - timedelta(days=50)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(data_publicacao=old_date, max_age_days=30)
        assert result.discard is True
        assert result.reason == DiscardReason.DATE_EXPIRED

    def test_none_date_is_not_discarded(self):
        result = avaliar_descarte_rapido(data_publicacao=None)
        assert result.discard is False


# ---------------------------------------------------------------------------
# avaliar_descarte_rapido — Proposal Closed
# ---------------------------------------------------------------------------

class TestProposalClosed:
    def test_past_proposal_is_discarded(self):
        past_date = (datetime.utcnow() - timedelta(days=5)).strftime("%Y-%m-%d")
        result = avaliar_descarte_rapido(data_encerramento_proposta=past_date)
        assert result.discard is True
        assert result.reason == DiscardReason.PROPOSAL_CLOSED

    def test_future_proposal_is_not_discarded(self):
        future_date = (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d")
        result = avaliar_descarte_rapido(data_encerramento_proposta=future_date)
        assert result.discard is False

    def test_none_proposal_is_not_discarded(self):
        result = avaliar_descarte_rapido(data_encerramento_proposta=None)
        assert result.discard is False


# ---------------------------------------------------------------------------
# avaliar_descarte_rapido — Keyword Mismatch
# ---------------------------------------------------------------------------

class TestKeywordMismatch:
    def test_matching_keywords_pass(self):
        result = avaliar_descarte_rapido(
            title="Pregão Eletrônico - Ar Condicionado Split",
            description="Aquisição de ar condicionado split inverter",
            query_text="ar condicionado split",
        )
        assert result.discard is False

    def test_no_matching_keywords_discarded(self):
        result = avaliar_descarte_rapido(
            title="Pregão Eletrônico - Material de Escritório",
            description="Aquisição de canetas, papéis e toners",
            query_text="ar condicionado split",
        )
        assert result.discard is True
        assert result.reason == DiscardReason.KEYWORD_MISMATCH

    def test_no_query_skips_keyword_check(self):
        result = avaliar_descarte_rapido(
            title="Whatever",
            description="Whatever",
            query_text=None,
        )
        assert result.discard is False

    def test_partial_keyword_match_passes(self):
        # At least one keyword matching is enough
        result = avaliar_descarte_rapido(
            title="Ar Condicionado - Serviço de Manutenção",
            description="Serviço de manutenção preventiva e corretiva",
            query_text="ar condicionado split inverter",
        )
        assert result.discard is False


# ---------------------------------------------------------------------------
# avaliar_descarte_rapido — Priority / Ordering
# ---------------------------------------------------------------------------

class TestPriorityOrdering:
    def test_status_checked_before_date(self):
        """Status terminal should be caught even if date is recent."""
        recent_date = (datetime.utcnow() - timedelta(days=10)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(
            situacao="CANCELADA",
            data_publicacao=recent_date,
        )
        assert result.discard is True
        assert result.reason == DiscardReason.STATUS_TERMINAL

    def test_date_checked_before_keywords(self):
        """Date expiry should be caught even if keywords would match."""
        old_date = (datetime.utcnow() - timedelta(days=200)).strftime("%Y%m%d")
        result = avaliar_descarte_rapido(
            data_publicacao=old_date,
            title="Ar Condicionado Split",
            query_text="ar condicionado",
        )
        assert result.discard is True
        assert result.reason == DiscardReason.DATE_EXPIRED
