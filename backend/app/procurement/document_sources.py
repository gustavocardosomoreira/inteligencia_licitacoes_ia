"""Durable document versions and source-bound passages; no model or remote I/O.

``publish`` is a server-only boundary: its source and path must come from scoped
Procurement acquisition, never tool arguments. ``root`` is the downloads root
(also injectable in tests); model-facing operations accept opaque references.
The caller must still authorize the Workspace/candidate before and after I/O.
"""

from __future__ import annotations

import base64
import binascii
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from app.procurement.documents import DEFAULT_DOCUMENT_STORAGE
from app.services.archive_manifest import ArchiveInspectionPolicy
from app.services.pdf_extraction import detectar_formato_by_bytes


_SOURCE_REF = re.compile(r"ds1_[0-9a-f]{64}\Z")
_PASSAGE_REF = re.compile(r"dp1_[0-9a-f]{64}\Z")
_SOURCE_FIELDS = (
    "source_identity", "arquivo_id", "source_type", "source_entity_id",
    "source_document_name", "numero_controle_pncp",
)
_EXTRACTION_FIELDS = (
    "texto", "paginas", "paginas_total", "paginas_processadas", "limite_paginas",
    "pagina_inicial", "ocr_aplicado", "metodo", "arquivos_extraidos",
    "arquivos_no_zip", "arquivos_no_archive", "source_hash",
)
_LIMITS = ArchiveInspectionPolicy()
MAX_READ_CHARS = 100_000


class DocumentSourceError(ValueError):
    """Actionable public failure whose message never contains local paths."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _resolved_path(path: Path) -> Path:
    resolved = path.resolve()
    if os.name == "nt":
        # During concurrent mkdir, Windows realpath may return the extended
        # spelling of the same path. Normalize both roots and descendants.
        value = str(resolved)
        if value.startswith("\\\\?\\UNC\\"):
            resolved = Path("\\\\" + value[8:])
        elif value.startswith("\\\\?\\"):
            resolved = Path(value[4:])
    return resolved


class DocumentSourceStore:
    """Content-addressed snapshots and their immutable original evidence files."""

    def __init__(self, root: str | Path | None = None):
        try:
            self._root = _resolved_path(Path(root if root is not None else DEFAULT_DOCUMENT_STORAGE))
        except (OSError, RuntimeError, TypeError, ValueError):
            raise DocumentSourceError("source_unavailable", "Armazenamento documental indisponível.") from None
        self._snapshots = self._root / "document_sources"

    def _contained(self, path: Path) -> Path:
        try:
            resolved = _resolved_path(path)
        except (OSError, RuntimeError, ValueError):
            raise DocumentSourceError("source_unavailable", "Armazenamento documental indisponível.") from None
        if not resolved.is_relative_to(self._root):
            raise DocumentSourceError("source_unavailable", "Arquivo fora do armazenamento documental.")
        return resolved

    @staticmethod
    def _install(staged: Path, destination: Path) -> None:
        # link is an atomic create-if-absent, including across concurrent stores.
        # A version that already exists is never replaced.
        try:
            os.link(staged, destination)
        except FileExistsError:
            pass

    @staticmethod
    def _discard(staged: Path) -> None:
        try:
            staged.unlink(missing_ok=True)
        except OSError:
            # A leftover unpublished staging file is harmless and never read.
            pass

    def _copy_proof(self, path: str) -> tuple[str, str]:
        staged_path = None
        try:
            original = self._contained(Path(path))
            folder = self._contained(self._snapshots / "evidence")
            folder.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with original.open("rb") as source, tempfile.NamedTemporaryFile(
                dir=folder, prefix=".source-", delete=False,
            ) as staged:
                staged_path = Path(staged.name)
                header = source.read(8)
                format_name = detectar_formato_by_bytes(header)
                suffix = "." + (format_name if format_name != "desconhecido" else "bin")
                limit = (
                    _LIMITS.max_archive_bytes
                    if format_name in {"zip", "rar", "7z"}
                    else _LIMITS.max_member_bytes
                )
                chunk = header
                while chunk:
                    size += len(chunk)
                    if size > limit:
                        raise DocumentSourceError("source_unavailable", "Documento excede o limite de arquivo existente.")
                    digest.update(chunk)
                    staged.write(chunk)
                    chunk = source.read(_LIMITS.read_chunk_bytes)
                if not size:
                    raise DocumentSourceError("source_unavailable", "Arquivo documental vazio.")
                staged.flush()
                os.fsync(staged.fileno())
            source_hash = digest.hexdigest()
            self._install(staged_path, self._contained(folder / (source_hash + suffix)))
            return source_hash, suffix
        except (OSError, TypeError, ValueError) as exc:
            if isinstance(exc, DocumentSourceError):
                raise
            raise DocumentSourceError("source_unavailable", "Não foi possível preservar o arquivo documental.") from None
        finally:
            if staged_path is not None:
                self._discard(staged_path)

    @contextmanager
    def staged_source(self):
        """Private temporary acquisition space under the proof storage root."""
        self._root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self._root, prefix=".acquisition-") as folder:
            yield Path(folder)

    def describe(self, source_ref: str, *, workspace_id: str) -> dict:
        return self._metadata(self._load(source_ref, workspace_id))

    def publish(
        self, *, workspace_id: str, candidate_id: int | None, source: dict,
        extraction: dict, pdf_path: str,
    ) -> dict:
        """Freeze scoped acquisition output, its full text/map and binary proof.

        Equal versions have equal refs. ``pdf_path`` must be inside ``root``.
        Pass the full result of ``extrair_de_arquivo``, including its binary
        ``source_hash``. Hashless cached extractions must be refreshed first.
        """
        try:
            if not _nonempty(workspace_id) or not isinstance(source, dict):
                raise DocumentSourceError("invalid_source_ref", "Workspace e fonte canônicos são obrigatórios.")
            reference = source.get("source_type") == "referencia"
            if reference:
                if candidate_id is not None or source.get("numero_controle_pncp") is not None or not _nonempty(source.get("source_entity_id")):
                    raise DocumentSourceError("invalid_source_ref", "Fonte da necessidade exige revisão canônica.")
            elif type(candidate_id) is not int or candidate_id < 1 or not _nonempty(source.get("numero_controle_pncp")):
                raise DocumentSourceError("invalid_source_ref", "Candidato e contratação PNCP canônicos são obrigatórios.")
            if not _nonempty(source.get("source_identity")):
                raise DocumentSourceError("invalid_source_ref", "Identidade canônica da fonte ausente.")
            file_id = source.get("arquivo_id")
            if not ((type(file_id) is int and file_id > 0) or _nonempty(file_id)):
                raise DocumentSourceError("invalid_source_ref", "Identidade canônica do arquivo ausente.")
            if source.get("source_type") not in {"contratacao", "ata", "contrato", "referencia"}:
                raise DocumentSourceError("invalid_source_ref", "Tipo canônico de fonte inválido.")
            if any(source.get(key) is not None and not _nonempty(source[key]) for key in (
                "source_entity_id", "source_document_name",
            )):
                raise DocumentSourceError("invalid_source_ref", "Metadados canônicos da fonte inválidos.")
            if isinstance(extraction, dict) and extraction.get("metodo") == "erro_fonte_alterada":
                raise DocumentSourceError("source_changed", "O arquivo documental mudou durante a extração.")
            if not isinstance(extraction, dict) or not _nonempty(extraction.get("texto")):
                raise DocumentSourceError("source_unavailable", "Fonte sem texto legível; retome a extração.")
            if not isinstance(extraction.get("source_hash"), str) or not re.fullmatch(r"[0-9a-f]{64}", extraction["source_hash"]):
                raise DocumentSourceError("source_unavailable", "Extração sem versão binária comprovada; refaça a extração da fonte.")
            for key in ("paginas_total", "paginas_processadas", "limite_paginas", "pagina_inicial"):
                value = extraction.get(key)
                if value is not None and (type(value) is not int or value < (1 if key in {"limite_paginas", "pagina_inicial"} else 0)):
                    raise DocumentSourceError("source_unavailable", "Metadados de extração inválidos.")
            pages = extraction.get("paginas")
            if pages is not None and not isinstance(pages, list):
                raise DocumentSourceError("source_unavailable", "Mapa de páginas inválido.")
            if pages:
                if not isinstance(pages, list) or any(
                    not isinstance(page, dict) or not isinstance(page.get("texto"), str)
                    or type(page.get("pagina")) is not int or page["pagina"] < 1
                    for page in pages
                ):
                    raise DocumentSourceError("source_unavailable", "Mapa de páginas inválido.")
                if len({page["pagina"] for page in pages}) != len(pages) or (
                    "\n".join(page["texto"] for page in pages).strip() != extraction["texto"].strip()
                ):
                    raise DocumentSourceError("source_unavailable", "Texto integral e mapa de páginas não correspondem.")
                total = extraction.get("paginas_total")
                if total is not None and max(page["pagina"] for page in pages) > total:
                    raise DocumentSourceError("source_unavailable", "Mapa de páginas fora do documento.")
            members = extraction.get("arquivos_extraidos")
            if members is not None and (not isinstance(members, list) or any(
                not isinstance(member, dict) or not isinstance(member.get("texto"), str)
                or not _nonempty(member.get("nome_arquivo")) for member in members
            )):
                raise DocumentSourceError("source_unavailable", "Metadados dos membros do arquivo inválidos.")
            payload = {
                "version": 1,
                "workspace_id": workspace_id,
                "candidate_id": candidate_id,
                **{key: source.get(key) for key in _SOURCE_FIELDS},
                "extraction": {key: extraction[key] for key in _EXTRACTION_FIELDS if key in extraction},
            }
            source_hash, suffix = self._copy_proof(pdf_path)
            if extraction["source_hash"] != source_hash:
                raise DocumentSourceError("source_changed", "A extração e o arquivo de evidência pertencem a versões diferentes.")
            payload.update(source_hash=source_hash, proof_suffix=suffix)
            encoded = _json(payload)
            source_ref = "ds1_" + _digest(encoded)
            destination = self._contained(self._snapshots / (source_ref + ".json"))
            staged_path = None
            try:
                with tempfile.NamedTemporaryFile(dir=self._snapshots, prefix=".snapshot-", delete=False) as staged:
                    staged_path = Path(staged.name)
                    staged.write(encoded)
                    staged.flush()
                    os.fsync(staged.fileno())
                self._install(staged_path, destination)
            finally:
                if staged_path is not None:
                    self._discard(staged_path)
            return {"source_ref": source_ref, **self._metadata(self._load(source_ref, workspace_id))}
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            if isinstance(exc, DocumentSourceError):
                raise
            raise DocumentSourceError("source_unavailable", "Não foi possível publicar a fonte documental.") from None

    @staticmethod
    def _metadata(payload: dict) -> dict:
        return {
            **{key: payload.get(key) for key in _SOURCE_FIELDS},
            "candidate_id": payload["candidate_id"],
            "source_hash": payload["source_hash"],
            "snapshot_version": payload["version"],
            "extraction_version": _digest(_json(payload["extraction"])),
            "paginas_processadas": payload["extraction"].get("paginas_processadas"),
            "paginas_total": payload["extraction"].get("paginas_total"),
            "ocr_aplicado": payload["extraction"].get("ocr_aplicado"),
            "metodo_extracao": payload["extraction"].get("metodo"),
        }

    def _proof_path(self, payload: dict) -> Path:
        return self._contained(
            self._snapshots / "evidence" / (payload["source_hash"] + payload["proof_suffix"])
        )

    def _load(self, source_ref: str, workspace_id: str) -> dict:
        if not _nonempty(workspace_id) or not isinstance(source_ref, str) or not _SOURCE_REF.fullmatch(source_ref):
            raise DocumentSourceError("invalid_source_ref", "Referência de fonte inválida.")
        try:
            encoded = self._contained(self._snapshots / (source_ref + ".json")).read_bytes()
            if "ds1_" + _digest(encoded) != source_ref:
                raise DocumentSourceError("source_changed", "O snapshot documental foi alterado.")
            payload = json.loads(encoded)
            if payload["workspace_id"] != workspace_id:
                raise DocumentSourceError("invalid_source_ref", "Fonte não pertence ao Workspace autorizado.")
            proof = self._proof_path(payload)
            with proof.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != payload["source_hash"]:
                raise DocumentSourceError("source_changed", "O arquivo de evidência foi alterado.")
            return payload
        except (OSError, KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, DocumentSourceError):
                raise
            raise DocumentSourceError("source_unavailable", "Versão documental indisponível; retome a leitura da fonte.") from None

    @staticmethod
    def _units(payload: dict) -> list[dict]:
        extraction = payload["extraction"]
        if payload["proof_suffix"] in {".zip", ".rar", ".7z"}:
            members = extraction.get("arquivos_extraidos") or []
            return [
                {
                    "texto": member["texto"], "pagina": None,
                    # The legacy ZIP extractor retained only a basename. Do
                    # not pretend it identifies a full/nested archive path.
                    "arquivo_membro": member.get("nome_arquivo"),
                }
                for member in members if member.get("texto")
            ] or [{"texto": extraction.get("texto", ""), "pagina": None}]
        return extraction.get("paginas") or [{"texto": extraction.get("texto", ""), "pagina": None}]

    @staticmethod
    def _passage_content(units: list[dict], index: int, start: int, end: int) -> dict:
        unit = units[index]
        return {
            "texto": unit["texto"][start:end],
            "pagina": unit.get("pagina"),
            "char_offset": start,
            "char_end": end,
            **({"arquivo_membro": unit["arquivo_membro"]} if "arquivo_membro" in unit else {}),
        }

    def _issue_passage(self, source_ref: str, index: int, start: int, end: int) -> str:
        """Persist proof that this exact source slice crossed the read boundary."""
        record = {
            "version": 1,
            "source_ref": source_ref,
            "index": index,
            "start": start,
            "end": end,
        }
        encoded = _json(record)
        passage_id = "dp1_" + _digest(encoded)
        folder = self._contained(self._snapshots / "passages")
        destination = self._contained(folder / (passage_id + ".json"))
        staged_path = None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                current = destination.read_bytes()
                if current != encoded or "dp1_" + _digest(current) != passage_id:
                    raise DocumentSourceError("source_changed", "O comprovante de leitura foi alterado.")
                return passage_id
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".passage-", delete=False) as staged:
                staged_path = Path(staged.name)
                staged.write(encoded)
                staged.flush()
                os.fsync(staged.fileno())
            self._install(staged_path, destination)
            current = destination.read_bytes()
            if current != encoded or "dp1_" + _digest(current) != passage_id:
                raise DocumentSourceError("source_changed", "O comprovante de leitura foi alterado.")
            return passage_id
        except OSError:
            raise DocumentSourceError("source_unavailable", "Não foi possível preservar o comprovante de leitura.") from None
        finally:
            if staged_path is not None:
                self._discard(staged_path)

    def _load_passage(self, passage_id: str) -> dict:
        if not isinstance(passage_id, str) or not _PASSAGE_REF.fullmatch(passage_id):
            raise DocumentSourceError("invalid_passage_ref", "Trecho inválido ou pertencente a outra fonte/versão.")
        try:
            encoded = self._contained(
                self._snapshots / "passages" / (passage_id + ".json")
            ).read_bytes()
            if "dp1_" + _digest(encoded) != passage_id:
                raise DocumentSourceError("invalid_passage_ref", "Trecho inválido ou pertencente a outra fonte/versão.")
            record = json.loads(encoded)
            if set(record) != {"version", "source_ref", "index", "start", "end"} or record["version"] != 1:
                raise ValueError
            if not isinstance(record["source_ref"], str) or not _SOURCE_REF.fullmatch(record["source_ref"]):
                raise ValueError
            if any(type(record[key]) is not int for key in ("index", "start", "end")):
                raise ValueError
            return record
        except DocumentSourceError:
            raise
        except (OSError, TypeError, ValueError, KeyError, json.JSONDecodeError):
            raise DocumentSourceError("invalid_passage_ref", "Trecho inválido ou pertencente a outra fonte/versão.") from None

    def _passage(self, source_ref: str, units: list[dict], index: int, start: int, end: int) -> dict:
        return {
            "passage_id": self._issue_passage(source_ref, index, start, end),
            **self._passage_content(units, index, start, end),
        }

    @staticmethod
    def _selection(paginas: Any, busca_literal: Any) -> dict:
        if paginas is not None and busca_literal is not None:
            raise DocumentSourceError("invalid_source_ref", "Páginas, busca literal e cursor são seletores mutuamente exclusivos.")
        if paginas is not None and (
            not isinstance(paginas, list) or not paginas
            or any(type(page) is not int or page < 1 for page in paginas)
        ):
            raise DocumentSourceError("invalid_source_ref", "Informe uma lista de páginas positivas.")
        if busca_literal is not None and (
            not _nonempty(busca_literal) or len(busca_literal) > MAX_READ_CHARS
        ):
            raise DocumentSourceError("invalid_source_ref", "Informe uma busca literal textual dentro do limite documental.")
        return {"paginas": sorted(set(paginas)) if paginas is not None else None, "busca_literal": busca_literal}

    @staticmethod
    def _cursor(source_ref: str, selection: dict, position: int, offset: int) -> str:
        encoded = _json({"source_ref": source_ref, "selection": selection, "position": position, "offset": offset})
        return "dc1_" + base64.urlsafe_b64encode(encoded).decode("ascii") + "." + _digest(encoded)

    def _decode_cursor(self, cursor: str, source_ref: str) -> tuple[dict, int, int]:
        # The checksum detects malformed/altered state. It is not an authority
        # token: _load and range checks independently enforce scope/version.
        try:
            if not isinstance(cursor, str) or not cursor.startswith("dc1_") or len(cursor) > 4 * MAX_READ_CHARS:
                raise ValueError
            encoded, checksum = cursor[4:].split(".")
            data = base64.b64decode(encoded, altchars=b"-_", validate=True)
            if _digest(data) != checksum:
                raise ValueError
            state = json.loads(data)
            if set(state) != {"source_ref", "selection", "position", "offset"} or state["source_ref"] != source_ref:
                raise ValueError
            selection = state["selection"]
            if set(selection) != {"paginas", "busca_literal"}:
                raise ValueError
            selection = self._selection(**selection)
            position, offset = state["position"], state["offset"]
            if type(position) is not int or position < 0 or type(offset) is not int or offset < 0:
                raise ValueError
            return selection, position, offset
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError, binascii.Error):
            raise DocumentSourceError("invalid_source_ref", "Cursor inválido para esta fonte/versão; retome a leitura.") from None

    @staticmethod
    def _ranges(units: list[dict], selection: dict) -> list[tuple[int, int, int]]:
        pages, literal = selection["paginas"], selection["busca_literal"]
        ranges = []
        for index, unit in enumerate(units):
            if pages is not None and unit.get("pagina") not in pages:
                continue
            text = unit["texto"]
            if literal is None:
                if text:
                    ranges.append((index, 0, len(text)))
                continue
            offset = 0
            while (hit := text.find(literal, offset)) != -1:
                line_start = text.rfind("\n", 0, hit)
                start = text.rfind("\n", 0, max(0, line_start)) + 1
                end = text.find("\n", hit + len(literal))
                end = text.find("\n", end + 1) if end != -1 else -1
                end = end + 1 if end != -1 else len(text)
                if ranges and ranges[-1][0] == index and ranges[-1][2] >= start:
                    ranges[-1] = (index, ranges[-1][1], max(end, ranges[-1][2]))
                else:
                    ranges.append((index, start, end))
                offset = hit + len(literal)
        return ranges

    def _header(self, source_ref: str, units: list[dict], index: int, start: int, budget: int) -> dict:
        if not start:
            return {"cabecalho": ""}
        text = units[index]["texto"]
        lines = text.splitlines(keepends=True)
        # Same eight-line context used by document_context; an oversized header
        # remains addressable rather than preventing cursor progress forever.
        header = "".join(lines[:8])
        inline = header
        if len(inline) > budget // 2:
            inline = lines[0] if lines else ""
        if len(inline) > budget // 2:
            inline = ""
        return {
            "cabecalho": inline,
            "cabecalho_passage_id": self._passage(source_ref, units, index, 0, len(header))["passage_id"],
            "cabecalho_por_referencia": inline != header,
        }

    @staticmethod
    def _pending_pages(payload: dict, units: list[dict]) -> list[list[int]] | None:
        total = payload["extraction"].get("paginas_total")
        if type(total) is not int or total < 1 or any(unit.get("pagina") is None for unit in units):
            return None
        known = {unit["pagina"] for unit in units}
        ranges = []
        for page in range(1, total + 1):
            if page in known:
                continue
            if ranges and ranges[-1][1] == page - 1:
                ranges[-1][1] = page
            else:
                ranges.append([page, page])
        return ranges

    def _coverage(
        self, payload: dict, units: list[dict], selection: dict,
        ranges: list[tuple[int, int, int]], passages: list[dict], *,
        at_start: bool, remaining: bool, max_chars: int, context_chars: int,
    ) -> dict:
        extraction = payload["extraction"]
        pending = self._pending_pages(payload, units)
        mapped = bool(units) and all(unit.get("pagina") is not None for unit in units)
        empty = [unit.get("pagina") for unit in units if not unit["texto"].strip()]
        methods = str(extraction.get("metodo") or "").split("+")
        original_text = extraction.get("metodo") == "texto_original"
        extraction_complete = original_text or (pending == [] and mapped and not empty and "pdfplumber_parcial" not in methods)
        read_complete = at_start and not remaining
        default_selection = selection == {"paginas": None, "busca_literal": None}
        limitations = []
        if not mapped and not original_text:
            limitations.append("paginas_desconhecidas")
        if payload["proof_suffix"] in {".zip", ".rar", ".7z"}:
            limitations.extend(("arquivo_compactado", "identidade_membro_limitada", "paginacao_membros_indisponivel"))
        return {
            "paginas_total": extraction.get("paginas_total"),
            "paginas_processadas": extraction.get("paginas_processadas"),
            "paginas_incluidas": sorted({part["pagina"] for part in passages if part["pagina"] is not None}),
            "paginas_nao_extraidas": pending,
            "paginas_sem_texto": empty,
            "metadados_pagina_completos": mapped,
            "limite_paginas": extraction.get("limite_paginas"),
            "limite_caracteres": max_chars,
            "caracteres_contexto": context_chars,
            "caracteres_disponiveis": sum(len(unit["texto"]) for unit in units),
            "corte_contexto": remaining,
            "limitacoes": limitations,
            "completa": extraction_complete and read_complete and default_selection,
            "extracao": {
                "completa": extraction_complete, "paginas_nao_extraidas": pending,
                "metadados_pagina_completos": mapped,
            },
            "leitura": {
                **selection, "completa": read_complete, "selecao_concluida": not remaining,
                "escopo_busca": "texto_extraido" if selection["busca_literal"] is not None else None,
                "caracteres_disponiveis": sum(end - start for _, start, end in ranges),
                "caracteres_lidos": sum(len(part["texto"]) for part in passages),
            },
        }

    def _extend(self, payload: dict, pages: list[int]) -> tuple[str, dict]:
        """Read only missing physical pages from the frozen original PDF."""
        from app.services.pdf_extraction import extrair_de_arquivo

        if payload["proof_suffix"] != ".pdf" or any(
            unit.get("pagina") is None for unit in self._units(payload)
        ):
            raise DocumentSourceError("source_unavailable", "Seleção por página exige PDF individual com mapa físico de páginas.")
        if len(pages) > 100:
            raise DocumentSourceError("invalid_source_ref", "Selecione até 100 páginas ainda não extraídas por leitura.")
        extraction = dict(payload["extraction"])
        mapped = {page["pagina"]: page for page in extraction["paginas"]}
        windows = []
        for page in pages:
            if windows and windows[-1][1] == page - 1:
                windows[-1][1] = page
            else:
                windows.append([page, page])
        try:
            for first, last in windows:
                result = extrair_de_arquivo(
                    str(self._proof_path(payload)), max_pages=last - first + 1, first_page=first,
                )
                if result.get("metodo") == "erro_fonte_alterada" or (
                    result.get("source_hash") is not None and result["source_hash"] != payload["source_hash"]
                ):
                    raise DocumentSourceError("source_changed", "A extração da faixa pertence a outra versão documental.")
                if not result.get("source_hash"):
                    raise DocumentSourceError("source_unavailable", "A versão da faixa não pôde ser comprovada; a versão anterior permanece disponível.")
                if result.get("paginas_total") != extraction.get("paginas_total"):
                    raise DocumentSourceError("source_changed", "A versão documental não corresponde à faixa solicitada.")
                new_pages = result.get("paginas") or []
                if {page.get("pagina") for page in new_pages} != set(range(first, last + 1)):
                    raise DocumentSourceError("source_unavailable", "A extração da faixa não foi concluída; a versão anterior permanece disponível.")
                mapped.update({page["pagina"]: page for page in new_pages})
                extraction["ocr_aplicado"] = bool(extraction.get("ocr_aplicado") or result.get("ocr_aplicado"))
                methods = set(str(extraction.get("metodo") or "").split("+"))
                methods.add(result.get("metodo") or "desconhecido")
                extraction["metodo"] = "+".join(sorted(methods - {""}))
            extraction.update(
                paginas=[mapped[page] for page in sorted(mapped)],
                paginas_processadas=len(mapped),
                texto="\n".join(mapped[page]["texto"] for page in sorted(mapped)).strip(),
            )
            published = self.publish(
                workspace_id=payload["workspace_id"], candidate_id=payload["candidate_id"],
                source={key: payload.get(key) for key in _SOURCE_FIELDS},
                extraction=extraction, pdf_path=str(self._proof_path(payload)),
            )
            return published["source_ref"], self._load(published["source_ref"], payload["workspace_id"])
        except (OSError, ValueError, TypeError, KeyError) as exc:
            if isinstance(exc, DocumentSourceError):
                raise
            raise DocumentSourceError("source_unavailable", "Não foi possível extrair a faixa; a versão anterior permanece disponível.") from None

    def read(
        self, source_ref: str, *, workspace_id: str, cursor: str | None = None,
        paginas: list[int] | None = None, busca_literal: str | None = None,
        max_chars: int = MAX_READ_CHARS,
    ) -> dict:
        """Read a bounded selection; a cursor is exclusive with other selectors.

        ``texto`` contains source slices; continuation headers and their refs
        live in ``trechos_selecionados`` and count toward the character budget.
        Extraction/read coverage are separate; a literal search covers only
        processed text. A pending-page read may return a NEW ``source_ref``:
        use it with the returned passages/cursor, retaining older refs unchanged.
        """
        previous_source_ref = source_ref
        payload = self._load(source_ref, workspace_id)
        if type(max_chars) is not int or not 1 <= max_chars <= MAX_READ_CHARS:
            raise DocumentSourceError("invalid_source_ref", "Limite de caracteres deve estar entre 1 e 100000.")
        if cursor is not None and (paginas is not None or busca_literal is not None):
            raise DocumentSourceError("invalid_source_ref", "Páginas, busca literal e cursor são seletores mutuamente exclusivos.")
        selection = self._selection(paginas, busca_literal)
        position, offset = 0, None
        if cursor is not None:
            selection, position, offset = self._decode_cursor(cursor, source_ref)
        units = self._units(payload)
        ranges = self._ranges(units, selection)
        pending = self._pending_pages(payload, units)
        if selection["paginas"] is not None:
            total = payload["extraction"].get("paginas_total")
            if type(total) is int and max(selection["paginas"]) > total:
                raise DocumentSourceError("invalid_source_ref", "Página solicitada fora do documento.")
            missing = sorted(set(selection["paginas"]) - {unit.get("pagina") for unit in units})
            if missing:
                source_ref, payload = self._extend(payload, missing)
                units = self._units(payload)
                ranges = self._ranges(units, selection)
        elif cursor is not None and position == len(ranges) and offset == 0 and pending and (
            selection == {"paginas": None, "busca_literal": None}
        ):
            first, last = pending[0]
            source_ref, payload = self._extend(payload, list(range(first, min(first + 99, last) + 1)))
            units = self._units(payload)
            ranges = self._ranges(units, selection)
            position = next((pos for pos, (index, _, _) in enumerate(ranges) if units[index]["pagina"] >= first), len(ranges))
            offset = None
        if cursor is not None and (
            source_ref == previous_source_ref
            and (position >= len(ranges) or not ranges[position][1] <= offset < ranges[position][2])
        ):
            raise DocumentSourceError("invalid_source_ref", "Posição de cursor inválida para esta seleção.")
        at_start = source_ref == previous_source_ref and position == 0 and (offset is None or offset == ranges[0][1])
        passages = []
        remaining_chars = max_chars
        while position < len(ranges) and remaining_chars > 0:
            index, start, end = ranges[position]
            start = offset if offset is not None else start
            context = self._header(source_ref, units, index, start, remaining_chars)
            cost = len(context["cabecalho"]) + (1 if passages else 0)
            if cost >= remaining_chars:
                break
            stop = min(end, start + remaining_chars - cost)
            if stop < end:
                line_end = units[index]["texto"].rfind("\n", start, stop)
                if line_end >= start:
                    stop = line_end + 1
            passage = self._passage(source_ref, units, index, start, stop)
            passage.update(context)
            passages.append(passage)
            remaining_chars -= cost + stop - start
            if stop == end:
                position, offset = position + 1, None
            else:
                offset = stop
                break
        remaining = position < len(ranges)
        next_cursor = self._cursor(
            source_ref, selection, position, offset if offset is not None else ranges[position][1],
        ) if remaining else None
        if next_cursor is None and selection == {"paginas": None, "busca_literal": None} and self._pending_pages(payload, units):
            next_cursor = self._cursor(source_ref, selection, len(ranges), 0)
        coverage = self._coverage(
            payload, units, selection, ranges, passages, at_start=at_start,
            remaining=remaining, max_chars=max_chars, context_chars=max_chars - remaining_chars,
        )
        return {
            "status": "sucesso", "source_ref": source_ref, **self._metadata(payload),
            **({"previous_source_ref": previous_source_ref} if source_ref != previous_source_ref else {}),
            "texto": "\n".join(part["texto"] for part in passages),
            "trechos_selecionados": passages, "cobertura": coverage, "next_cursor": next_cursor,
        }

    def resolve(self, source_ref: str, *, workspace_id: str, passage_ids: list[str]) -> dict:
        """Materialize flat admission input from stored text, never model quotes.

        Quote joins requested source slices with newlines (duplicates removed).
        A single evidence_page is returned only when all slices share a proven
        physical page. Archive and multi-page quotes retain their detailed map.
        ``pdf_path`` points to the frozen proof, which may be an archive.
        """
        payload = self._load(source_ref, workspace_id)
        units = self._units(payload)
        if not isinstance(passage_ids, list) or not passage_ids or any(
            not isinstance(passage_id, str) for passage_id in passage_ids
        ):
            raise DocumentSourceError("invalid_passage_ref", "Informe referências de trechos desta fonte.")
        passages = []
        for passage_id in dict.fromkeys(passage_ids):
            try:
                record = self._load_passage(passage_id)
                if record["source_ref"] != source_ref:
                    raise ValueError
                index, start, end = record["index"], record["start"], record["end"]
                if not 0 <= index < len(units):
                    raise ValueError
                if not 0 <= start < end <= len(units[index]["texto"]):
                    raise ValueError
                passages.append({
                    "passage_id": passage_id,
                    **self._passage_content(units, index, start, end),
                })
            except (AttributeError, TypeError, ValueError):
                raise DocumentSourceError("invalid_passage_ref", "Trecho inválido ou pertencente a outra fonte/versão.") from None
        pages = {part["pagina"] for part in passages}
        return {
            "source_ref": source_ref, **self._metadata(payload),
            "texto": payload["extraction"]["texto"], "paginas": units,
            "evidence_quote": "\n".join(part["texto"] for part in passages),
            "evidence_page": next(iter(pages)) if len(pages) == 1 else None,
            "pdf_path": str(self._proof_path(payload)),
            "evidence_pdf_path": str(self._proof_path(payload)),
            "trechos_selecionados": passages,
        }
