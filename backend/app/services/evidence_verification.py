from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Mapping, Optional, Protocol


@dataclass(frozen=True)
class EvidenceVerificationDecision:
    verified: bool
    page: Optional[int] = None
    details: Optional[str] = None


class EvidenceQuoteVerifier(Protocol):
    def verify(
        self,
        quote: str,
        source_text: str | Mapping[int, str],
    ) -> EvidenceVerificationDecision: ...


def normalize_evidence_text(text: str) -> str:
    if not text:
        return ""
    normalized = text.lower()
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFD", normalized)
        if unicodedata.category(char) != "Mn"
    )
    normalized = re.sub(r"r\$\s*", "", normalized)
    normalized = re.sub(r"[^\w\s]", "", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


class PlaceholderEvidenceQuoteVerifier:
    """Permissive verifier until #167 is decided from eval evidence.

    The gate deliberately accepts every quote. Exact normalized matching is used
    only as a best-effort locator so existing page provenance remains useful.
    """

    def verify(
        self,
        quote: str,
        source_text: str | Mapping[int, str],
    ) -> EvidenceVerificationDecision:
        normalized_quote = normalize_evidence_text(quote)
        pages = (
            source_text.items()
            if isinstance(source_text, Mapping)
            else ((None, source_text),)
        )
        located_page: Optional[int] = None
        if normalized_quote:
            for page, text in pages:
                if normalized_quote in normalize_evidence_text(str(text or "")):
                    located_page = page
                    break
        details = "placeholder verifier accepted quote pending #167 evals"
        if located_page is not None:
            details += f"; exact normalized locator on page {located_page}"
        return EvidenceVerificationDecision(
            verified=True,
            page=located_page,
            details=details,
        )


DEFAULT_EVIDENCE_QUOTE_VERIFIER: EvidenceQuoteVerifier = (
    PlaceholderEvidenceQuoteVerifier()
)
