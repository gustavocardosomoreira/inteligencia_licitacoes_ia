"""
PNCP Wire-Format Enums — Domain codes from the official PNCP Integration Manual (v1.0.0).

Canonical source: backend/app/integrations/pncp_enums.py
Compatibility re-export: backend/app/domain/pncp_enums.py

References:
- Manual §5.1  — Tipo de Instrumento Convocatório (search-index codes)
- Manual §5.2  — Modalidade de Compra
- Manual §5.3  — Modo de Disputa
- Manual §5.12 — Tipo de Documento (file-listing codes)

See also: docs/adr/ADR-002-pncp-enums-layer.md
"""

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Optional, Union


# ---------------------------------------------------------------------------
# DocumentPriority — reading strategy for PNCP-attached files
# ---------------------------------------------------------------------------

class DocumentPriority(StrEnum):
    """
    Classificação de prioridade de leitura de documentos PNCP:
    - SHORT_PDF: Atas de Registro de Preço, Contratos, Termos Aditivos (5-10 págs)
    - FULL_PDF: Editais, Termos de Referência, Projetos Básicos, ETPs (50-200 págs)
    - SKIP: Homologações, Apostilamentos, Outros (ruído burocrático)
    """
    SHORT_PDF = "SHORT_PDF"
    FULL_PDF = "FULL_PDF"
    SKIP = "SKIP"


# ---------------------------------------------------------------------------
# PNCPFileSource — composite file ID prefix registry
# Maps DB-side prefix → PNCP API source_type
# ---------------------------------------------------------------------------

class PNCPFileSource(StrEnum):
    """Canonical registry of PNCP file source types for composite IDs.

    Each member maps a DB-side prefix (enum name) to the source_type
    expected by PNCPClient methods (enum value).
    """
    compra = "contratacao"
    ata = "ata"
    contrato = "contrato"

    @classmethod
    def _missing_(cls, value: object) -> Optional["PNCPFileSource"]:
        """Allow lookup by name as well as value.

        This enables ``PNCPFileSource('compra')`` to work since 'compra'
        is the name, not the value ('contratacao').
        """
        value_str = str(value).lower()
        for member in cls:
            if member.name == value_str:
                return member
        return None


@dataclass(frozen=True)
class CompositeFileId:
    """Value object for composite file IDs like 'ata__101'.

    Encodes both the source type and PNCP document ID, providing
    deterministic parsing and formatting.
    """
    source: PNCPFileSource
    pncp_id: int

    def __str__(self) -> str:
        return f"{self.source.name}__{self.pncp_id}"

    @classmethod
    def from_str(cls, raw: Union[str, int]) -> "CompositeFileId":
        """Parse a composite ID string like 'ata__101' or 'compra__42'.

        Args:
            raw: A composite string ('ata__101'), a plain integer (legacy),
                 or a plain integer string (legacy).

        Returns:
            A CompositeFileId if the raw value is a composite string.

        Raises:
            ValueError: If the prefix is unknown or the id part is not an integer.
        """
        if isinstance(raw, int):
            raise ValueError(
                f"Plain integer '{raw}' is not a composite ID. "
                "Use 'source__id' format (e.g., 'ata__101')."
            )

        raw_str = str(raw)
        if "__" not in raw_str:
            raise ValueError(
                f"Invalid arquivo format: '{raw}'. "
                "Expected 'source__id' (e.g., 'ata__101')."
            )

        prefix, id_part = raw_str.split("__", 1)
        prefix = prefix.lower()

        try:
            source = PNCPFileSource(prefix)
        except ValueError:
            valid = ", ".join(m.name for m in PNCPFileSource)
            raise ValueError(
                f"Invalid arquivo prefix '{prefix}'. "
                f"Valid prefixes: {valid}."
            )

        try:
            pncp_id = int(id_part)
        except (ValueError, TypeError):
            raise ValueError(
                f"Invalid arquivo id part '{id_part}' in '{raw}'. Must be an integer."
            )

        return cls(source=source, pncp_id=pncp_id)


# ---------------------------------------------------------------------------
# TipoDocumentoId — file-listing codes (Manual §5.12)
# Used in: /arquivos responses → tipoDocumentoId
# ---------------------------------------------------------------------------

class TipoDocumentoId(IntEnum):
    """
    Tipo de documento da compra/ata/contrato, conforme Manual PNCP §5.12.

    ⚠️ NÃO é o mesmo que tipoInstrumentoConvocatorioCodigo (search-index).
    Aqui, Edital = 2. No search-index, Edital = 1.
    """
    AVISO_CONTRATACAO_DIRETA = 1
    EDITAL = 2
    MINUTA_CONTRATO = 3
    TERMO_REFERENCIA = 4
    ANTEPROJETO = 5
    PROJETO_BASICO = 6
    ETP = 7
    PROJETO_EXECUTIVO = 8
    MAPA_RISCOS = 9
    DOD = 10
    ATA_REGISTRO_PRECO = 11
    CONTRATO = 12
    TERMO_RESCISAO = 13
    TERMO_ADITIVO = 14
    TERMO_APOSTILAMENTO = 15
    OUTROS = 16


# ---------------------------------------------------------------------------
# TipoDocumentoNome — human-readable name mapping (TipoDocumentoId ↔ nome)
# ---------------------------------------------------------------------------

class TipoDocumentoNome(StrEnum):
    """
    Nomes legíveis dos tipos de documento PNCP (espelha tipoDocumentoNome na API).
    Mapeamento 1:1 com TipoDocumentoId.
    """
    AVISO_CONTRATACAO_DIRETA = "Aviso de Contratação Direta"
    EDITAL = "Edital"
    MINUTA_CONTRATO = "Minuta do Contrato"
    TERMO_REFERENCIA = "Termo de Referência"
    ANTEPROJETO = "Anteprojeto"
    PROJETO_BASICO = "Projeto Básico"
    ETP = "Estudo Técnico Preliminar"
    PROJETO_EXECUTIVO = "Projeto Executivo"
    MAPA_RISCOS = "Mapa de Riscos"
    DOD = "DOD"
    ATA_REGISTRO_PRECO = "Ata de Registro de Preço"
    CONTRATO = "Contrato"
    TERMO_RESCISAO = "Termo de Rescisão"
    TERMO_ADITIVO = "Termo Aditivo"
    TERMO_APOSTILAMENTO = "Termo de Apostilamento"
    OUTROS = "Outros"


# Reverse lookup: nome → TipoDocumentoId
NOME_TO_DOCUMENTO_ID: dict[str, TipoDocumentoId] = {
    nome.value: TipoDocumentoId[nome.name]
    for nome in TipoDocumentoNome
}


# ---------------------------------------------------------------------------
# ModalidadeId — procurement modality codes (Manual §5.2)
# Used in: /api/search/ → modalidade_licitacao_id, /arquivos context
# ---------------------------------------------------------------------------

class ModalidadeId(IntEnum):
    """
    Modalidade de compra, conforme Manual PNCP §5.2.
    Note: código 1 (Leilão Eletrônico) appears in old data but is absent from
    the current Manual (v1.0.0). Included for backward compatibility.
    """
    LEILAO_ELETRONICO = 1          # legacy — not in Manual v1.0.0
    DIALOGO_COMPETITIVO = 2
    CONCURSO = 3
    CONCORRENCIA_ELETRONICA = 4
    CONCORRENCIA_PRESENCIAL = 5
    PREGAO_ELETRONICO = 6
    PREGAO_PRESENCIAL = 7
    DISPENSA_LICITACAO = 8
    INEXIGIBILIDADE = 9
    MANIFESTACAO_INTERESSE = 10
    PRE_QUALIFICACAO = 11
    CREDENCIAMENTO = 12


# ---------------------------------------------------------------------------
# ModoDisputaId — dispute mode codes (Manual §5.3)
# Used in: /api/search/ responses → modoDisputaId
# ---------------------------------------------------------------------------

class ModoDisputaId(IntEnum):
    """
    Modo de disputa, conforme Manual PNCP §5.3.
    """
    ABERTO = 1
    FECHADO = 2
    ABERTO_FECHADO = 3
    DISPENSA_COM_DISPUTA = 4
    NAO_SE_APLICA = 5


# ---------------------------------------------------------------------------
# TipoInstrumentoConvocatorio — search-index instrument codes (Manual §5.1)
# Used in: /api/search/ responses → tipoInstrumentoConvocatorioCodigo
#
# ⚠️ DISTINCT from TipoDocumentoId: here Edital = 1, there Edital = 2.
# ---------------------------------------------------------------------------

class TipoInstrumentoConvocatorio(IntEnum):
    """
    Tipo de instrumento convocatório (search-index encoding), Manual §5.1.
    Usado em respostas de /api/search/ (tipoInstrumentoConvocatorioCodigo).
    NÃO confundir com TipoDocumentoId (file-listing codes).
    """
    EDITAL = 1
    # Additional values may exist; only 1 (Edital) is confirmed in
    # production API samples and the integration manual.


# ---------------------------------------------------------------------------
# Priority mapping: TipoDocumentoId → DocumentPriority
# ---------------------------------------------------------------------------

PRIORITY_BY_ID: dict[TipoDocumentoId, DocumentPriority] = {
    # SHORT_PDF — 5-10 pages, prices/specs, fast scan
    TipoDocumentoId.ATA_REGISTRO_PRECO:  DocumentPriority.SHORT_PDF,
    TipoDocumentoId.CONTRATO:            DocumentPriority.SHORT_PDF,
    TipoDocumentoId.TERMO_ADITIVO:       DocumentPriority.SHORT_PDF,
    TipoDocumentoId.MINUTA_CONTRATO:     DocumentPriority.SHORT_PDF,

    # FULL_PDF — 50-200 pages, full read required
    TipoDocumentoId.EDITAL:              DocumentPriority.FULL_PDF,
    TipoDocumentoId.TERMO_REFERENCIA:    DocumentPriority.FULL_PDF,
    TipoDocumentoId.PROJETO_BASICO:      DocumentPriority.FULL_PDF,
    TipoDocumentoId.ETP:                 DocumentPriority.FULL_PDF,
    TipoDocumentoId.PROJETO_EXECUTIVO:   DocumentPriority.FULL_PDF,
    TipoDocumentoId.ANTEPROJETO:         DocumentPriority.FULL_PDF,
    TipoDocumentoId.MAPA_RISCOS:         DocumentPriority.FULL_PDF,
    TipoDocumentoId.AVISO_CONTRATACAO_DIRETA: DocumentPriority.FULL_PDF,

    # SKIP — bureaucratic noise
    TipoDocumentoId.TERMO_APOSTILAMENTO: DocumentPriority.SKIP,
    TipoDocumentoId.OUTROS:              DocumentPriority.SKIP,
    TipoDocumentoId.TERMO_RESCISAO:      DocumentPriority.SKIP,
    TipoDocumentoId.DOD:                 DocumentPriority.SKIP,
}


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def get_document_priority(
    doc_id: Optional[int] = None,
    doc_name: Optional[str] = None,
) -> DocumentPriority:
    """
    Determina a prioridade de um arquivo anexo do PNCP.

    Aceita tanto o tipoDocumentoId (int) quanto o nome legível (str).
    Fallback: FULL_PDF (assume read-required if unknown).
    """
    if doc_id is not None:
        try:
            tipo = TipoDocumentoId(doc_id)
            if tipo in PRIORITY_BY_ID:
                return PRIORITY_BY_ID[tipo]
        except ValueError:
            pass

    if doc_name:
        name_lower = doc_name.strip().lower()

        # SHORT_PDF keywords
        _SHORT_KEYWORDS = ("ata de registro", "contrato", "termo aditivo")
        if any(kw in name_lower for kw in _SHORT_KEYWORDS):
            return DocumentPriority.SHORT_PDF

        # SKIP keywords
        _SKIP_KEYWORDS = ("homologaç", "apostilamento", "rescisão", "rescisao",
                          "outros", "dod", "ata de sessão", "ata de sessao",
                          "certidão", "certidao", "declaração", "declaracao",
                          "recurso")
        if any(kw in name_lower for kw in _SKIP_KEYWORDS):
            return DocumentPriority.SKIP

        # FULL_PDF keywords
        _FULL_KEYWORDS = ("edital", "termo de referência", "termo de referencia",
                          "projeto básico", "projeto basico", "estudo técnico",
                          "projeto executivo", "mapa de risco", "anteprojeto",
                          "aviso de contratação", "aviso de contratacao")
        if any(kw in name_lower for kw in _FULL_KEYWORDS):
            return DocumentPriority.FULL_PDF

    return DocumentPriority.FULL_PDF


def is_short_pdf(
    doc_id: Optional[int] = None,
    doc_name: Optional[str] = None,
) -> bool:
    """Retorna True se o documento for do tipo SHORT_PDF (Ata ou Contrato)."""
    return get_document_priority(doc_id, doc_name) == DocumentPriority.SHORT_PDF


def is_skip_document(
    doc_id: Optional[int] = None,
    doc_name: Optional[str] = None,
) -> bool:
    """Retorna True se o documento for do tipo SKIP (ruído burocrático)."""
    return get_document_priority(doc_id, doc_name) == DocumentPriority.SKIP


def get_tipo_documento_nome(tipo_documento_id: Optional[int]) -> str:
    """
    Retorna o nome legível (TipoDocumentoNome) correspondente ao tipo_documento_id.
    Se não mapeado, nulo, ou id=16, retorna 'Outros'.
    """
    if tipo_documento_id is None:
        return TipoDocumentoNome.OUTROS.value
    
    try:
        tipo = TipoDocumentoId(tipo_documento_id)
        return TipoDocumentoNome[tipo.name].value
    except (ValueError, KeyError):
        return TipoDocumentoNome.OUTROS.value
