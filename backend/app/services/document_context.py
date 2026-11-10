"""Bounded source selection and coverage shared by local and PNCP documents."""

import re
from typing import Any, Dict, List


def _document_pages(
    extraction: Dict[str, Any],
    pdf_path: str,
) -> List[Dict[str, Any]]:
    # Legacy/OCR/archive extractors may have text without a page map. Keep it;
    # an unknown page is a provenance limitation, not a reason to omit a source.
    pages = extraction.get("paginas") or [{"texto": extraction.get("texto", "")}]
    return [
        {**page, "pagina": page.get("pagina"), "pdf_path": pdf_path}
        for page in pages
    ]


def _select_document_passages(
    pages: List[Dict[str, Any]],
    max_chars: int,
    *,
    prefer_prices: bool = False,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Bound source plus citation labels; never split lines or infer absence."""
    passages = []
    for page in pages:
        lines = page["texto"].splitlines(keepends=True)
        start = offset = 0
        while start < len(lines):
            end, length = start, 0
            while end < len(lines):
                if end > start and length + len(lines[end]) > 6_000:
                    break
                length += len(lines[end])
                end += 1
            text = "".join(lines[start:end])
            passages.append(
                {
                    **page,
                    "texto": text,
                    "char_offset": offset,
                    "char_end": offset + length,
                    "linha_inicio": start + 1,
                    "linha_fim": end,
                    "cabecalho": "".join(lines[: min(start, 8)]) if start else "",
                }
            )
            start, offset = end, offset + length

    order = list(range(len(passages)))
    if prefer_prices:
        order.sort(
            key=lambda index: not bool(
                re.search(
                    r"R\$|\d[\d.]*,\d{2}\b",
                    passages[index]["texto"],
                )
            )
        )
    selected: dict[int, str] = {}
    remaining = max_chars
    for index in order:
        passage = passages[index]
        header = passage["cabecalho"]
        rendered = (
            f"Arquivo: {passage['pdf_path']} | Página: "
            f"{passage['pagina'] or 'desconhecida'} | Linhas: "
            f"{passage['linha_inicio']}-{passage['linha_fim']}\n"
            + (f"Cabeçalho da fonte:\n{header}\nTrecho:\n" if header else "")
            + passage["texto"]
        )
        cost = len(rendered) + (2 if selected else 0)
        if cost <= remaining:
            selected[index] = rendered
            remaining -= cost
    indices = sorted(selected)
    return (
        [passages[index] for index in indices],
        [passage for index, passage in enumerate(passages) if index not in selected],
        "\n\n".join(selected[index] for index in indices),
    )


def _passage_reference(passage: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: passage[key]
        for key in (
            "pdf_path",
            "pagina",
            "char_offset",
            "char_end",
            "linha_inicio",
            "linha_fim",
        )
    }


def _document_coverage(extraction, pages, selected, pending, context, budget):
    total = extraction.get("paginas_total")
    processed = extraction.get("paginas_processadas", 0)
    page_metadata = bool(pages) and all(page["pagina"] is not None for page in pages)
    empty_pages = [page["pagina"] for page in pages if not page["texto"].strip()]
    unextracted = (
        [processed + 1, total] if processed < total else []
    ) if total is not None else None
    return {
        "paginas_total": total,
        "paginas_processadas": processed,
        "limite_paginas": extraction.get("limite_paginas"),
        "paginas_incluidas": sorted(
            {page["pagina"] for page in selected if page["pagina"] is not None}
        ),
        "paginas_nao_extraidas": unextracted,
        "paginas_sem_texto": empty_pages,
        "metadados_pagina_completos": page_metadata,
        "limite_caracteres": budget,
        "caracteres_contexto": len(context),
        "caracteres_disponiveis": sum(len(page["texto"]) for page in pages),
        "corte_contexto": bool(pending),
        "trechos_pendentes": [_passage_reference(page) for page in pending],
        "completa": bool(
            total is not None
            and processed == total
            and page_metadata
            and not pending
            and not empty_pages
            and extraction.get("metodo") != "pdfplumber_parcial"
        ),
    }


def _coverage_summary(coverage: Dict[str, Any]) -> str:
    if coverage["completa"]:
        return "Cobertura textual completa da fonte extraída; conclusões limitadas a essa fonte."
    return (
        "Cobertura parcial: "
        f"{coverage['paginas_processadas']}/{coverage['paginas_total'] or 'total desconhecido'} "
        f"páginas extraídas; {len(coverage['trechos_pendentes'])} trechos pendentes por "
        "orçamento de contexto. Consultar cobertura para páginas não extraídas, sem texto "
        "ou sem metadados. O resultado não permite concluir ausência documental ou de preços."
    )
