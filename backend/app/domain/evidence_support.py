"""Shared semantic guard for claims admitted against verified evidence."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional


_SEMANTIC_STOPWORDS = frozenset(
    {
        "a", "ao", "aos", "as", "candidato", "candidatos", "com",
        "comparativa", "comparativo", "da", "das", "de", "do", "dos",
        "e", "em", "fonte", "fontes",
        "mais", "na", "nas", "no", "nos", "o", "os", "para", "por",
        "que", "tambem", "uma", "um", "usa", "nao", "sem", "nunca",
        "jamais", "nem", "nenhum", "nenhuma", "inexistente", "inexistentes",
        "dispensa", "dispensado", "dispensada", "isento", "isenta", "ausente",
        "ausencia",
    }
)
_TOKEN_RE = re.compile(r"r\$|brl|[.;:!?]+|\d(?:[\d.,]*\d)?|[^\W\d_]+", re.UNICODE)
_NEGATION_WORDS = frozenset(
    {
        "nao",
        "sem",
        "nunca",
        "jamais",
        "nem",
        "nenhum",
        "nenhuma",
        "inexistente",
        "inexistentes",
        "dispensa",
        "dispensado",
        "dispensada",
        "isento",
        "isenta",
        "ausente",
        "ausencia",
    }
)
_CLAUSE_BOUNDARIES = frozenset({".", ";", ":", "!", "?"})
_FIELD_RELATIONS = {
    "delivery_deadline": frozenset({"prazo", "entrega"}),
    "proposal_validity": frozenset({"validade", "proposta", "vigencia"}),
    "warranty": frozenset({"garantia", "assistencia"}),
    "quantity": frozenset({"quantidade", "unidade", "unidades", "lote"}),
    "price": frozenset({"preco", "valor", "custo", "unitario", "total", "r$", "brl"}),
}
_NUMBER_WORDS = {
    "zero": "0",
    "dois": "2",
    "duas": "2",
    "tres": "3",
    "quatro": "4",
    "cinco": "5",
    "seis": "6",
    "sete": "7",
    "oito": "8",
    "nove": "9",
    "dez": "10",
    "onze": "11",
    "doze": "12",
    "treze": "13",
    "quatorze": "14",
    "catorze": "14",
    "quinze": "15",
    "dezesseis": "16",
    "dezessete": "17",
    "dezoito": "18",
    "dezenove": "19",
    "vinte": "20",
}


def _field_relation(words: Iterable[str]) -> Optional[str]:
    content = set(words)
    if "garantia" in content or "assistencia" in content:
        return "warranty"
    if "entrega" in content or "prazo" in content and "validade" not in content:
        return "delivery_deadline"
    if "validade" in content or "vigencia" in content:
        return "proposal_validity"
    if content & {"preco", "valor", "custo", "r$", "brl"}:
        return "price"
    if content & _FIELD_RELATIONS["quantity"]:
        return "quantity"
    if content & _FIELD_RELATIONS["price"]:
        return "price"
    return None


def _number_relations(value: Any) -> list[tuple[str, Optional[str]]]:
    """Associate each number with the nearest deterministic field relation."""

    relations: list[tuple[str, Optional[str]]] = []
    tokens = _TOKEN_RE.findall(_normalized_text(value))
    clause_start = 0
    for index, raw_token in enumerate(tokens):
        if raw_token in _CLAUSE_BOUNDARIES and raw_token != ":":
            clause_start = index + 1
            continue
        number_token = (
            raw_token
            if raw_token[0].isdigit()
            else _NUMBER_WORDS.get(raw_token)
        )
        if number_token is not None:
            number = _number_key(number_token)
            if number:
                label = tokens[clause_start:index]
                if ":" in label:
                    label = label[: len(label) - 1 - label[::-1].index(":")]
                preceding_words = [
                    token
                    for token in label
                    if token not in _CLAUSE_BOUNDARIES
                    and not token[0].isdigit()
                    and token not in _SEMANTIC_STOPWORDS
                    and (len(token) >= 3 or token == "r$")
                ]
                relation = _field_relation(preceding_words)
                if relation is None:
                    following_words: list[str] = []
                    for following_token in tokens[index + 1 :]:
                        following_number = (
                            following_token
                            if following_token[0].isdigit()
                            else _NUMBER_WORDS.get(following_token)
                        )
                        if following_token in _CLAUSE_BOUNDARIES or following_number is not None:
                            break
                        if (
                            following_token not in _SEMANTIC_STOPWORDS
                            and (len(following_token) >= 3 or following_token == "r$")
                        ):
                            following_words.append(following_token)
                    relation = _field_relation(following_words)
                relations.append((number, relation))
            clause_start = index
    return relations


def _normalized_text(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or "").lower())
    return "".join(character for character in raw if not unicodedata.combining(character))


def _without_candidate_identifier(value: Any, candidate_id: Optional[int]) -> str:
    """Remove one explicit candidate-id occurrence without erasing equal claim values."""

    text = _normalized_text(value)
    if candidate_id is None:
        return text
    candidate_token = re.escape(str(candidate_id))
    return re.sub(
        rf"(?:\b(?:candidato|candidate)\s*[:#-]?\s*|@)"
        rf"(?<!\d){candidate_token}(?!\d)",
        " ",
        text,
        count=1,
    )


def _number_key(token: str) -> Optional[str]:
    """Normalize common Brazilian/decimal spellings to one value key."""

    raw = token.replace(" ", "")
    try:
        if "," in raw:
            integer, fraction = raw.rsplit(",", 1)
            normalized = f"{integer.replace('.', '')}.{fraction}"
        elif "." in raw:
            pieces = raw.split(".")
            if len(pieces) > 1 and all(len(piece) == 3 for piece in pieces[1:]):
                normalized = "".join(pieces)
            else:
                normalized = raw
        else:
            normalized = raw
        value = Decimal(normalized)
    except (InvalidOperation, ValueError):
        digits = "".join(character for character in raw if character.isdigit())
        return digits or None
    result = format(value, "f")
    if "." in result:
        result = result.rstrip("0").rstrip(".")
    return result or "0"


def _semantic_atoms(value: Any) -> set[tuple[str, str, int]]:
    """Return content atoms with deterministic local negation polarity."""

    atoms: set[tuple[str, str, int]] = set()
    recent: list[str] = []
    for raw_token in _TOKEN_RE.findall(_normalized_text(value)):
        if raw_token[0] in _CLAUSE_BOUNDARIES:
            recent.clear()
            continue
        token = raw_token
        polarity = -1 if sum(item in _NEGATION_WORDS for item in recent[-4:]) % 2 else 1
        number_token = token if token[0].isdigit() else _NUMBER_WORDS.get(token)
        if number_token is not None:
            normalized_number = _number_key(number_token)
            if normalized_number:
                atoms.add(("number", normalized_number, polarity))
        elif len(token) >= 3:
            if token not in _SEMANTIC_STOPWORDS:
                atoms.add(("word", token, polarity))
        recent.append(token)
    return atoms


def semantic_tokens(value: Any) -> tuple[set[str], set[str]]:
    """Return accent-insensitive content words and normalized numeric anchors."""

    words: set[str] = set()
    numbers: set[str] = set()
    for kind, token, _polarity in _semantic_atoms(value):
        (numbers if kind == "number" else words).add(token)
    return words, numbers


def semantic_support_error(
    claim_text: Any,
    evidence_quotes: Iterable[Any],
    *,
    candidate_id: Optional[int] = None,
) -> Optional[str]:
    """Explain why evidence quotes do not support a canonical claim.

    This is deliberately a small deterministic domain rule.  Both runtime
    admission and offline evaluation use it, so an evaluator cannot bless a
    provenance relationship that the canonical ledger would reject.
    """

    text = str(claim_text or "").strip()
    semantic_claim = _without_candidate_identifier(text, candidate_id)
    claim_atoms = _semantic_atoms(semantic_claim)
    claim_words = {token for kind, token, _ in claim_atoms if kind == "word"}
    claim_numbers = {token for kind, token, _ in claim_atoms if kind == "number"}
    claim_word_atoms = {
        (token, polarity)
        for kind, token, polarity in claim_atoms
        if kind == "word"
    }
    claim_number_relations = _number_relations(semantic_claim)

    combined_numbers: set[str] = set()
    combined_word_atoms: set[tuple[str, int]] = set()
    evidence_number_relations: list[tuple[str, Optional[str]]] = []
    for quote in evidence_quotes:
        clean_quote = str(quote or "").strip()
        if not clean_quote:
            return "Admitted evidence needs a verified quote before supporting an established claim"
        quote_atoms = _semantic_atoms(clean_quote)
        quote_words = {token for kind, token, _ in quote_atoms if kind == "word"}
        quote_numbers = {token for kind, token, _ in quote_atoms if kind == "number"}
        combined_word_atoms.update(
            (token, polarity)
            for kind, token, polarity in quote_atoms
            if kind == "word"
        )
        evidence_number_relations.extend(_number_relations(clean_quote))
        if any(
            (kind, token, -polarity) in quote_atoms
            for kind, token, polarity in claim_atoms
        ):
            return f"Admitted evidence contradicts claim: {text}"
        if claim_words or claim_numbers:
            if not (
                claim_atoms & quote_atoms
                or claim_words & quote_words
                or claim_numbers & quote_numbers
            ):
                return f"Admitted evidence does not semantically support claim: {text}"
        combined_numbers.update(quote_numbers)

    missing_numbers = sorted(claim_numbers - combined_numbers)
    if missing_numbers:
        return (
            "Admitted evidence does not semantically support numeric claim anchors "
            f"{missing_numbers!r}: {text}"
        )
    incompatible_relations = [
        (number, claim_relation)
        for number, claim_relation in claim_number_relations
        if number in claim_numbers
        and not any(
            evidence_number == number
            and (
                claim_relation is None
                or claim_relation == evidence_relation
            )
            for evidence_number, evidence_relation in evidence_number_relations
        )
    ]
    if incompatible_relations:
        return f"Admitted evidence does not semantically support claim: {text}"
    # Numeric anchors are necessary for a numeric claim, but never sufficient:
    # the quote must also carry at least one same-polarity content word.  This
    # prevents unrelated fields such as ``prazo: 30 dias`` and ``preço: R$ 30``
    # from being admitted merely because their values collide.
    shared_words = {
        token
        for token, polarity in claim_word_atoms
        if (token, polarity) in combined_word_atoms
    }
    if claim_numbers and not shared_words:
        return f"Admitted evidence does not semantically support claim: {text}"
    if claim_words and not claim_numbers:
        minimum_shared = 1 if len(claim_words) <= 2 else 2
        if len(shared_words) < minimum_shared:
            return f"Admitted evidence does not semantically support claim: {text}"
    return None


__all__ = ["semantic_support_error", "semantic_tokens"]
