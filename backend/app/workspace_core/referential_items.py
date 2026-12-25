"""Validate item edits at the formal confirmation boundary."""

import json
from typing import Any

from app.entry_preparation.proposal import EntryProposalItem


_EDITABLE_FIELDS = frozenset({"numero", "descricao", "unidade", "quantidade", "incluir_na_pesquisa"})


def _index(rows: Any) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise ValueError("Itens do referencial devem formar uma lista")
    by_key = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Item do referencial inválido")
        key = row.get("item_key")
        if not isinstance(key, str) or not key or key != key.strip() or key in by_key:
            raise ValueError("Identidade de item inválida ou duplicada")
        by_key[key] = row
    return by_key


def _validate_row(row: dict) -> None:
    # Share the Home field rules, not its preparation workflow. Do not silently
    # substitute the normalized model for the exact human-reviewed proposal.
    item = EntryProposalItem.model_validate(row, strict=True)
    if (item.descricao != row.get("descricao") or item.unidade != row.get("unidade")
        or item.numero != str(row.get("numero"))):
        raise ValueError("Revise a descrição, unidade e numeração do item")
    if item.incluir_na_pesquisa and not item.unidade:
        raise ValueError("Item incluído na pesquisa exige unidade")
    if item.confirmacao_excepcional and item.base_oficial is None:
        raise ValueError("Confirmação excepcional exige base oficial")
    if item.base_oficial is not None and item.incluir_na_pesquisa and not item.confirmacao_excepcional:
        raise ValueError("Item com base oficial exige confirmação excepcional para inclusão")


def _protected(row: dict) -> str:
    return json.dumps({k: v for k, v in row.items() if k not in _EDITABLE_FIELDS}, sort_keys=True)


def validate_item_edits(base_rows: Any, proposed_rows: Any) -> list[dict]:
    base, proposed = _index(base_rows), _index(proposed_rows)
    confirmed = []
    for key, row in proposed.items():
        if key not in base:
            _validate_row(row)
            if row.get("source_refs") or row.get("base_oficial") is not None or row.get("confirmacao_excepcional"):
                raise ValueError("Novo item manual não pode atribuir proveniência ou exceção")
            confirmed.append(row)
            continue
        original = base[key]
        if json.dumps(row, sort_keys=True) == json.dumps(original, sort_keys=True):
            confirmed.append(original)
            continue  # Existing historical rows are not rewritten or revalidated.
        # A historical split description may be replaced by one complete field.
        # No other protected field becomes editable through this compatibility path.
        original_fields = {k: v for k, v in original.items() if k != "especificacao"}
        if _protected(row) != _protected(original_fields):
            raise ValueError("A identidade e a proveniência do item devem ser preservadas")
        if "especificacao" in original:
            specification = original.get("especificacao")
            description = original.get("descricao") or ""
            if specification:
                description = f"{description}\n\n{specification}"
            canonical = {**original_fields, "descricao": description,
                         "numero": str(original.get("numero"))}
            if row == canonical:
                confirmed.append(original)
                continue
        _validate_row(row)
        confirmed.append(row)
    return confirmed
