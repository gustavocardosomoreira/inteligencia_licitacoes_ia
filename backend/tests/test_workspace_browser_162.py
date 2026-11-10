import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.db.session import Base
from app.db.session import get_db
from app.db.workspace_models import CandidateDiscoveryOccurrence, Workspace, WorkspaceCandidate
from app.api.workspace_endpoints import get_workspace_browser_cases
from app.procurement import ProcurementAcquisition, ResourceKind, ResourceRef
from app.procurement.cache_store import SQLAlchemyProcurementCacheStore
from app.procurement.discovery import ProcurementDiscovery
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import (
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceBrowserCases,
    WorkspaceCoreService,
    WorkspaceLifecycleCases,
)


def _session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _lifecycle_cases():
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)
    return WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
    )


class _NoNetworkTransport:
    def __init__(self):
        self.calls = []

    def fetch(self, numero_controle_pncp, ref):
        self.calls.append((numero_controle_pncp, ref.key))
        raise AssertionError("browser local não pode chamar o transporte PNCP")


class _AtaOnlyIngestion:
    parent = "00394411000109-1-000041/2026"
    ata_id = f"{parent}-000001"

    def buscar_atas_rp(self, **_kwargs):
        return [
            SimpleNamespace(
                numero_controle_pncp_ata=self.ata_id,
                numero_controle_pncp_compra=self.parent,
                numero_ata="ARP 41/2026",
                objeto="Registro de preços de equipamentos",
                valor_estimado=999999.0,
                valor_homologado=888888.0,
                orgao_nome="Órgão da Ata",
                modalidade_nome="Pregão - Eletrônico",
                uf="RJ",
                municipio="Maricá",
                permite_adesao=True,
                situacao="vigente",
                data_atualizacao="2026-10-01T12:00:00Z",
            )
        ]


def _occurrence(workspace_id, candidate_id, ata_id, payload, *, source_rank=1):
    return CandidateDiscoveryOccurrence(
        workspace_id=workspace_id,
        candidate_id=candidate_id,
        source_type="ata",
        source_entity_id=ata_id,
        query_text="equipamentos",
        source_rank=source_rank,
        criteria_json='{"document_type":"ata"}',
        payload_json=json.dumps(payload, ensure_ascii=False),
    )


def test_candidate_discovery_appends_after_highest_rank_and_rediscovery_keeps_position():
    factory = _session_factory()
    with factory() as db:
        workspace = Workspace(
            id="ws-rank",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        db.add(workspace)
        db.add_all(
            [
                WorkspaceCandidate(
                    workspace_id=workspace.id,
                    numero_controle_pncp="00394411000109-1-000001/2026",
                    title="Primeiro",
                    es_rank=1,
                ),
                WorkspaceCandidate(
                    workspace_id=workspace.id,
                    numero_controle_pncp="00394411000109-1-000004/2026",
                    title="Quarto",
                    es_rank=4,
                ),
            ]
        )
        db.commit()

        cases = _lifecycle_cases()
        context = ExecutionContext.http(workspace_id=workspace.id)
        result = cases.upsert_candidate_discoveries(
            db,
            context,
            workspace.id,
            [
                {
                    "numero_controle_pncp": "00394411000109-1-000005/2026",
                    "title": "Quinto",
                    "description": "Objeto inicial",
                }
            ],
        )
        new_candidate_id = result[0]["candidate_id"]
        assert db.get(WorkspaceCandidate, new_candidate_id).es_rank == 5

        cases.upsert_candidate_discoveries(
            db,
            context,
            workspace.id,
            [
                {
                    "numero_controle_pncp": "00394411000109-1-000005/2026",
                    "title": "Quinto atualizado",
                    "description": "Objeto atualizado",
                }
            ],
        )
        rediscovered = db.get(WorkspaceCandidate, new_candidate_id)
        assert rediscovered.es_rank == 5
        assert rediscovered.title == "Quinto atualizado"
        assert rediscovered.description == "Objeto atualizado"


def test_ata_rediscovery_does_not_replace_authoritative_edital_candidate_facts():
    factory = _session_factory()
    identity = "00394411000109-1-000015/2026"
    with factory() as db:
        workspace = Workspace(
            id="ws-authoritative-edital",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=identity,
            title="Pregão Eletrônico 15/2026",
            description="Aquisição de notebooks",
            valor_estimado=250000.0,
            valor_homologado=240000.0,
            sigiloso=True,
            orgao_nome="Órgão da contratação",
            uf="RJ",
            data_publicacao="2026-09-01",
            tipo_documento="edital",
            tem_resultado=True,
            situacao="divulgada",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="edital",
                source_entity_id=identity,
                query_text="equipamentos",
                source_rank=1,
                criteria_json='{"document_type":"edital"}',
                payload_json="{}",
            )
        )
        db.commit()

        cases = _lifecycle_cases()
        cases.upsert_candidate_discoveries(
            db,
            ExecutionContext.http(workspace_id=workspace.id),
            workspace.id,
            [
                {
                    "numero_controle_pncp": identity,
                    "source_type": "ata",
                    "source_entity_id": f"{identity}-000001",
                    "title": f"Contratação {identity}",
                    "description": None,
                    "valor_estimado": None,
                    "valor_homologado": None,
                    "sigiloso": False,
                    "orgao_nome": None,
                    "uf": None,
                    "data_publicacao": None,
                    "tipo_documento": "edital",
                    "permite_adesao": None,
                    "data_encerramento_proposta": None,
                    "tem_resultado": False,
                    "situacao": None,
                }
            ],
        )

        rediscovered = db.get(WorkspaceCandidate, candidate.id)
        assert rediscovered.title == "Pregão Eletrônico 15/2026"
        assert rediscovered.description == "Aquisição de notebooks"
        assert rediscovered.valor_estimado == 250000.0
        assert rediscovered.valor_homologado == 240000.0
        assert rediscovered.sigiloso is True
        assert rediscovered.orgao_nome == "Órgão da contratação"
        assert rediscovered.uf == "RJ"
        assert rediscovered.data_publicacao == "2026-09-01"
        assert rediscovered.tem_resultado is True
        assert rediscovered.situacao == "divulgada"


def test_new_ata_only_candidate_wakes_hydration_even_without_result_flag():
    factory = _session_factory()
    wakes = []
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(
        decision_service=decisions,
        candidate_commit_notifier=wakes.append,
    )
    cases = WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
    )
    identity = "00394411000109-1-000016/2026"

    with factory() as db:
        db.add(
            Workspace(
                id="ws-ata-wake",
                descricao_necessidade="equipamentos",
                criterios_json="{}",
            )
        )
        db.commit()

        result = cases.upsert_candidate_discoveries(
            db,
            ExecutionContext.http(workspace_id="ws-ata-wake"),
            "ws-ata-wake",
            [
                {
                    "numero_controle_pncp": identity,
                    "source_type": "ata",
                    "source_entity_id": f"{identity}-000001",
                    "title": f"Contratação {identity}",
                    "tem_resultado": False,
                }
            ],
        )

    assert result[0]["new_candidate"] is True
    assert wakes == ["ws-ata-wake"]


def test_ata_only_workspace_creation_exposes_parent_and_ata_before_any_hydration():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    ingestion = _AtaOnlyIngestion()
    decisions = CandidateDecisionService()
    core = WorkspaceCoreService(decision_service=decisions)
    lifecycle = WorkspaceLifecycleCases(
        core,
        PermitAllAuthorizationPolicy(),
        ReferentialRevisionService(decisions),
        discovery=ProcurementDiscovery(ingestion),
    )

    with factory() as db:
        workspace = lifecycle.create(
            db,
            ExecutionContext.http(),
            descricao_necessidade="equipamentos",
            criterios={"objeto": "equipamentos"},
            tipo_busca="atas",
            max_pncp_results=10,
        )
        browser = WorkspaceBrowserCases(
            core,
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        context = ExecutionContext.http(workspace_id=workspace.id)

        editais = browser.page(db, context, workspace.id, view="editais")
        atas = browser.page(db, context, workspace.id, view="atas")

        assert editais["total_candidates"] == 1
        assert editais["rows"][0]["numero_controle_pncp"] == ingestion.parent
        assert editais["rows"][0]["title"] == f"Contratação {ingestion.parent}"
        assert editais["rows"][0]["valor_estimado"] is None
        assert editais["rows"][0]["valor_homologado"] is None
        assert atas["total_atas"] == 1
        assert atas["rows"][0]["ata_pncp_id"] == ingestion.ata_id
        assert atas["rows"][0]["numero_ata"] == "ARP 41/2026"
        assert atas["rows"][0]["objeto"] == "Registro de preços de equipamentos"
        assert atas["rows"][0]["modalidade"] == "Pregão - Eletrônico"
        assert atas["rows"][0]["local"] == "Maricá/RJ"
        assert atas["rows"][0]["permite_adesao"] is True
        assert transport.calls == []


def test_canonical_candidate_identity_is_unique_while_merged_alias_is_preserved():
    factory = _session_factory()
    identity = "00394411000109-1-000021/2026"
    with factory() as db:
        workspace = Workspace(
            id="ws-canonical-identity",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        canonical = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp=identity,
            title="Canônico",
            es_rank=1,
        )
        db.add_all([workspace, canonical])
        db.commit()

        db.add(
            WorkspaceCandidate(
                workspace_id=workspace.id,
                numero_controle_pncp=identity,
                title="Duplicado canônico",
                es_rank=2,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            WorkspaceCandidate(
                workspace_id=workspace.id,
                numero_controle_pncp=identity,
                title="Alias histórico",
                merged_into_candidate_id=canonical.id,
                es_rank=None,
            )
        )
        db.commit()
        rows = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace.id, numero_controle_pncp=identity)
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        assert [row.merged_into_candidate_id for row in rows] == [None, canonical.id]


def test_concurrent_candidate_discovery_serializes_rank_assignment_on_sqlite(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'candidate-rank-race.db').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 0.01},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add(
            Workspace(
                id="ws-race",
                descricao_necessidade="equipamentos",
                criterios_json="{}",
            )
        )
        db.add_all(
            [
                WorkspaceCandidate(
                    workspace_id="ws-race",
                    numero_controle_pncp="00394411000109-1-000001/2026",
                    title="Primeiro",
                    es_rank=1,
                ),
                WorkspaceCandidate(
                    workspace_id="ws-race",
                    numero_controle_pncp="00394411000109-1-000004/2026",
                    title="Quarto",
                    es_rank=4,
                ),
            ]
        )
        db.commit()

    cases = _lifecycle_cases()
    context = ExecutionContext.http(workspace_id="ws-race")
    start_barrier = threading.Barrier(2)

    def discover(identity):
        start_barrier.wait(timeout=5)
        with factory() as db:
            return cases.upsert_candidate_discoveries(
                db,
                context,
                "ws-race",
                [
                    {
                        "numero_controle_pncp": identity,
                        "title": f"Contratação {identity}",
                    }
                ],
            )

    identities = [
        "00394411000109-1-000005/2026",
        "00394411000109-1-000006/2026",
    ]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(discover, identities))

    assert all(result[0]["new_candidate"] is True for result in results)
    with factory() as db:
        inserted = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.workspace_id == "ws-race",
                WorkspaceCandidate.numero_controle_pncp.in_(identities),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .order_by(WorkspaceCandidate.es_rank.asc())
            .all()
        )
        assert [row.es_rank for row in inserted] == [5, 6]
        assert {row.numero_controle_pncp for row in inserted} == set(identities)


def test_empty_candidate_discovery_releases_sqlite_write_transaction(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'candidate-empty-write.db').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 0.01},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add(
            Workspace(
                id="ws-empty-write",
                descricao_necessidade="equipamentos",
                criterios_json="{}",
            )
        )
        db.commit()

    cases = _lifecycle_cases()
    context = ExecutionContext.http(workspace_id="ws-empty-write")
    with factory() as first:
        assert (
            cases.upsert_candidate_discoveries(
                first,
                context,
                "ws-empty-write",
                [],
            )
            == []
        )
        with factory() as second:
            result = cases.upsert_candidate_discoveries(
                second,
                context,
                "ws-empty-write",
                [
                    {
                        "numero_controle_pncp": "00394411000109-1-000007/2026",
                        "title": "Sétimo",
                    }
                ],
            )
            assert result[0]["new_candidate"] is True


@pytest.mark.parametrize(
    ("cached_number", "expected_number"),
    [
        ("1", "Ata nº 0001/2026"),
        ("0001", "Ata nº 0001/2026"),
        ("2", "2"),
        ("2026", "2026"),
        ("ARP 9/2026", "ARP 9/2026"),
    ],
)
def test_browser_cases_are_local_deduplicate_atas_and_locate_targets_across_population(
    cached_number, expected_number
):
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        workspace = Workspace(
            id="ws-browser",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        edital_parent = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000001/2026",
            title="Edital 1/2026",
            description="Compra de computadores",
            orgao_nome="Órgão Edital",
            uf="RJ",
            es_rank=1,
        )
        ata_only_parent = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000009/2026",
            title="Contratação 00394411000109-1-000009/2026",
            es_rank=5,
        )
        db.add_all([workspace, edital_parent, ata_only_parent])
        db.flush()
        ata_a = f"{edital_parent.numero_controle_pncp}-000001"
        ata_b = f"{ata_only_parent.numero_controle_pncp}-000002"
        db.add_all(
            [
                _occurrence(
                    workspace.id,
                    edital_parent.id,
                    ata_a,
                    {
                        "numero_ata": "Ata nº 0001/2026",
                        "ata_pncp_id": ata_a,
                        "data_atualizacao": "2026-01-02",
                        "orgao_nome": "Órgão Snapshot",
                        "local": "Niterói/RJ",
                        "permite_adesao": False,
                        "objeto": "Snapshot antigo",
                    },
                ),
                _occurrence(
                    workspace.id,
                    ata_only_parent.id,
                    ata_b,
                    {
                        "numero_ata": "ARP 2/2026",
                        "ata_pncp_id": ata_b,
                        "data_atualizacao": "2026-02-02",
                        "orgao_nome": "Órgão Ata",
                        "local": "Maricá/RJ",
                        "permite_adesao": True,
                        "objeto": "Segunda ata descoberta",
                    },
                ),
            ]
        )
        db.commit()

        now = datetime.now(timezone.utc)
        cache = SQLAlchemyProcurementCacheStore.from_session(db)
        cache.write_success(
            edital_parent.numero_controle_pncp,
            ResourceRef(ResourceKind.ATA_ENTITIES),
            [
                {
                    "numeroControlePNCPAta": ata_a,
                    "numeroControlePncpCompra": edital_parent.numero_controle_pncp,
                    "numeroAtaRegistroPreco": cached_number,
                    "dataAtualizacao": "2026-03-03",
                    "orgaoEntidade": {"razaoSocial": "Órgão Cache"},
                    "unidadeOrgao": {"municipioNome": "Niterói", "ufSigla": "RJ"},
                    "permiteAdesao": True,
                    "objetoContratacao": "Objeto atualizado no cache",
                    "link_sistema_origem": "https://origem.example/ata/1",
                },
                {
                    "numeroControlePNCPAta": f"{edital_parent.numero_controle_pncp}-000003",
                    "numeroControlePncpCompra": edital_parent.numero_controle_pncp,
                    "numeroAtaRegistroPreco": "ARP 3/2026",
                    "objetoContratacao": "Terceira ata cacheada",
                },
                {
                    "numeroControlePNCPAta": "99999999999999-1-000777/2026-000001",
                    "numeroControlePncpCompra": "99999999999999-1-000777/2026",
                    "numeroAtaRegistroPreco": "Ata de outro pai",
                },
            ],
            attempted_at=now,
            fetched_at=now,
        )
        cache.write_failure(
            ata_only_parent.numero_controle_pncp,
            ResourceRef(ResourceKind.ATA_ENTITIES),
            attempted_at=now,
            error="refresh falhou",
        )

        cases = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        context = ExecutionContext.http(workspace_id=workspace.id)

        editais = cases.page(
            db,
            context,
            workspace.id,
            view="editais",
            limit=1,
            offset=0,
            target_candidate_id=ata_only_parent.id,
        )
        assert editais["total_candidates"] == 2
        assert editais["total_atas"] == 3
        assert editais["offset"] == 1
        assert [row["candidate_id"] for row in editais["rows"]] == [ata_only_parent.id]
        assert editais["rows"][0]["position"] == 2
        assert editais["target"] == {
            "found": True,
            "hidden_by_filter": False,
            "position": 2,
            "page_offset": 1,
        }

        atas = cases.page(
            db,
            context,
            workspace.id,
            view="atas",
            limit=10,
            offset=0,
        )
        assert atas["total"] == 3
        assert [row["ata_pncp_id"] for row in atas["rows"]] == [
            ata_a,
            f"{edital_parent.numero_controle_pncp}-000003",
            ata_b,
        ]
        first = atas["rows"][0]
        assert first["numero_ata"] == expected_number
        assert first["orgao_nome"] == "Órgão Cache"
        assert first["objeto"] == "Objeto atualizado no cache"
        assert first["permite_adesao"] is True
        assert first["data_atualizacao"] == "2026-03-03"
        assert first["pncp_url"] == "https://pncp.gov.br/atas/00394411000109/2026/1/1"
        assert first["source_url"] == "https://origem.example/ata/1"
        fallback = atas["rows"][2]
        assert fallback["objeto"] == "Segunda ata descoberta"
        assert fallback["resource_state"] == "failed"

        searched = cases.page(
            db,
            context,
            workspace.id,
            view="atas",
            q="segunda ata",
            limit=1,
            offset=0,
        )
        assert searched["total"] == 1
        assert searched["rows"][0]["ata_pncp_id"] == ata_b

        hidden = cases.page(
            db,
            context,
            workspace.id,
            view="editais",
            q="computadores",
            target_candidate_id=ata_only_parent.id,
            limit=50,
            offset=0,
        )
        assert hidden["target"]["found"] is True
        assert hidden["target"]["hidden_by_filter"] is True
        assert transport.calls == []


def test_browser_partial_metadata_keeps_values_from_contracting_source():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        workspace = Workspace(
            id="ws-partial-metadata",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000031/2026",
            title="Edital 31/2026",
            description="Compra de notebooks",
            valor_estimado=250000.0,
            valor_homologado=240000.0,
            sigiloso=True,
            orgao_nome="Órgão da contratação",
            uf="RJ",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="edital",
                source_entity_id=candidate.numero_controle_pncp,
                query_text="equipamentos",
                source_rank=1,
                criteria_json="{}",
                payload_json="{}",
            )
        )
        db.commit()

        now = datetime.now(timezone.utc)
        SQLAlchemyProcurementCacheStore.from_session(db).write_success(
            candidate.numero_controle_pncp,
            ResourceRef(ResourceKind.METADATA),
            {"objetoCompra": "Compra de notebooks atualizada"},
            attempted_at=now,
            fetched_at=now,
        )
        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )

        page = browser.page(
            db,
            ExecutionContext.http(workspace_id=workspace.id),
            workspace.id,
            view="editais",
        )

        assert page["rows"][0]["objeto"] == "Compra de notebooks atualizada"
        assert page["rows"][0]["valor_estimado"] == 250000.0
        assert page["rows"][0]["valor_homologado"] == 240000.0
        assert page["rows"][0]["sigiloso"] is True
        assert transport.calls == []


def test_browser_edital_uses_search_snapshot_fields_without_metadata_hydration():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        workspace = Workspace(
            id="ws-search-summary",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="00394411000109-1-000032/2026",
            title="Pregão 32/2026",
            description="Compra de notebooks",
            valor_estimado=250000.0,
            valor_homologado=240000.0,
            sigiloso=False,
            orgao_nome="Órgão da contratação",
            uf="RJ",
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.flush()
        db.add(
            CandidateDiscoveryOccurrence(
                workspace_id=workspace.id,
                candidate_id=candidate.id,
                source_type="edital",
                source_entity_id=candidate.numero_controle_pncp,
                query_text="equipamentos",
                source_rank=1,
                criteria_json="{}",
                payload_json=json.dumps(
                    {
                        "modalidade": "Pregão - Eletrônico",
                        "srp": True,
                        "data_atualizacao": "2026-10-02T13:00:00",
                        "local": "Maricá/RJ",
                    },
                    ensure_ascii=False,
                ),
            )
        )
        db.commit()

        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        page = browser.page(
            db,
            ExecutionContext.http(workspace_id=workspace.id),
            workspace.id,
            view="editais",
        )

        row = page["rows"][0]
        assert row["modalidade"] == "Pregão - Eletrônico"
        assert row["srp"] is True
        assert row["data_atualizacao"] == "2026-10-02T13:00:00"
        assert row["local"] == "Maricá/RJ"
        assert row["valor_estimado"] == 250000.0
        assert row["valor_homologado"] == 240000.0
        assert transport.calls == []


def test_browser_http_exposes_local_page_and_does_not_leak_foreign_target():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        db.add_all(
            [
                Workspace(id="ws-http", descricao_necessidade="objeto", criterios_json="{}"),
                Workspace(id="ws-other", descricao_necessidade="outro", criterios_json="{}"),
            ]
        )
        db.flush()
        own = WorkspaceCandidate(
            workspace_id="ws-http",
            numero_controle_pncp="00394411000109-1-000010/2026",
            title="Edital HTTP",
            description="Objeto pesquisável",
            es_rank=3,
        )
        foreign = WorkspaceCandidate(
            workspace_id="ws-other",
            numero_controle_pncp="00394411000109-1-000011/2026",
            title="Não pode vazar",
            es_rank=1,
        )
        db.add_all([own, foreign])
        db.commit()

        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_workspace_browser_cases] = lambda: browser
        try:
            client = TestClient(app)
            response = client.get(
                f"/api/workspace/ws-http/browser?view=editais&target_candidate_id={foreign.id}"
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["rows"][0]["candidate_id"] == own.id
            assert payload["target"] == {
                "found": False,
                "hidden_by_filter": False,
                "position": None,
                "page_offset": None,
            }
            assert payload["total_candidates"] == 1
            assert transport.calls == []

            invalid = client.get("/api/workspace/ws-http/browser?view=contratos")
            assert invalid.status_code == 422
        finally:
            app.dependency_overrides.clear()


def test_browser_references_find_ata_outside_visible_page_as_canonical_parent_without_network():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        workspace = Workspace(
            id="ws-references",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        db.add(workspace)
        db.flush()

        candidates = []
        for index in range(1, 62):
            candidate = WorkspaceCandidate(
                workspace_id=workspace.id,
                numero_controle_pncp=f"00394411000109-1-{index:06d}/2026",
                title=f"Edital {index}/2026",
                description=f"Objeto {index}",
                es_rank=index,
            )
            db.add(candidate)
            candidates.append(candidate)
        db.flush()

        parent = candidates[60]
        ata_id = f"{parent.numero_controle_pncp}-000007"
        db.add(
            _occurrence(
                workspace.id,
                parent.id,
                ata_id,
                {
                    "numero_ata": "ARP 61/2026",
                    "objeto": "Registro de preços para notebooks",
                },
            )
        )
        db.commit()

        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        result = browser.references(
            db,
            ExecutionContext.http(workspace_id=workspace.id),
            workspace.id,
            q=ata_id,
            limit=20,
            offset=0,
        )

        assert result["total"] == 1
        assert result["results"] == [
            {
                "candidate_id": parent.id,
                "title": "Edital 61/2026",
                "numero_controle_pncp": parent.numero_controle_pncp,
                "reference": f"@candidate-{parent.id}",
                "ata_pncp_id": ata_id,
                "ata_numero": "ARP 61/2026",
            }
        ]
        assert transport.calls == []


def test_browser_references_http_is_scoped_and_local():
    factory = _session_factory()
    transport = _NoNetworkTransport()
    procurement = ProcurementAcquisition(transport)
    with factory() as db:
        own_workspace = Workspace(
            id="ws-ref-http",
            descricao_necessidade="equipamentos",
            criterios_json="{}",
        )
        foreign_workspace = Workspace(
            id="ws-ref-foreign",
            descricao_necessidade="outro",
            criterios_json="{}",
        )
        db.add_all([own_workspace, foreign_workspace])
        db.flush()
        own = WorkspaceCandidate(
            workspace_id=own_workspace.id,
            numero_controle_pncp="00394411000109-1-000091/2026",
            title="Edital 91/2026",
            es_rank=1,
        )
        foreign = WorkspaceCandidate(
            workspace_id=foreign_workspace.id,
            numero_controle_pncp="00394411000109-1-000092/2026",
            title="Edital estrangeiro",
            es_rank=1,
        )
        db.add_all([own, foreign])
        db.flush()
        own_ata = f"{own.numero_controle_pncp}-000001"
        foreign_ata = f"{foreign.numero_controle_pncp}-000001"
        db.add(_occurrence(own_workspace.id, own.id, own_ata, {"numero_ata": "ARP 91/2026"}))
        db.add(
            _occurrence(
                foreign_workspace.id,
                foreign.id,
                foreign_ata,
                {"numero_ata": "ARP secreta 92/2026"},
            )
        )
        db.commit()

        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(),
            PermitAllAuthorizationPolicy(),
            procurement,
        )
        from main import app

        def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_workspace_browser_cases] = lambda: browser
        try:
            client = TestClient(app)
            response = client.get(
                "/api/workspace/ws-ref-http/browser/references?q=ARP%2091&limit=20&offset=0"
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["total"] == 1
            assert payload["results"][0]["candidate_id"] == own.id
            assert payload["results"][0]["ata_pncp_id"] == own_ata

            foreign_response = client.get(
                f"/api/workspace/ws-ref-http/browser/references?q={foreign_ata}"
            )
            assert foreign_response.status_code == 200
            assert foreign_response.json()["results"] == []
            assert transport.calls == []
        finally:
            app.dependency_overrides.clear()
