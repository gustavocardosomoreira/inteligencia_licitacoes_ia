from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.procurement import (
    DocumentSizeLimitExceeded,
    DocumentRef,
    HydrationResult,
    PNCPDocumentTransport,
    ProcurementAcquisition,
    ProcurementDocumentService,
    ProcurementDocumentStore,
    ProcurementFileService,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
)
from app.integrations.pncp_enums import PNCPFileSource
from app.procurement.transport import PNCPMetadataTransport


ROOT_NCP = "80881915000192-1-000044/2026"
ATA_A = "80881915000192-1-000010/2026"
ATA_B = "80881915000192-1-000011/2026"
CONTRACT_A = "80881915000192-2-000055/2026"


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, delta: timedelta):
        self.now += delta


class FakeTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def fetch(self, _root_ncp, ref):
        self.calls.append(ref.key)
        response = self.responses[ref.key]
        if isinstance(response, Exception):
            raise response
        return response


def _sessions(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'issue118.sqlite'}")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_file_acquisition_is_warm_and_collision_safe_across_parent_entities(tmp_path):
    sessions = _sessions(tmp_path)
    transport = FakeTransport(
        {
            ResourceKind.CONTRATACAO_FILES.value: [
                {"sequencialDocumento": 1, "titulo": "edital.pdf", "tipoDocumentoId": 2}
            ],
            ResourceKind.ATA_ENTITIES.value: [
                {"numeroControlePNCP": ATA_A},
                {"numeroControlePNCP": ATA_B},
            ],
            ResourceKind.CONTRATO_ENTITIES.value: [],
            f"{ResourceKind.ATA_FILES.value}:{ATA_A}": [
                {"sequencialDocumento": 7, "titulo": "ata-a.pdf", "tipoDocumentoId": 11}
            ],
            f"{ResourceKind.ATA_FILES.value}:{ATA_B}": [
                {"sequencialDocumento": 7, "titulo": "ata-b.pdf", "tipoDocumentoId": 11}
            ],
            f"{ResourceKind.ATA_CONTRACTS.value}:{ATA_A}": [],
            f"{ResourceKind.ATA_CONTRACTS.value}:{ATA_B}": [],
        }
    )
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db:
        cold = files.list_files(db, ROOT_NCP)
        warm = files.list_files(db, ROOT_NCP)

    assert len(cold.files) == 3
    ata_files = [item for item in cold.files if item["source"] == "ata"]
    assert {item["source_entity_id"] for item in ata_files} == {ATA_A, ATA_B}
    assert len({item["id"] for item in ata_files}) == 2
    assert all(item["id"].startswith("ata__") and item["id"].endswith("__7") for item in ata_files)
    assert all(item["tipo_documento_nome"] == "Ata de Registro de Preço" for item in ata_files)
    assert files.resolve_file(cold.files, ata_files[0]["id"])["source_entity_id"] in {ATA_A, ATA_B}
    assert warm.files == cold.files
    assert len(transport.calls) == 7


def test_partial_related_failure_preserves_success_and_reports_error(tmp_path):
    sessions = _sessions(tmp_path)
    transport = FakeTransport(
        {
            ResourceKind.CONTRATACAO_FILES.value: [],
            ResourceKind.ATA_ENTITIES.value: [
                {"numeroControlePNCP": ATA_A},
                {"numeroControlePNCP": ATA_B},
            ],
            ResourceKind.CONTRATO_ENTITIES.value: [],
            f"{ResourceKind.ATA_FILES.value}:{ATA_A}": [
                {"sequencialDocumento": 3, "titulo": "ok.pdf"}
            ],
            f"{ResourceKind.ATA_FILES.value}:{ATA_B}": RuntimeError("ata files unavailable"),
            f"{ResourceKind.ATA_CONTRACTS.value}:{ATA_A}": [],
            f"{ResourceKind.ATA_CONTRACTS.value}:{ATA_B}": [],
        }
    )
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db:
        result = files.list_files(db, ROOT_NCP)

    assert [item["titulo"] for item in result.files] == ["ok.pdf"]
    assert result.state == "partial"
    assert any("ata files unavailable" in error for error in result.errors.values())


def test_ata_linked_contracts_fetch_contract_files_with_contract_identity(tmp_path):
    sessions = _sessions(tmp_path)
    ata_contracts_key = f"{ResourceKind.ATA_CONTRACTS.value}:{ATA_A}"
    contract_files_key = f"{ResourceKind.CONTRATO_FILES.value}:{CONTRACT_A}"
    transport = FakeTransport(
        {
            ResourceKind.CONTRATACAO_FILES.value: [],
            ResourceKind.ATA_ENTITIES.value: [{"numeroControlePNCP": ATA_A}],
            ResourceKind.CONTRATO_ENTITIES.value: [],
            f"{ResourceKind.ATA_FILES.value}:{ATA_A}": [],
            ata_contracts_key: [
                {"numeroControlePNCP": CONTRACT_A},
                {"numeroControlePNCP": CONTRACT_A},
            ],
            contract_files_key: [
                {"sequencialDocumento": 12, "titulo": "contrato-assinado.pdf"}
            ],
        }
    )
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db:
        result = files.list_files(db, ROOT_NCP)

    assert transport.calls.count(ata_contracts_key) == 1
    assert transport.calls.count(contract_files_key) == 1
    contract_files = [item for item in result.files if item["source"] == "contrato"]
    assert contract_files == [
        {
            "sequencialDocumento": 12,
            "titulo": "contrato-assinado.pdf",
            "source": "contrato",
            "source_type": "contrato",
            "source_entity_id": CONTRACT_A,
            "pncp_document_id": 12,
            "tipo_documento_nome": "Outros",
            "id": "contrato__12",
        }
    ]
    assert files.document_ref(ROOT_NCP, contract_files[0]).source_identity == (
        f"pncp:{ROOT_NCP}:contrato:{CONTRACT_A}:12"
    )


def test_failed_refresh_returns_stale_file_metadata_at_file_entry_point(tmp_path):
    sessions = _sessions(tmp_path)
    clock = FakeClock()
    key = ResourceKind.CONTRATACAO_FILES.value
    transport = FakeTransport({key: [{"sequencialDocumento": 4, "titulo": "cached.pdf"}]})
    files = ProcurementFileService(
        ProcurementAcquisition(
            transport,
            ttl=timedelta(days=1),
            clock=clock,
        )
    )

    with sessions() as db:
        first = files.list_files(db, ROOT_NCP, include_related=False)
    clock.advance(timedelta(days=2))
    transport.responses[key] = RuntimeError("refresh unavailable")
    with sessions() as db:
        stale = files.list_files(db, ROOT_NCP, include_related=False)

    assert first.files[0]["titulo"] == "cached.pdf"
    assert stale.files[0]["titulo"] == "cached.pdf"
    assert stale.state == "stale"
    assert stale.errors[key] == "refresh unavailable"

    with sessions() as db:
        reused = files.list_files(
            db, ROOT_NCP, include_related=False,
            prior_hydration=HydrationResult(ROOT_NCP, stale.resources),
        )
    assert reused.files == stale.files
    assert reused.errors == stale.errors
    assert transport.calls == [key, key]

    transport.responses[key] = [{"sequencialDocumento": 5, "titulo": "recovered.pdf"}]
    with sessions() as db:
        recovered = files.list_files(db, ROOT_NCP, include_related=False)
    assert recovered.state == "fresh"
    assert recovered.files[0]["titulo"] == "recovered.pdf"
    assert transport.calls == [key, key, key]


def test_ambiguous_empty_legacy_file_cache_does_not_suppress_procurement_hydration(tmp_path):
    sessions = _sessions(tmp_path)
    key = ResourceKind.CONTRATACAO_FILES.value
    transport = FakeTransport(
        {key: [{"sequencialDocumento": 9, "titulo": "fresh.pdf"}]}
    )
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db:
        result = files.list_files(
            db,
            ROOT_NCP,
            include_related=False,
            legacy_files={PNCPFileSource.compra: []},
        )

    assert [item["titulo"] for item in result.files] == ["fresh.pdf"]
    assert transport.calls == [key]
    assert result.legacy_sources == frozenset()


def test_prior_unattempted_files_still_receive_their_first_acquisition(tmp_path):
    sessions = _sessions(tmp_path)
    key = ResourceKind.CONTRATACAO_FILES.value
    ref = ResourceRef(ResourceKind.CONTRATACAO_FILES)
    prior = HydrationResult(ROOT_NCP, {
        key: ResourceResult(ref=ref, state=ResourceState.UNATTEMPTED),
    })
    transport = FakeTransport({key: [{"sequencialDocumento": 9, "titulo": "first.pdf"}]})
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db:
        result = files.list_files(db, ROOT_NCP, include_related=False, prior_hydration=prior)

    assert result.files[0]["titulo"] == "first.pdf"
    assert transport.calls == [key]


def test_prior_hydration_cannot_be_reused_for_another_purchase(tmp_path):
    sessions = _sessions(tmp_path)
    transport = FakeTransport({})
    files = ProcurementFileService(ProcurementAcquisition(transport))

    with sessions() as db, pytest.raises(ValueError, match="another contratação"):
        files.list_files(db, ROOT_NCP, prior_hydration=HydrationResult("another-ncp", {}))

    assert transport.calls == []


def test_document_transport_uses_parent_entity_identity_without_local_io():
    calls = []

    class Client:
        def baixar_arquivo(self, *args, **kwargs):
            calls.append((args, kwargs))
            return b"document"

    ref = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=7,
        source=PNCPFileSource.ata,
        name="ata.pdf",
        url="https://example.test/ata.pdf",
    )
    content = PNCPDocumentTransport(Client()).download(ref)

    assert content == b"document"
    assert calls == [
        (
            (ATA_A, 7),
            {
                "source_type": "ata",
                "url_direta": "https://example.test/ata.pdf",
            },
        )
    ]


def test_default_procurement_transports_share_the_same_pncp_cooldown_client():
    metadata = PNCPMetadataTransport()
    documents = PNCPDocumentTransport()

    assert metadata._client is documents._pncp_client


def test_document_materialization_uses_local_cache_without_second_remote_download(tmp_path):
    sessions = _sessions(tmp_path)

    class Transport:
        def __init__(self):
            self.calls = []

        def download(self, ref):
            self.calls.append(ref)
            return b"%PDF-1.4\nexample"

    transport = Transport()
    store = ProcurementDocumentStore(tmp_path / "downloads")
    service = ProcurementDocumentService(transport=transport, store=store)
    ref = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=7,
        source=PNCPFileSource.ata,
        name="ata.pdf",
        url="https://example.test/ata.pdf",
    )

    with sessions() as db:
        first = service.materialize(db, ref)
        second = service.materialize(db, ref)

    assert first == second
    assert first is not None
    assert len(transport.calls) == 1
    assert transport.calls[0].materialization_ncp == ATA_A
    assert transport.calls[0].source == PNCPFileSource.ata


def test_bounded_document_materialization_streams_to_disk_and_stops_at_limit(tmp_path):
    sessions = _sessions(tmp_path)

    class Transport:
        def __init__(self):
            self.yielded = 0

        def stream(self, _ref):
            for chunk in (b"PK\x03\x04", b"1234", b"overflow"):
                self.yielded += 1
                yield chunk

    transport = Transport()
    store = ProcurementDocumentStore(tmp_path / "downloads")
    service = ProcurementDocumentService(transport=transport, store=store)
    ref = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=17,
        source=PNCPFileSource.ata,
        name="ata.zip",
        url="https://example.test/ata.zip",
    )

    with sessions() as db:
        with pytest.raises(DocumentSizeLimitExceeded):
            service.materialize_bounded(db, ref, max_bytes=8)
        assert service.cached_path(db, ref) is None

    assert transport.yielded == 3
    assert not list((tmp_path / "downloads").rglob(".download-*"))


def test_bounded_document_materialization_reuses_cache_without_streaming(tmp_path):
    sessions = _sessions(tmp_path)

    class Transport:
        def __init__(self):
            self.calls = 0

        def stream(self, _ref):
            self.calls += 1
            yield b"PK\x03\x04cached"

    transport = Transport()
    service = ProcurementDocumentService(
        transport=transport,
        store=ProcurementDocumentStore(tmp_path / "downloads"),
    )
    ref = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=18,
        source=PNCPFileSource.ata,
        name="ata.zip",
        url="https://example.test/ata.zip",
    )

    with sessions() as db:
        first = service.materialize_bounded(db, ref, max_bytes=64)
        second = service.materialize_bounded(db, ref, max_bytes=64)
        with pytest.raises(DocumentSizeLimitExceeded):
            service.materialize_bounded(db, ref, max_bytes=1)

    assert first == second
    assert transport.calls == 1


def test_file_service_owns_normalized_file_to_document_identity():
    files = ProcurementFileService()
    item = {
        "id": "ata__deadbeef00__7",
        "source": "ata",
        "source_type": "ata",
        "source_entity_id": ATA_A,
        "pncp_document_id": 7,
        "titulo": "ata.pdf",
        "url": "https://example.test/ata.pdf",
    }

    ref = files.document_ref(ROOT_NCP, item)

    assert ref == DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=7,
        source=PNCPFileSource.ata,
        name="ata.pdf",
        url="https://example.test/ata.pdf",
    )
    assert ref.source_identity == (
        f"pncp:{ROOT_NCP}:ata:{ATA_A}:7"
    )


def test_related_document_identity_distinguishes_equal_ids_across_parents():
    first = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_A,
        document_id=7,
        source=PNCPFileSource.ata,
    )
    second = DocumentRef(
        numero_controle_pncp=ROOT_NCP,
        source_entity_id=ATA_B,
        document_id=7,
        source=PNCPFileSource.ata,
    )

    assert first.source_identity != second.source_identity


def test_related_document_resolution_requires_discovered_parent_identity():
    with pytest.raises(ValueError, match="identidade da entidade PNCP"):
        ProcurementFileService.resolve_document_ref(ROOT_NCP, [], "ata__7")
