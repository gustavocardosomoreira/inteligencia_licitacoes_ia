import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.workspace_models import (
    EntryConfirmationReceipt,
    ResearchReferentialRevision,
    WorkspaceCandidate,
)
from app.entry_preparation.initial_discovery import (
    InitialDiscoveryService,
    ProcurementInitialDiscoveryGateway,
)
from app.procurement.discovery import ProcurementDiscovery
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.workspace_core.service import WorkspaceCoreService


def _candidate(identity: str, *, kind: str) -> dict:
    return {
        "numero_controle_pncp": identity,
        "title": f"{kind} {identity}",
        "description": "Objeto compatível",
        "valor_estimado": None,
        "valor_homologado": None,
        "sigiloso": False,
        "orgao_nome": "Órgão",
        "uf": "RJ",
        "data_publicacao": "2026-10-01",
        "tipo_documento": kind,
        "permite_adesao": None,
        "data_encerramento_proposta": None,
        "tem_resultado": kind == "ata",
        "situacao": "ATIVA",
    }


class _PagedGateway:
    def __init__(self):
        self.calls = []

    def fetch_page(self, *, source, term, page, page_size, only_current):
        self.calls.append((source, term, page, page_size, only_current))
        if source == "editais" and page == 1:
            records = [
                _candidate("pncp-a", kind="edital"),
                _candidate("pncp-b", kind="edital"),
            ]
            return SimpleNamespace(records=records, raw_count=len(records))
        if source == "atas" and page == 1:
            records = [
                _candidate("pncp-b", kind="ata"),
                _candidate("pncp-c", kind="ata"),
            ]
            return SimpleNamespace(records=records, raw_count=len(records))
        return SimpleNamespace(records=[], raw_count=0)


class _FailingAtaGateway(_PagedGateway):
    def __init__(self):
        super().__init__()
        self.fail_atas = True

    def fetch_page(self, *, source, term, page, page_size, only_current):
        if source == "atas" and self.fail_atas:
            self.calls.append((source, term, page, page_size, only_current))
            raise RuntimeError("provider details must not leak")
        return super().fetch_page(
            source=source,
            term=term,
            page=page,
            page_size=page_size,
            only_current=only_current,
        )


def test_initial_discovery_drains_editais_before_atas_and_deduplicates_candidates():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="ambos",
            commit=False,
        )
        receipt = EntryConfirmationReceipt(
            preparation_id="p" * 32,
            idempotency_key_hash="a" * 64,
            token_hash="b" * 64,
            command_hash="c" * 64,
            snapshot_hash="d" * 64,
            workspace_id=workspace.id,
            referential_revision="rev-1",
            source_manifest_json="[]",
            discovery_plan_json=json.dumps(
                {
                    "schema_version": 1,
                    "termos_busca": ["água mineral"],
                    "tipo_busca": "ambos",
                    "somente_vigentes": False,
                    "max_hits_por_fonte": 200,
                }
            ),
            discovery_status="pending",
        )
        db.add(receipt)
        db.commit()
        workspace_id = workspace.id

    gateway = _PagedGateway()
    hydrated = []
    service = InitialDiscoveryService(
        core,
        gateway,
        hydration_notifier=hydrated.append,
    )
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id)
            .order_by(WorkspaceCandidate.es_rank.asc())
            .all()
        )
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 2
        assert receipt.discovery_consumed_atas == 2
        assert receipt.workspace.status == "ready"
        assert [candidate.numero_controle_pncp for candidate in candidates] == [
            "pncp-a",
            "pncp-b",
            "pncp-c",
        ]
        assert [candidate.es_rank for candidate in candidates] == [1, 2, 3]

    assert [call[0] for call in gateway.calls] == [
        "editais",
        "editais",
        "atas",
        "atas",
    ]
    assert hydrated == [workspace_id, workspace_id]
    engine.dispose()


def test_initial_discovery_failure_preserves_partial_and_retries_same_workspace():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="ambos",
            commit=False,
        )
        revision = ResearchReferentialRevision(
            workspace_id=workspace.id,
            revision_id="rev-1",
            sequence=1,
            descricao_necessidade="Água mineral",
            criterios_json=workspace.criterios_json,
            confirmed_by="test",
        )
        workspace.active_referential_revision = "rev-1"
        db.add(revision)
        db.add(
            EntryConfirmationReceipt(
                preparation_id="q" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "ambos",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    gateway = _FailingAtaGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "failed"
        assert receipt.discovery_error == "Não foi possível concluir a descoberta inicial no PNCP."
        assert "provider details" not in receipt.discovery_error
        assert receipt.workspace.status == "fetching"
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 2
        assert (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .count()
            == 1
        )

        service.retry(db, workspace_id)
        assert receipt.discovery_status == "pending"

    gateway.fail_atas = False
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.workspace.status == "ready"
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 3
        assert (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace_id)
            .count()
            == 1
        )
    engine.dispose()


def test_initial_discovery_economicidade_uses_only_current_atas_without_editais():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="atas",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="e" * 32,
                idempotency_key_hash="9" * 64,
                token_hash="8" * 64,
                command_hash="7" * 64,
                snapshot_hash="6" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "atas",
                        "somente_vigentes": True,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    gateway = _PagedGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert gateway.calls == [
        ("atas", "água mineral", 1, 50, True),
        ("atas", "água mineral", 2, 50, True),
    ]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 0
        assert receipt.discovery_consumed_atas == 2
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 2
    engine.dispose()


def test_initial_discovery_counts_raw_hits_before_parse_and_stops_at_budget():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="b" * 32,
                idempotency_key_hash="0" * 64,
                token_hash="1" * 64,
                command_hash="2" * 64,
                snapshot_hash="3" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _RawBudgetGateway:
        def __init__(self):
            self.calls = []

        def fetch_page(self, *, source, term, page, page_size, only_current):
            self.calls.append((source, term, page, page_size, only_current))
            records = [_candidate(f"raw-{page}", kind="edital")]
            return SimpleNamespace(records=records, raw_count=50)

    gateway = _RawBudgetGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert [call[2] for call in gateway.calls] == [1, 2, 3, 4]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 200
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 4
    engine.dispose()


def test_initial_discovery_keeps_page_size_stable_when_remaining_budget_shrinks():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="s" * 32,
                idempotency_key_hash="5" * 64,
                token_hash="6" * 64,
                command_hash="7" * 64,
                snapshot_hash="8" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 75,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _StableOffsetGateway:
        def __init__(self):
            self.calls = []

        def fetch_page(self, *, source, term, page, page_size, only_current):
            self.calls.append((page, page_size))
            start = (page - 1) * page_size
            records = [
                _candidate(f"stable-{start + index}", kind="edital")
                for index in range(page_size)
            ]
            return SimpleNamespace(
                records=records,
                raw_count=page_size,
                filtered_count=page_size,
            )

    gateway = _StableOffsetGateway()
    service = InitialDiscoveryService(core, gateway)
    with sessions() as db:
        service.drain_workspace(db, workspace_id)

    assert gateway.calls == [(1, 50), (2, 50)]
    with sessions() as db:
        receipt = db.query(EntryConfirmationReceipt).filter_by(
            workspace_id=workspace_id
        ).one()
        candidates = db.query(WorkspaceCandidate).filter_by(
            workspace_id=workspace_id
        ).all()
        assert receipt.discovery_status == "complete"
        assert receipt.discovery_consumed_editais == 75
        assert len(candidates) == 75
    engine.dispose()


def test_procurement_initial_discovery_fetches_one_raw_page_and_preserves_raw_count():
    class _FakePncpClient:
        def __init__(self):
            self.calls = []

        def buscar_contratacoes_por_texto(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "items": [
                    {
                        "numero_controle_pncp": "valid-1",
                        "title": "Água mineral",
                        "description": "Galão 20 litros",
                        "modalidade_id": 1,
                    },
                    {
                        "numero_controle_pncp": "invalid-2",
                        "title": "Registro inválido",
                        "modalidade_id": "não-numérico",
                    },
                ]
            }

    client = _FakePncpClient()
    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=client))
    )

    result = gateway.fetch_page(
        source="editais",
        term="água mineral",
        page=3,
        page_size=50,
        only_current=False,
    )

    assert result.raw_count == 2
    assert [record["numero_controle_pncp"] for record in result.records] == ["valid-1"]
    assert len(client.calls) == 1
    assert client.calls[0]["pagina"] == 3
    assert client.calls[0]["tamanho_pagina"] == 50


def test_procurement_initial_discovery_propagates_pncp_transport_error_envelope():
    class _FailingPncpClient:
        def buscar_contratacoes_por_texto(self, **kwargs):
            return {"items": [], "total": 0, "error": "pncp_request_failed"}

        def search_atas_rp(self, **kwargs):
            return {"items": [], "total": 0, "error": "pncp_request_failed"}

    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=_FailingPncpClient()))
    )

    for source in ("editais", "atas"):
        with pytest.raises(RuntimeError, match="PNCP"):
            gateway.fetch_page(
                source=source,
                term="água mineral",
                page=1,
                page_size=50,
                only_current=True,
            )


def test_initial_discovery_ata_filtered_page_is_not_exhaustion_or_parse_failure():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="atas",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="f" * 32,
                idempotency_key_hash="1" * 64,
                token_hash="2" * 64,
                command_hash="3" * 64,
                snapshot_hash="4" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "atas",
                        "somente_vigentes": True,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _FilteredThenValidPncpClient:
        def __init__(self):
            self.pages = []

        def search_atas_rp(self, **kwargs):
            page = kwargs["pagina"]
            self.pages.append(page)
            if page == 1:
                return {"items": [], "raw_count": 50, "total": 51}
            if page == 2:
                return {
                    "items": [
                        {
                                "numero_controle_pncp": "12345678000199-1-000112/2026-000001",
                            "title": "Ata 2",
                            "description": "Água mineral 20 litros",
                            "orgao_nome": "Órgão",
                            "uf": "RJ",
                            "cancelado": False,
                            "data_fim_vigencia": "2099-12-31",
                        }
                    ],
                    "raw_count": 1,
                    "total": 51,
                }
            return {"items": [], "raw_count": 0, "total": 51}

    pncp = _FilteredThenValidPncpClient()
    gateway = ProcurementInitialDiscoveryGateway(
        ProcurementDiscovery(IngestionService(pncp_client=pncp))
    )
    service = InitialDiscoveryService(core, gateway)

    with sessions() as db:
        service.drain_workspace(db, workspace_id)
        snapshot = service.snapshot(db, workspace_id)

    assert pncp.pages == [1, 2, 3]
    assert snapshot["status"] == "complete"
    assert snapshot["consumed"]["atas"] == 51
    with sessions() as db:
        candidates = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).all()
        assert [candidate.numero_controle_pncp for candidate in candidates] == [
            "12345678000199-1-000112/2026"
        ]
    engine.dispose()


def test_initial_discovery_raw_parse_failure_is_failed_not_complete_empty():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)

    with sessions() as db:
        workspace = core.create_workspace(
            db,
            descricao_necessidade="Água mineral",
            criterios={"objeto": "Água mineral"},
            tipo_busca="editais",
            commit=False,
        )
        db.add(
            EntryConfirmationReceipt(
                preparation_id="x" * 32,
                idempotency_key_hash="a" * 64,
                token_hash="b" * 64,
                command_hash="c" * 64,
                snapshot_hash="d" * 64,
                workspace_id=workspace.id,
                referential_revision="rev-1",
                source_manifest_json="[]",
                discovery_plan_json=json.dumps(
                    {
                        "schema_version": 1,
                        "termos_busca": ["água mineral"],
                        "tipo_busca": "editais",
                        "somente_vigentes": False,
                        "max_hits_por_fonte": 200,
                    }
                ),
                discovery_status="pending",
            )
        )
        db.commit()
        workspace_id = workspace.id

    class _ParseFailureGateway:
        def fetch_page(self, *, source, term, page, page_size, only_current):
            return SimpleNamespace(records=[], raw_count=2)

    service = InitialDiscoveryService(core, _ParseFailureGateway())
    with sessions() as db:
        service.drain_workspace(db, workspace_id)
        snapshot = service.snapshot(db, workspace_id)

    assert snapshot["status"] == "failed"
    assert snapshot["error"] == "Não foi possível concluir a descoberta inicial no PNCP."
    assert snapshot["consumed"]["editais"] == 0
    with sessions() as db:
        assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 0
    engine.dispose()
