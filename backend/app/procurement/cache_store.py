from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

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
                )
            elif effective and effective.data is not None:
                record = CacheRecord(
                    state=CacheState.STALE,
                    data=effective.data,
                    fetched_at=effective.fetched_at,
                    attempted_at=attempted_at,
                    error=error,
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
                    updated_at=record.attempted_at or record.fetched_at,
                )
            )
        else:
            entry.dados_json = encoded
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
        return CacheRecord(
            state=state,
            data=payload.get("data"),
            fetched_at=SQLAlchemyProcurementCacheStore._parse_dt(payload.get("fetched_at")),
            attempted_at=SQLAlchemyProcurementCacheStore._parse_dt(payload.get("attempted_at")),
            error=payload.get("error"),
        )

    def _read_legacy(self, db: Session, numero_controle_pncp: str, ref) -> Optional[CacheRecord]:
        legacy_type = {
            "metadata": "metadata",
            "items": "metadata",
            "contratacao_files": "arquivos",
            "ata_entities": "atas",
            "contrato_entities": "contratos",
        }.get(ref.kind.value)
        if legacy_type is None or ref.entity_id:
            return None
        entry = self._find(db, numero_controle_pncp, legacy_type)
        if entry is None:
            return None
        try:
            payload = json.loads(entry.dados_json)
        except (TypeError, ValueError):
            return None

        data = self._project_legacy(ref.kind.value, payload)
        if data is None:
            return None
        return CacheRecord(
            state=CacheState.SUCCESS,
            data=data,
            fetched_at=as_utc(entry.updated_at) if entry.updated_at else None,
            attempted_at=as_utc(entry.updated_at) if entry.updated_at else None,
            legacy_projection=True,
        )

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
