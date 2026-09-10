import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import (
    ExecutionClass,
    HydrationResult,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
)
from app.procurement.transport import PNCPMetadataTransport
from app.services.candidate_detail import apply_procurement_hydration
from app.services.scheduler import MetadataScheduler
from app.services.workspace_service import WorkspaceService


NCP = "00000000000191-1-000001/2026"


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def _result(kind, data):
    return ResourceResult(
        ref=ResourceRef(kind),
        state=ResourceState.EMPTY if data in (None, [], {}) else ResourceState.FRESH,
        data=data,
        fetched_at=datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc),
    )


def test_foreground_candidate_detail_uses_metadata_only_procurement_resources():
    db = _db()
    workspace = Workspace(id="ws", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(workspace_id="ws", numero_controle_pncp=NCP, title="Edital")
    db.add_all([workspace, candidate])
    db.commit()

    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=NCP,
        resources={
            ResourceKind.METADATA.value: _result(ResourceKind.METADATA, {"objetoCompra": "Água"}),
            ResourceKind.ITEMS.value: _result(ResourceKind.ITEMS, []),
        },
    )
    service = WorkspaceService(procurement_acquisition=procurement)

    detail = service.get_candidate_detail(db, "ws", candidate.id, fetch_files=False)

    assert detail["metadata"]["objetoCompra"] == "Água"
    args = procurement.hydrate.call_args
    assert args.args[2] == [ResourceKind.METADATA, ResourceKind.ITEMS]
    assert args.kwargs["execution_class"] == ExecutionClass.FOREGROUND


def test_scheduler_uses_same_procurement_contract_with_background_intent_and_file_metadata_only():
    db = _db()
    workspace = Workspace(id="ws", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id="ws",
        numero_controle_pncp=NCP,
        title="Edital",
        tem_resultado=True,
    )
    db.add_all([workspace, candidate])
    db.commit()

    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=NCP,
        resources={
            ResourceKind.METADATA.value: _result(ResourceKind.METADATA, {"objetoCompra": "Água"}),
            ResourceKind.ITEMS.value: _result(ResourceKind.ITEMS, [{"numeroItem": 1}]),
            ResourceKind.CONTRATACAO_FILES.value: _result(
                ResourceKind.CONTRATACAO_FILES,
                [{"sequencialDocumento": 4, "titulo": "edital.pdf"}],
            ),
        },
    )
    scheduler = MetadataScheduler(procurement_acquisition=procurement)
    scheduler.set_active_workspace_id("ws")

    scheduler._enrich_one_candidate(db, candidate, "metadata")

    args = procurement.hydrate.call_args
    assert args.args[2] == [
        ResourceKind.METADATA,
        ResourceKind.ITEMS,
        ResourceKind.CONTRATACAO_FILES,
    ]
    assert args.kwargs["execution_class"] == ExecutionClass.ACTIVE_BACKGROUND
    db.refresh(candidate)
    assert candidate.arquivos_json is not None
    assert candidate.metadata_json is not None


def test_metadata_transport_never_downloads_file_bytes():
    client = MagicMock()
    client.buscar_metadados_contratacao_strict.return_value = {"objetoCompra": "Água"}
    client.list_licitacao_itens_strict.return_value = []
    client.listar_arquivos_strict.return_value = [{"titulo": "edital.pdf"}]
    transport = PNCPMetadataTransport(client)

    transport.fetch(NCP, ResourceRef(ResourceKind.METADATA))
    transport.fetch(NCP, ResourceRef(ResourceKind.ITEMS))
    transport.fetch(NCP, ResourceRef(ResourceKind.CONTRATACAO_FILES))

    client.baixar_arquivo.assert_not_called()


def test_verified_empty_deep_cache_does_not_delete_nonempty_legacy_candidate_projection():
    db = _db()
    workspace = Workspace(id="ws-legacy", descricao_necessidade="objeto", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=workspace.id,
        numero_controle_pncp=NCP,
        title="Edital",
        metadata_json='{"objetoCompra":"Legado","itens":[{"numeroItem":9}]}',
        arquivos_json='[{"id":3,"titulo":"legado.pdf"}]',
    )
    db.add_all([workspace, candidate])
    db.commit()

    procurement = MagicMock()
    procurement.hydrate.return_value = HydrationResult(
        numero_controle_pncp=NCP,
        resources={
            ResourceKind.METADATA.value: _result(ResourceKind.METADATA, {}),
            ResourceKind.ITEMS.value: _result(ResourceKind.ITEMS, []),
            ResourceKind.CONTRATACAO_FILES.value: _result(ResourceKind.CONTRATACAO_FILES, []),
        },
    )
    detail = WorkspaceService(procurement_acquisition=procurement).get_candidate_detail(
        db,
        workspace.id,
        candidate.id,
        fetch_files=True,
    )

    assert detail["metadata"]["objetoCompra"] == "Legado"
    assert detail["metadata"]["itens"] == [{"numeroItem": 9}]
    assert detail["arquivos"] == [{"id": 3, "titulo": "legado.pdf"}]


def test_metadata_success_preserves_legacy_items_when_items_fetch_failed():
    candidate = WorkspaceCandidate(
        workspace_id="ws-partial",
        numero_controle_pncp=NCP,
        metadata_json='{"objetoCompra":"Legado","itens":[{"numeroItem":9}]}',
    )
    failed_items = ResourceResult(
        ref=ResourceRef(ResourceKind.ITEMS),
        state=ResourceState.FAILED,
        error="pncp down",
    )
    hydration = HydrationResult(
        numero_controle_pncp=NCP,
        resources={
            ResourceKind.METADATA.value: _result(
                ResourceKind.METADATA,
                {"objetoCompra": "Atualizado"},
            ),
            ResourceKind.ITEMS.value: failed_items,
        },
    )

    apply_procurement_hydration(candidate, hydration)

    projected = json.loads(candidate.metadata_json)
    assert projected["objetoCompra"] == "Atualizado"
    assert projected["itens"] == [{"numeroItem": 9}]


def test_entity_hydration_does_not_overwrite_legacy_file_projections():
    candidate = WorkspaceCandidate(
        workspace_id="ws-entities",
        numero_controle_pncp=NCP,
        atas_json='[{"id":1,"titulo":"ata.pdf"}]',
        contratos_json='[{"id":2,"titulo":"contrato.pdf"}]',
    )
    hydration = HydrationResult(
        numero_controle_pncp=NCP,
        resources={
            ResourceKind.ATA_ENTITIES.value: _result(
                ResourceKind.ATA_ENTITIES,
                [{"numeroControlePNCP": "ata-entity"}],
            ),
            ResourceKind.CONTRATO_ENTITIES.value: _result(
                ResourceKind.CONTRATO_ENTITIES,
                [{"numeroControlePNCP": "contrato-entity"}],
            ),
        },
    )

    apply_procurement_hydration(candidate, hydration)

    assert candidate.atas_json == '[{"id":1,"titulo":"ata.pdf"}]'
    assert candidate.contratos_json == '[{"id":2,"titulo":"contrato.pdf"}]'
