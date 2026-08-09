"""
Tests for PNCP wire-format enums.
Source of truth: Manual de Integração PNCP v1.0.0

Verifies:
- All enum values match the Manual (§5.1, §5.2, §5.3, §5.12)
- 1:1 mapping between TipoDocumentoId and TipoDocumentoNome
- PRIORITY_BY_ID covers all TipoDocumentoId values
- Helper functions behave correctly for known IDs, known names, and unknown inputs
- Domain re-export works
- Empirical API samples match enum values
"""

import pytest

from app.integrations.pncp_enums import (
    DocumentPriority,
    TipoDocumentoId,
    TipoDocumentoNome,
    NOME_TO_DOCUMENTO_ID,
    ModalidadeId,
    ModoDisputaId,
    TipoInstrumentoConvocatorio,
    PRIORITY_BY_ID,
    get_document_priority,
    get_tipo_documento_nome,
    is_short_pdf,
    is_skip_document,
)


# ---------------------------------------------------------------------------
# §5.12 — TipoDocumentoId / TipoDocumentoNome
# ---------------------------------------------------------------------------

class TestTipoDocumentoId:
    """Verify §5.12 codes match the Manual exactly."""

    def test_values_match_manual(self):
        expected = {
            1:  "Aviso de Contratação Direta",
            2:  "Edital",
            3:  "Minuta do Contrato",
            4:  "Termo de Referência",
            5:  "Anteprojeto",
            6:  "Projeto Básico",
            7:  "Estudo Técnico Preliminar",
            8:  "Projeto Executivo",
            9:  "Mapa de Riscos",
            10: "DOD",
            11: "Ata de Registro de Preço",
            12: "Contrato",
            13: "Termo de Rescisão",
            14: "Termo Aditivo",
            15: "Termo de Apostilamento",
            16: "Outros",
        }
        for code, nome_esperado in expected.items():
            doc_id = TipoDocumentoId(code)
            doc_nome = TipoDocumentoNome[doc_id.name]  # StrEnum: lookup by name, not int code
            assert doc_id.value == code
            assert doc_nome.value == nome_esperado

    def test_all_16_values_present(self):
        assert len(TipoDocumentoId) == 16
        assert len(TipoDocumentoNome) == 16

    def test_one_to_one_mapping(self):
        """Each TipoDocumentoId name must have a matching TipoDocumentoNome name."""
        id_names = {m.name for m in TipoDocumentoId}
        nome_names = {m.name for m in TipoDocumentoNome}
        assert id_names == nome_names

    def test_nome_to_documento_id_reverse_lookup(self):
        """Reverse lookup from name string → TipoDocumentoId must cover all 16."""
        assert len(NOME_TO_DOCUMENTO_ID) == 16
        assert NOME_TO_DOCUMENTO_ID["Edital"] == TipoDocumentoId.EDITAL
        assert NOME_TO_DOCUMENTO_ID["Ata de Registro de Preço"] == TipoDocumentoId.ATA_REGISTRO_PRECO

    def test_edital_is_2_not_1(self):
        """Edital=2 in file-listing codes (NOT 1, which is Aviso de Contratação Direta)."""
        assert TipoDocumentoId.EDITAL == 2
        assert TipoDocumentoId.AVISO_CONTRATACAO_DIRETA == 1


class TestEmpiricalAPISamples:
    """Verify enums match real PNCP API responses from data/pncp_samples/."""

    def test_ata_arquivo_tipoDocumentoId_11(self):
        """Real ata arquivos sample: tipoDocumentoId=11 → Ata de Registro de Preço."""
        assert TipoDocumentoId(11) == TipoDocumentoId.ATA_REGISTRO_PRECO
        assert TipoDocumentoNome.ATA_REGISTRO_PRECO.value == "Ata de Registro de Preço"

    def test_edital_arquivo_tipoDocumentoId_2(self):
        """Real detalhes sample: tipoDocumentoId=2 → Edital."""
        assert TipoDocumentoId(2) == TipoDocumentoId.EDITAL
        assert TipoDocumentoNome.EDITAL.value == "Edital"


# ---------------------------------------------------------------------------
# §5.2 — ModalidadeId
# ---------------------------------------------------------------------------

class TestModalidadeId:

    def test_pregao_eletronico_is_6(self):
        assert ModalidadeId.PREGAO_ELETRONICO == 6

    def test_dispensa_is_8(self):
        assert ModalidadeId.DISPENSA_LICITACAO == 8

    def test_inexigibilidade_is_9(self):
        assert ModalidadeId.INEXIGIBILIDADE == 9

    def test_values_match_manual(self):
        expected = {
            2: "DIALOGO_COMPETITIVO",
            3: "CONCURSO",
            4: "CONCORRENCIA_ELETRONICA",
            5: "CONCORRENCIA_PRESENCIAL",
            6: "PREGAO_ELETRONICO",
            7: "PREGAO_PRESENCIAL",
            8: "DISPENSA_LICITACAO",
            9: "INEXIGIBILIDADE",
            10: "MANIFESTACAO_INTERESSE",
            11: "PRE_QUALIFICACAO",
            12: "CREDENCIAMENTO",
        }
        for code, name in expected.items():
            assert ModalidadeId(code).name == name


# ---------------------------------------------------------------------------
# §5.3 — ModoDisputaId
# ---------------------------------------------------------------------------

class TestModoDisputaId:

    def test_aberto_is_1(self):
        assert ModoDisputaId.ABERTO == 1

    def test_fechado_is_2(self):
        assert ModoDisputaId.FECHADO == 2

    def test_nao_se_aplica_is_5(self):
        assert ModoDisputaId.NAO_SE_APLICA == 5


# ---------------------------------------------------------------------------
# §5.1 — TipoInstrumentoConvocatorio (search-index, distinct from TipoDocumentoId)
# ---------------------------------------------------------------------------

class TestTipoInstrumentoConvocatorio:

    def test_edital_is_1_in_search_index(self):
        """In the search-index encoding, Edital = 1 (NOT 2 as in TipoDocumentoId)."""
        assert TipoInstrumentoConvocatorio.EDITAL == 1

    def test_distinct_from_tipo_documento_id(self):
        """Edital = 2 in TipoDocumentoId but = 1 in TipoInstrumentoConvocatorio."""
        assert TipoDocumentoId.EDITAL != TipoInstrumentoConvocatorio.EDITAL


# ---------------------------------------------------------------------------
# DocumentPriority + PRIORITY_BY_ID
# ---------------------------------------------------------------------------

class TestDocumentPriority:

    def test_all_tipo_documento_id_covered(self):
        """Every TipoDocumentoId must have a priority mapping."""
        for tipo in TipoDocumentoId:
            assert tipo in PRIORITY_BY_ID, f"{tipo.name} missing from PRIORITY_BY_ID"

    def test_ata_is_short_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.ATA_REGISTRO_PRECO] == DocumentPriority.SHORT_PDF

    def test_contrato_is_short_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.CONTRATO] == DocumentPriority.SHORT_PDF

    def test_termo_aditivo_is_short_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.TERMO_ADITIVO] == DocumentPriority.SHORT_PDF

    def test_minuta_contrato_is_short_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.MINUTA_CONTRATO] == DocumentPriority.SHORT_PDF

    def test_edital_is_full_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.EDITAL] == DocumentPriority.FULL_PDF

    def test_termo_referencia_is_full_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.TERMO_REFERENCIA] == DocumentPriority.FULL_PDF

    def test_projeto_basico_is_full_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.PROJETO_BASICO] == DocumentPriority.FULL_PDF

    def test_etp_is_full_pdf(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.ETP] == DocumentPriority.FULL_PDF

    def test_termo_apostilamento_is_skip(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.TERMO_APOSTILAMENTO] == DocumentPriority.SKIP

    def test_outros_is_skip(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.OUTROS] == DocumentPriority.SKIP

    def test_termo_rescisao_is_skip(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.TERMO_RESCISAO] == DocumentPriority.SKIP

    def test_dod_is_skip(self):
        assert PRIORITY_BY_ID[TipoDocumentoId.DOD] == DocumentPriority.SKIP


# ---------------------------------------------------------------------------
# Helper functions: get_document_priority / is_short_pdf / is_skip_document
# ---------------------------------------------------------------------------

class TestGetDocumentPriority:

    def test_by_id_ata(self):
        assert get_document_priority(doc_id=11) == DocumentPriority.SHORT_PDF

    def test_by_id_edital(self):
        assert get_document_priority(doc_id=2) == DocumentPriority.FULL_PDF

    def test_by_id_unknown_fallback(self):
        """Unknown ID (e.g. 999) falls back to FULL_PDF."""
        assert get_document_priority(doc_id=999) == DocumentPriority.FULL_PDF

    def test_by_name_ata(self):
        assert get_document_priority(doc_name="Ata de Registro de Preço") == DocumentPriority.SHORT_PDF

    def test_by_name_edital(self):
        assert get_document_priority(doc_name="Edital") == DocumentPriority.FULL_PDF

    def test_by_name_homologacao(self):
        assert get_document_priority(doc_name="Termo de Homologação") == DocumentPriority.SKIP

    def test_by_name_apostilamento(self):
        assert get_document_priority(doc_name="Apostilamento") == DocumentPriority.SKIP

    def test_by_name_rescisao(self):
        assert get_document_priority(doc_name="Termo de Rescisão") == DocumentPriority.SKIP

    def test_by_name_contrato(self):
        assert get_document_priority(doc_name="Contrato.pdf") == DocumentPriority.SHORT_PDF

    def test_by_name_termo_aditivo(self):
        assert get_document_priority(doc_name="Termo Aditivo 01.pdf") == DocumentPriority.SHORT_PDF

    def test_by_name_projeto_basico(self):
        assert get_document_priority(doc_name="Projeto Básico") == DocumentPriority.FULL_PDF

    def test_by_name_etp(self):
        assert get_document_priority(doc_name="Estudo Técnico Preliminar") == DocumentPriority.FULL_PDF

    def test_no_args_fallback(self):
        """No ID and no name → FULL_PDF."""
        assert get_document_priority() == DocumentPriority.FULL_PDF

    def test_by_id_takes_precedence_over_name(self):
        """When both are given, ID lookup wins (more reliable)."""
        # ID=11 → SHORT_PDF, name says "Edital" → FULL_PDF
        assert get_document_priority(doc_id=11, doc_name="Edital") == DocumentPriority.SHORT_PDF

    def test_by_name_fallback_when_id_unknown(self):
        """If ID is unknown but name matches, use name-based lookup."""
        assert get_document_priority(doc_id=999, doc_name="Ata de Registro de Preço") == DocumentPriority.SHORT_PDF


class TestIsShortPdf:

    def test_ata(self):
        assert is_short_pdf(doc_id=11) is True

    def test_contrato(self):
        assert is_short_pdf(doc_id=12) is True

    def test_edital(self):
        assert is_short_pdf(doc_id=2) is False

    def test_by_name(self):
        assert is_short_pdf(doc_name="Contrato.pdf") is True

    def test_homologacao(self):
        assert is_short_pdf(doc_name="Termo de Homologação") is False


class TestIsSkipDocument:

    def test_apostilamento(self):
        assert is_skip_document(doc_id=15) is True

    def test_outros(self):
        assert is_skip_document(doc_id=16) is True

    def test_edital(self):
        assert is_skip_document(doc_id=2) is False

    def test_by_name(self):
        assert is_skip_document(doc_name="Termo de Homologação") is True


class TestGetTipoDocumentoNome:

    def test_valid_ids(self):
        assert get_tipo_documento_nome(1) == "Aviso de Contratação Direta"
        assert get_tipo_documento_nome(2) == "Edital"
        assert get_tipo_documento_nome(11) == "Ata de Registro de Preço"
        assert get_tipo_documento_nome(12) == "Contrato"
        assert get_tipo_documento_nome(16) == "Outros"

    def test_invalid_and_unknown_ids_fallback_to_outros(self):
        assert get_tipo_documento_nome(999) == "Outros"
        assert get_tipo_documento_nome(-1) == "Outros"


# ---------------------------------------------------------------------------
# Domain re-export compatibility
# ---------------------------------------------------------------------------

class TestDomainReExport:
    """Verify app.domain.pncp_enums re-exports everything from app.integrations.pncp_enums."""

    def test_import_from_domain(self):
        from app.domain.pncp_enums import (
            TipoDocumentoId as DT,
            ModalidadeId as M,
            get_document_priority as gdp,
            get_tipo_documento_nome as gtdn,
            is_short_pdf as isp,
            is_skip_document as isd,
            DocumentPriority as DP,
        )
        assert DT.EDITAL == 2
        assert M.PREGAO_ELETRONICO == 6
        assert gdp(doc_id=11) == DP.SHORT_PDF
        assert gtdn(11) == "Ata de Registro de Preço"
        assert isp(doc_id=11) is True
        assert isd(doc_id=16) is True
