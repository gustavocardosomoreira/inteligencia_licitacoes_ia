from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable, Mapping, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import as_utc
from app.db.models import CacheContratacao


CACHE_VERSION = 1
CACHE_MARKER = "_procurement_cache_version"


class CacheState(str, Enum):
    SUCCESS = "success"
    STALE = "stale"
    FAILED = "failed"


@dataclass(frozen=True)
class CacheRecord:
    state: CacheState
    data: Any
    fetched_at: Optional[datetime]
    attempted_at: Optional[datetime]
    error: Optional[str] = None
    legacy_projection: bool = False
    is_empty: Optional[bool] = None


class SQLAlchemyProcurementCacheStore:
    """Local-only adapter for Procurement cache records."""

    def __init__(self, session_factory):
        self._session_factory = session_factory

    @classmethod
    def from_session(cls, db: Session) -> "SQLAlchemyProcurementCacheStore":
        factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
        return cls(factory)

    @staticmethod
    def _source_type(ref) -> str:
        base = f"procurement:v{CACHE_VERSION}:{ref.kind.value}"
        return f"{base}:{ref.entity_id}" if ref.entity_id else base

    def read(self, numero_controle_pncp: str, ref) -> Optional[CacheRecord]:
        with self._session_factory() as db:
            entry = self._find(db, numero_controle_pncp, self._source_type(ref))
            if entry is not None:
                record = self._decode_versioned(entry)
                if record is not None:
                    return record
            return self._read_legacy(db, numero_controle_pncp, ref)

    def read_many(
        self,
        numeros_controle_pncp: Iterable[str],
        refs: Iterable[Any],
    ) -> Mapping[tuple[str, str], Optional[CacheRecord]]:
        """Read a bounded cache matrix with one grouped SQL query.

        The result uses (numero_controle_pncp, ref.key) keys and preserves the
        same versioned-first, legacy-fallback semantics as read().
        """
        ncps = list(dict.fromkeys(numeros_controle_pncp))
        refs = list(refs)
        if not ncps or not refs:
            return {}

        source_types = {self._source_type(ref) for ref in refs}
        source_types.update(
            legacy
            for ref in refs
            if (legacy := self._legacy_source_type(ref)) is not None
        )

        result: dict[tuple[str, str], Optional[CacheRecord]] = {}
        # Keep query parameter counts and ORM materialization bounded for large
        # global drains. Decode each chunk before releasing its ORM rows.
        for offset in range(0, len(ncps), 256):
            chunk = ncps[offset : offset + 256]
            with self._session_factory() as db:
                entries = (
                    db.query(CacheContratacao)
                    .filter(
                        CacheContratacao.numero_controle_pncp.in_(chunk),
                        CacheContratacao.source_type.in_(source_types),
                    )
                    .all()
                )
                by_key = {
                    (entry.numero_controle_pncp, entry.source_type): entry
                    for entry in entries
                }
                for ncp in chunk:
                    for ref in refs:
                        record = None
                        current = by_key.get((ncp, self._source_type(ref)))
                        if current is not None:
                            record = self._decode_versioned(current)
                        if record is None:
                            legacy_type = self._legacy_source_type(ref)
                            legacy = by_key.get((ncp, legacy_type)) if legacy_type else None
                            if legacy is not None:
                                record = self._decode_legacy_entry(ref, legacy)
                        result[(ncp, ref.key)] = record
        return result

    def read_state_many(
        self,
        numeros_controle_pncp: Iterable[str],
        refs: Iterable[Any],
    ) -> Mapping[tuple[str, str], Optional[CacheRecord]]:
        """Read lightweight derived state, using the canonical codec as fallback."""
        ncps = list(dict.fromkeys(numeros_controle_pncp))
        refs = list(refs)
        if not ncps or not refs:
            return {}

        refs_by_source = {self._source_type(ref): ref for ref in refs}
        projected: dict[tuple[str, str], Optional[CacheRecord]] = {}
        missing_by_ref: dict[str, set[str]] = {ref.key: set() for ref in refs}
        for offset in range(0, len(ncps), 256):
            chunk = ncps[offset : offset + 256]
            with self._session_factory() as db:
                rows = (
                    db.query(
                        CacheContratacao.numero_controle_pncp,
                        CacheContratacao.source_type,
                        CacheContratacao.cache_version,
                        CacheContratacao.cache_state,
                        CacheContratacao.cache_fetched_at,
                        CacheContratacao.cache_attempted_at,
                        CacheContratacao.cache_is_empty,
                    )
                    .filter(
                        CacheContratacao.numero_controle_pncp.in_(chunk),
                        CacheContratacao.source_type.in_(refs_by_source),
                    )
                    .all()
                )
            seen = {ncp: set() for ncp in chunk}
            for ncp, source_type, version, state_value, fetched_at, attempted_at, is_empty in rows:
                ref = refs_by_source[source_type]
                seen[ncp].add(source_type)
                try:
                    state = CacheState(state_value)
                except (TypeError, ValueError):
                    missing_by_ref[ref.key].add(ncp)
                    continue
                if version != CACHE_VERSION or is_empty is None:
                    missing_by_ref[ref.key].add(ncp)
                    continue
                projected[(ncp, ref.key)] = CacheRecord(
                    state=state,
                    data=None,
                    fetched_at=as_utc(fetched_at) if fetched_at else None,
                    attempted_at=as_utc(attempted_at) if attempted_at else None,
                    is_empty=bool(is_empty),
                )
            for ncp in chunk:
                for source_type, ref in refs_by_source.items():
                    if source_type not in seen[ncp]:
                        missing_by_ref[ref.key].add(ncp)

        # Fall back only for the exact missing/legacy pairs. A candidate commonly
        # has some resources absent, and falling back by whole candidate would
        # decode the large JSON payloads of otherwise projected cache rows.
        for ref in refs:
            missing_ncps = missing_by_ref[ref.key]
            if not missing_ncps:
                continue
            fallback = self.read_many(
                (ncp for ncp in ncps if ncp in missing_ncps),
                [ref],
            )
            projected.update(fallback)
        return {
            (ncp, ref.key): projected.get((ncp, ref.key))
            for ncp in ncps
            for ref in refs
        }

    def write_success(
        self,
        numero_controle_pncp: str,
        ref,
        data: Any,
        *,
        attempted_at: datetime,
        fetched_at: datetime,
    ) -> CacheRecord:
        record = CacheRecord(
            state=CacheState.SUCCESS,
            data=data,
            fetched_at=fetched_at,
            attempted_at=attempted_at,
            is_empty=self._is_empty(data),
        )
        return self._upsert(numero_controle_pncp, ref, record, prefer_existing_newer_success=True)

    def write_failure(
        self,
        numero_controle_pncp: str,
        ref,
        *,
        attempted_at: datetime,
        error: str,
        prior: Optional[CacheRecord] = None,
    ) -> CacheRecord:
        with self._session_factory() as db:
            source_type = self._source_type(ref)
            entry = self._find(db, numero_controle_pncp, source_type)
            current = self._decode_versioned(entry) if entry is not None else None

            effective = current or prior
            if effective and effective.state == CacheState.SUCCESS and effective.fetched_at:
                if current and as_utc(effective.fetched_at) >= as_utc(attempted_at):
                    return effective
                record = CacheRecord(
                    state=CacheState.STALE,
                    data=effective.data,
                    fetched_at=effective.fetched_at,
                    attempted_at=attempted_at,
                    error=error,
                    is_empty=effective.is_empty,
                )
            elif effective and effective.data is not None:
                record = CacheRecord(
                    state=CacheState.STALE,
                    data=effective.data,
                    fetched_at=effective.fetched_at,
                    attempted_at=attempted_at,
                    error=error,
                    is_empty=effective.is_empty,
                )
            else:
                record = CacheRecord(
                    state=CacheState.FAILED,
                    data=None,
                    fetched_at=None,
                    attempted_at=attempted_at,
                    error=error,
                )

            try:
                self._write_entry(db, numero_controle_pncp, source_type, entry, record)
                db.commit()
                return record
            except IntegrityError:
                db.rollback()

        # A concurrent writer won the insert. Re-evaluate so failure can never
        # replace a success committed by another caller.
        with self._session_factory() as db:
            entry = self._find(db, numero_controle_pncp, self._source_type(ref))
            current = self._decode_versioned(entry) if entry is not None else None
            if current and current.state == CacheState.SUCCESS and current.fetched_at and as_utc(current.fetched_at) >= as_utc(attempted_at):
                return current
        return self.write_failure(
            numero_controle_pncp,
            ref,
            attempted_at=attempted_at,
            error=error,
            prior=prior,
        )

    def _upsert(
        self,
        numero_controle_pncp: str,
        ref,
        record: CacheRecord,
        *,
        prefer_existing_newer_success: bool,
    ) -> CacheRecord:
        source_type = self._source_type(ref)
        for _ in range(2):
            with self._session_factory() as db:
                entry = self._find(db, numero_controle_pncp, source_type)
                current = self._decode_versioned(entry) if entry is not None else None
                if (
                    prefer_existing_newer_success
                    and current
                    and current.state == CacheState.SUCCESS
                    and current.fetched_at
                    and record.fetched_at
                    and as_utc(current.fetched_at) > as_utc(record.fetched_at)
                ):
                    return current
                try:
                    self._write_entry(db, numero_controle_pncp, source_type, entry, record)
                    db.commit()
                    return record
                except IntegrityError:
                    db.rollback()
                    continue
        latest = self.read(numero_controle_pncp, ref)
        return latest or record

    @staticmethod
    def _find(db: Session, numero_controle_pncp: str, source_type: str):
        return db.query(CacheContratacao).filter(
            CacheContratacao.numero_controle_pncp == numero_controle_pncp,
            CacheContratacao.source_type == source_type,
        ).first()

    def _write_entry(self, db, numero_controle_pncp, source_type, entry, record: CacheRecord) -> None:
        payload = {
            CACHE_MARKER: CACHE_VERSION,
            "state": record.state.value,
            "data": record.data,
            "fetched_at": self._iso(record.fetched_at),
            "attempted_at": self._iso(record.attempted_at),
            "error": record.error,
        }
        encoded = json.dumps(payload, ensure_ascii=False)
        if entry is None:
            db.add(
                CacheContratacao(
                    numero_controle_pncp=numero_controle_pncp,
                    source_type=source_type,
                    dados_json=encoded,
                    cache_version=CACHE_VERSION,
                    cache_state=record.state.value,
                    cache_fetched_at=record.fetched_at,
                    cache_attempted_at=record.attempted_at,
                    cache_is_empty=(
                        record.is_empty
                        if record.is_empty is not None
                        else self._is_empty(record.data)
                    ),
                    updated_at=record.attempted_at or record.fetched_at,
                )
            )
        else:
            entry.dados_json = encoded
            entry.cache_version = CACHE_VERSION
            entry.cache_state = record.state.value
            entry.cache_fetched_at = record.fetched_at
            entry.cache_attempted_at = record.attempted_at
            entry.cache_is_empty = (
                record.is_empty
                if record.is_empty is not None
                else self._is_empty(record.data)
            )
            entry.updated_at = record.attempted_at or record.fetched_at

    @staticmethod
    def _decode_versioned(entry) -> Optional[CacheRecord]:
        try:
            payload = json.loads(entry.dados_json)
        except (TypeError, ValueError):
            return None
        if not isinstance(payload, dict) or payload.get(CACHE_MARKER) != CACHE_VERSION:
            return None
        try:
            state = CacheState(payload.get("state") or CacheState.FAILED.value)
        except ValueError:
            return None
        data = payload.get("data")
        return CacheRecord(
            state=state,
            data=data,
            fetched_at=SQLAlchemyProcurementCacheStore._parse_dt(payload.get("fetched_at")),
            attempted_at=SQLAlchemyProcurementCacheStore._parse_dt(payload.get("attempted_at")),
            error=payload.get("error"),
            is_empty=SQLAlchemyProcurementCacheStore._is_empty(data),
        )

    def _read_legacy(self, db: Session, numero_controle_pncp: str, ref) -> Optional[CacheRecord]:
        legacy_type = self._legacy_source_type(ref)
        if legacy_type is None:
            return None
        entry = self._find(db, numero_controle_pncp, legacy_type)
        if entry is None:
            return None
        return self._decode_legacy_entry(ref, entry)

    @staticmethod
    def _legacy_source_type(ref) -> Optional[str]:
        if ref.entity_id:
            return None
        return {
            "metadata": "metadata",
            "items": "metadata",
            "contratacao_files": "arquivos",
            "ata_entities": "atas",
            "contrato_entities": "contratos",
        }.get(ref.kind.value)

    @staticmethod
    def _decode_legacy_entry(ref, entry) -> Optional[CacheRecord]:
        try:
            payload = json.loads(entry.dados_json)
        except (TypeError, ValueError):
            return None

        data = SQLAlchemyProcurementCacheStore._project_legacy(ref.kind.value, payload)
        if data is None:
            return None
        return CacheRecord(
            state=CacheState.SUCCESS,
            data=data,
            fetched_at=as_utc(entry.updated_at) if entry.updated_at else None,
            attempted_at=as_utc(entry.updated_at) if entry.updated_at else None,
            legacy_projection=True,
            is_empty=SQLAlchemyProcurementCacheStore._is_empty(data),
        )

    @staticmethod
    def _is_empty(data: Any) -> bool:
        return data is None or data == [] or data == {}

    @staticmethod
    def _project_legacy(kind: str, payload: Any) -> Any:
        if kind == "metadata":
            if not isinstance(payload, dict):
                return None
            projected = {k: v for k, v in payload.items() if k not in {"itens", "items"}}
            return projected or None
        if kind == "items":
            if not isinstance(payload, dict):
                return None
            value = payload.get("itens", payload.get("items"))
            return value if isinstance(value, list) and len(value) > 0 else None
        if not isinstance(payload, list) or not payload:
            return None
        if kind == "contratacao_files":
            return payload if SQLAlchemyProcurementCacheStore._looks_like_files(payload) else None
        if kind == "ata_entities":
            return payload if SQLAlchemyProcurementCacheStore._looks_like_entities(payload, "ata") else None
        if kind == "contrato_entities":
            return payload if SQLAlchemyProcurementCacheStore._looks_like_entities(payload, "contrato") else None
        return None

    @staticmethod
    def _looks_like_files(payload: list[Any]) -> bool:
        keys = {"sequencialDocumento", "id_documento", "id", "titulo", "url", "uri", "nomeArquivo"}
        return all(isinstance(item, dict) for item in payload) and any(keys.intersection(item) for item in payload)

    @staticmethod
    def _looks_like_entities(payload: list[Any], entity: str) -> bool:
        if not all(isinstance(item, dict) for item in payload):
            return False
        if SQLAlchemyProcurementCacheStore._looks_like_files(payload):
            file_only_keys = {"sequencialDocumento", "id_documento", "nomeArquivo"}
            if any(file_only_keys.intersection(item) for item in payload):
                return False
        keys = (
            {"numeroAtaRegistroPreco", "numeroControlePNCPAta", "sequencialAta", "objeto"}
            if entity == "ata"
            else {"numeroContrato", "numeroControlePNCP", "sequencialContrato", "objeto"}
        )
        return any(keys.intersection(item) for item in payload)

    @staticmethod
    def _iso(value: Optional[datetime]) -> Optional[str]:
        if value is None:
            return None
        return as_utc(value).isoformat()

    @staticmethod
    def _parse_dt(value: Any) -> Optional[datetime]:
        if not value or not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
