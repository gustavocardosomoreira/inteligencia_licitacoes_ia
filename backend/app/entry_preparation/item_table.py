"""Deterministic import of the user-owned item relation."""

from __future__ import annotations

import csv
from io import StringIO
import math
from pathlib import Path
import re
from typing import Any

from openpyxl import load_workbook


COLUMNS = ("item", "descrição", "unidade", "quantidade")
SEARCH_COLUMN = "pesquisar"
ITEM_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]+)*")
QUANTITY_PATTERN = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]+)?")
CATALOG_REFERENCE = re.compile(
    r"\b(?:CATMAT|CATSER)\s*(?:(?:código|codigo|n[º°.]?)\s*)?[:#–-]?\s*[0-9]+\b",
    re.IGNORECASE,
)


def without_catalog_reference(description: str) -> str:
    return CATALOG_REFERENCE.sub("", description).strip()


def table_warnings(items: list[dict[str, Any]]) -> list[str]:
    warnings, seen = [], set()
    for position, item in enumerate(items, start=1):
        number = item["numero"]
        prefix = f"Tabela, posição {position}, item {number}: "
        if number in seen:
            warnings.append(prefix + "identificador repetido; conferir.")
        seen.add(number)
        if item["unidade"] is None:
            warnings.append(prefix + "unidade não informada.")
        if item["quantidade"] is None:
            warnings.append(prefix + "quantidade não informada.")
    return warnings


class ItemTableError(ValueError):
    def __init__(self, message: str, field_errors: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.field_errors = field_errors or []


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _columns(row: list[Any]) -> dict[str, int]:
    normalized = [_text(cell).casefold() for cell in row]
    if any(normalized.count(column) != 1 for column in COLUMNS):
        raise ItemTableError(
            "A primeira linha preenchida deve conter uma única coluna Item, Descrição, "
            "Unidade e Quantidade."
        )
    if normalized.count(SEARCH_COLUMN) > 1:
        raise ItemTableError("A coluna opcional Pesquisar não pode se repetir.")
    return {
        column: normalized.index(column)
        for column in (*COLUMNS, SEARCH_COLUMN) if column in normalized
    }


def _include_in_search(value: Any) -> bool:
    text = _text(value).casefold()
    if text in {"", "sim"}:
        return True
    if text == "não":
        return False
    raise ValueError("use Sim ou Não; vazio significa Sim")


def _quantity(value: Any) -> float | None:
    if not _text(value):
        return None
    if isinstance(value, bool):
        raise ValueError("use um número positivo")
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = _text(value)
        if not QUANTITY_PATTERN.fullmatch(text):
            raise ValueError("use um número positivo no formato brasileiro, como 1.000,50")
        number = float(text.replace(".", "").replace(",", "."))
    if not math.isfinite(number) or number <= 0:
        raise ValueError("use um número finito maior que zero")
    return number


def _csv_rows(path: Path) -> list[list[Any]]:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    if "\x00" in text:
        raise ItemTableError("O arquivo não é um CSV legível.")
    candidates = []
    for delimiter in (",", ";"):
        try:
            rows = list(csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True))
            first = next(row for row in rows if any(_text(value) for value in row))
            _columns(first)
            candidates.append(rows)
        except (csv.Error, StopIteration, ItemTableError):
            continue
    if len(candidates) != 1:
        raise ItemTableError(
            "Não foi possível reconhecer as quatro colunas no CSV. Use vírgula ou ponto "
            "e vírgula como separador e cabeçalhos Item, Descrição, Unidade e Quantidade."
        )
    return candidates[0]


def _xlsx_rows(path: Path) -> list[list[Any]]:
    # A stream also supports the store's opaque .upload suffix.
    with path.open("rb") as stream:
        workbook = load_workbook(stream, read_only=True, data_only=False)
        try:
            rows = []
            columns = None
            for row in workbook.worksheets[0].iter_rows():
                values = []
                for index, cell in enumerate(row):
                    value = cell.value
                    if columns is not None and index in columns.values() and cell.data_type == "f":
                        raise ItemTableError(
                            f"Linha {cell.row}: substitua fórmulas nas colunas importadas por valores."
                        )
                    # Preserve simple ordinal formatting such as 001 or 1.10.
                    if (columns is not None and index == columns["item"]
                            and isinstance(value, (int, float)) and not isinstance(value, bool)):
                        fmt = cell.number_format
                        if re.fullmatch(r"0+(?:\.0+)?", fmt):
                            decimals = len(fmt.split(".")[1]) if "." in fmt else 0
                            width = len(fmt)
                            value = f"{value:0{width}.{decimals}f}"
                    values.append(value)
                rows.append(values)
                if columns is None and any(_text(value) for value in values):
                    columns = _columns(values)
            return rows
        finally:
            workbook.close()


def read_item_table(path: Path, filename: str) -> dict[str, Any]:
    suffix = Path(filename).suffix.casefold()
    try:
        if suffix == ".csv":
            rows = _csv_rows(path)
        elif suffix == ".xlsx":
            rows = _xlsx_rows(path)
        else:
            raise ItemTableError("Envie a tabela de itens em .xlsx ou .csv.")
    except ItemTableError:
        raise
    except Exception as exc:
        raise ItemTableError("Não foi possível ler a tabela de itens. Confira o arquivo.") from exc

    header_index = next(
        (i for i, row in enumerate(rows) if any(_text(value) for value in row)), None,
    )
    if header_index is None:
        raise ItemTableError("A tabela de itens está vazia.")
    columns = _columns(rows[header_index])
    items, errors = [], []
    for line, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        values = {
            key: row[index] if index < len(row) else None for key, index in columns.items()
        }
        if not any(_text(values[key]) for key in COLUMNS):
            continue
        number, description = _text(values["item"]), _text(values["descrição"])
        description = without_catalog_reference(description)
        if not ITEM_PATTERN.fullmatch(number):
            errors.append({"field": f"linha.{line}.Item", "message": "use numeração como 1 ou 1.2"})
        if not description:
            errors.append({"field": f"linha.{line}.Descrição", "message": "descrição obrigatória"})
        unit = _text(values["unidade"]) or None
        try:
            quantity = _quantity(values["quantidade"])
        except (ValueError, OverflowError) as exc:
            errors.append({"field": f"linha.{line}.Quantidade", "message": str(exc)})
            quantity = None
        try:
            include = _include_in_search(values.get(SEARCH_COLUMN))
        except ValueError as exc:
            errors.append({"field": f"linha.{line}.Pesquisar", "message": str(exc)})
            include = True
        items.append({
            "numero": number, "descricao": description, "unidade": unit,
            "quantidade": quantity, "incluir_na_pesquisa": include,
        })
    if errors:
        raise ItemTableError("Corrija as linhas indicadas na tabela de itens.", errors)
    if not items:
        raise ItemTableError("A tabela deve conter pelo menos um item.")
    return {"items": items, "warnings": table_warnings(items)}
