import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, CacheContratacao
from app.integrations.pncp import PNCPClient
from app.integrations.pncp_observability import MemoryPNCPEventRecorder
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ProcurementDiscovery,
    ResourceKind,
    ResourceRef,
    ResourceState,
    SharedAcquisitionTimeout,
)


NCP = "00000000000191-1-000001/2026"


class ObservedWaitCondition(threading.Condition):
    def __init__(self):
        super().__init__()
        self.wait_started = threading.Event()

    def wait(self, timeout=None):
        self.wait_started.set()
        return super().wait(timeout)


class FakeClock:
    def __init__(self, value=None):
        self.value = value or datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, delta):
        self.value += delta


class FakeTransport:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def fetch(self, ncp, ref):
        self.calls.append((ncp, ref.key))
        value = self.responses.get(ref.key)
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value()
        return value


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'procurement.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_procurement_discovery_owns_search_options_and_normalization():
    calls = []

    class FakeIngestion:
        def buscar_lista_contratacoes(self, **kwargs):
            calls.append(("contracts", kwargs))
            return [
                SimpleNamespace(
                    numero_controle_pncp="pncp-contract",
                    title="Notebook",
                    description="Notebook 16 GB",
                    valorTotalEstimado=4500,
                    valorTotalHomologado=4200,
                    orgao_nome="Órgão teste",
                    uf="RJ",
                    data_publicacao_pncp=None,
                )
            ]

        def buscar_atas_rp(self, **kwargs):
            calls.append(("atas", kwargs))
            return [
                SimpleNamespace(
                    numero_controle_pncp_ata=(
                        "00000000000191-1-000001/2026-000001"
                    ),
                    numero_controle_pncp_compra=(
                        "00000000000191-1-000001/2026"
                    ),
                    sequencial_compra=1,
                    sequencial_ata=1,
                    numero_ata="1/2026",
                    objeto="Notebook",
                    valor_estimado=4400,
                    valor_homologado=4100,
                    orgao_nome="Órgão teste",
                    uf="RJ",
                    permite_adesao=True,
                    situacao="vigente",
                )
            ]

    discovery = ProcurementDiscovery(FakeIngestion())

    contracts = discovery.search_contracts(
        term="notebook", max_results=7, status="encerradas"
    )
    discovery.search_atas(term="notebook", max_results=5)
    atas = discovery.search_atas(
        term="notebook", max_results=5, only_current=False
    )

    assert calls == [
        (
            "contracts",
            {
                "termo_busca": "notebook",
                "max_resultados": 7,
                "status": "encerradas",
            },
        ),
        ("atas", {"palavra_chave": "notebook", "tamanho_pagina": 5}),
        (
            "atas",
            {
                "palavra_chave": "notebook",
                "tamanho_pagina": 5,
                "somente_vigentes": False,
            },
        ),
    ]
    assert contracts[0]["numero_controle_pncp"] == "pncp-contract"
    assert contracts[0]["valor_homologado"] == 4200
    assert atas[0]["numero_controle_pncp"] == NCP
    assert atas[0]["source_entity_id"] == f"{NCP}-000001"
    assert atas[0]["tipo_documento"] == "edital"
    assert atas[0]["source_type"] == "ata"


def test_transport_routes_ata_supplements_by_full_ata_identity():
    from app.procurement.transport import PNCPMetadataTransport

    client = MagicMock(spec=PNCPClient)
    client.buscar_partes_por_ata_strict.return_value = [{"tipo": "gerenciadora"}]
    client.buscar_contratos_por_ata_strict.return_value = [
        {"numeroControlePNCP": "00000000000191-2-000001/2026"}
    ]
    transport = PNCPMetadataTransport(client)
    ata_id = f"{NCP}-000001"

    assert transport.fetch(
        NCP,
        ResourceRef(ResourceKind.ATA_PARTIES, entity_id=ata_id),
    ) == [{"tipo": "gerenciadora"}]
    assert transport.fetch(
        NCP,
        ResourceRef(ResourceKind.ATA_CONTRACTS, entity_id=ata_id),
    )[0]["numeroControlePNCP"].endswith("/2026")
    client.buscar_partes_por_ata_strict.assert_called_once_with(ata_id)
    client.buscar_contratos_por_ata_strict.assert_called_once_with(ata_id)


def test_cold_and_warm_cache_keep_metadata_and_items_separate(sessions):
    clock = FakeClock()
    transport = FakeTransport(
        {
            ResourceKind.METADATA.value: {"objetoCompra": "Água"},
            ResourceKind.ITEMS.value: [{"numeroItem": 1}],
        }
    )
    acquisition = ProcurementAcquisition(transport, clock=clock)

    with sessions() as db:
        cold = acquisition.hydrate(db, NCP, [ResourceKind.METADATA, ResourceKind.ITEMS])
        warm = acquisition.hydrate(db, NCP, [ResourceKind.METADATA, ResourceKind.ITEMS])

    assert cold.get(ResourceKind.METADATA).state == ResourceState.FRESH
    assert cold.get(ResourceKind.ITEMS).state == ResourceState.FRESH
    assert warm.get(ResourceKind.METADATA).from_cache is True
    assert warm.get(ResourceKind.ITEMS).from_cache is True
    assert transport.calls == [
        (NCP, ResourceKind.METADATA.value),
        (NCP, ResourceKind.ITEMS.value),
    ]
    with sessions() as db:
        source_types = {
            row.source_type
            for row in db.query(CacheContratacao).filter_by(numero_controle_pncp=NCP).all()
        }
    assert "procurement:v1:metadata" in source_types
    assert "procurement:v1:items" in source_types


def test_cache_writer_dual_writes_lightweight_state_projection(sessions):
    clock = FakeClock()
    acquisition = ProcurementAcquisition(
        FakeTransport({ResourceKind.METADATA.value: {"objetoCompra": "Água"}}),
        clock=clock,
    )

    with sessions() as db:
        acquisition.hydrate(db, NCP, [ResourceKind.METADATA])

    with sessions() as db:
        row = db.query(CacheContratacao).filter_by(
            numero_controle_pncp=NCP,
            source_type="procurement:v1:metadata",
        ).one()
        assert row.cache_version == 1
        assert row.cache_state == "success"
        assert row.cache_fetched_at is not None
        assert row.cache_attempted_at is not None
        assert row.cache_is_empty is False


def test_lightweight_state_read_does_not_decode_projected_payload(sessions):
    now = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)
    with sessions() as db:
        db.add(
            CacheContratacao(
                numero_controle_pncp=NCP,
                source_type="procurement:v1:metadata",
                dados_json="this is intentionally not json",
                cache_version=1,
                cache_state="success",
                cache_fetched_at=now,
                cache_attempted_at=now,
                cache_is_empty=False,
                updated_at=now,
            )
        )
        db.commit()

    acquisition = ProcurementAcquisition(FakeTransport(), clock=FakeClock(now))
    with sessions() as db:
        state = acquisition.read_state_batch(db, [NCP], [ResourceKind.METADATA])[NCP]

    result = state.get(ResourceKind.METADATA)
    assert result.state == ResourceState.FRESH
    assert result.data is None
    assert result.from_cache is True


def test_lightweight_state_read_falls_back_only_for_legacy_pair(sessions):
    now = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)
    with sessions() as db:
        db.add_all(
            [
                CacheContratacao(
                    numero_controle_pncp=NCP,
                    source_type="procurement:v1:metadata",
                    dados_json="this projected row must not be decoded",
                    cache_version=1,
                    cache_state="success",
                    cache_fetched_at=now,
                    cache_attempted_at=now,
                    cache_is_empty=False,
                    updated_at=now,
                ),
                CacheContratacao(
                    numero_controle_pncp=NCP,
                    source_type="arquivos",
                    dados_json='[{"titulo":"edital.pdf"}]',
                    updated_at=now,
                ),
            ]
        )
        db.commit()

    acquisition = ProcurementAcquisition(FakeTransport(), clock=FakeClock(now))
    with sessions() as db:
        state = acquisition.read_state_batch(
            db,
            [NCP],
            [ResourceKind.METADATA, ResourceKind.CONTRATACAO_FILES],
        )[NCP]

    assert state.get(ResourceKind.METADATA).state == ResourceState.FRESH
    files = state.get(ResourceKind.CONTRATACAO_FILES)
    assert files.state == ResourceState.FRESH
    assert files.legacy_projection is True


def test_empty_failed_stale_and_unattempted_are_distinct_and_restart_safe(sessions):
    clock = FakeClock()
    transport = FakeTransport(
        {
            ResourceKind.CONTRATACAO_FILES.value: [],
            ResourceKind.ATA_ENTITIES.value: RuntimeError("pncp down"),
            ResourceKind.METADATA.value: {"objetoCompra": "cached"},
        }
    )
    acquisition = ProcurementAcquisition(transport, clock=clock)

    with sessions() as db:
        first = acquisition.hydrate(
            db,
            NCP,
            [ResourceKind.CONTRATACAO_FILES, ResourceKind.ATA_ENTITIES, ResourceKind.METADATA],
        )
    assert first.get(ResourceKind.CONTRATACAO_FILES).state == ResourceState.EMPTY
    assert first.get(ResourceKind.ATA_ENTITIES).state == ResourceState.FAILED
    assert first.get(ResourceKind.CONTRATO_ENTITIES).state == ResourceState.UNATTEMPTED

    clock.advance(timedelta(days=91))
    transport.responses[ResourceKind.METADATA.value] = RuntimeError("refresh failed")
    restarted = ProcurementAcquisition(transport, clock=clock)
    with sessions() as db:
        stale = restarted.hydrate(db, NCP, [ResourceKind.METADATA])
        retry_failed = restarted.hydrate(db, NCP, [ResourceKind.ATA_ENTITIES])

    metadata = stale.get(ResourceKind.METADATA)
    assert metadata.state == ResourceState.STALE
    assert metadata.data == {"objetoCompra": "cached"}
    assert metadata.error == "refresh failed"
    assert retry_failed.get(ResourceKind.ATA_ENTITIES).state == ResourceState.FAILED
    assert transport.calls.count((NCP, ResourceKind.ATA_ENTITIES.value)) == 2


def test_ambiguous_legacy_empty_is_refetched_but_proven_entity_shape_can_project(sessions):
    with sessions() as db:
        db.add_all(
            [
                CacheContratacao(
                    numero_controle_pncp=NCP,
                    source_type="atas",
                    dados_json="[]",
                ),
                CacheContratacao(
                    numero_controle_pncp="00000000000191-1-000002/2026",
                    source_type="contratos",
                    dados_json='[{"numeroContrato":"C-1","objeto":"Serviço"}]',
                ),
            ]
        )
        db.commit()

    transport = FakeTransport({ResourceKind.ATA_ENTITIES.value: [{"numeroAtaRegistroPreco": "A-1"}]})
    acquisition = ProcurementAcquisition(transport)
    with sessions() as db:
        refreshed = acquisition.hydrate(db, NCP, [ResourceKind.ATA_ENTITIES])
        projected = acquisition.hydrate(
            db,
            "00000000000191-1-000002/2026",
            [ResourceKind.CONTRATO_ENTITIES],
        )

    assert refreshed.get(ResourceKind.ATA_ENTITIES).data == [{"numeroAtaRegistroPreco": "A-1"}]
    assert (NCP, ResourceKind.ATA_ENTITIES.value) in transport.calls
    contract = projected.get(ResourceKind.CONTRATO_ENTITIES)
    assert contract.data[0]["numeroContrato"] == "C-1"
    assert contract.legacy_projection is True
    with sessions() as db:
        legacy = db.query(CacheContratacao).filter_by(
            numero_controle_pncp=NCP,
            source_type="atas",
        ).one()
        assert legacy.dados_json == "[]"


def test_stale_proven_legacy_data_survives_failed_refresh(sessions):
    old = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with sessions() as db:
        db.add(
            CacheContratacao(
                numero_controle_pncp=NCP,
                source_type="contratos",
                dados_json='[{"numeroContrato":"OLD","objeto":"Serviço"}]',
                updated_at=old,
            )
        )
        db.commit()

    clock = FakeClock(datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc))
    transport = FakeTransport({ResourceKind.CONTRATO_ENTITIES.value: RuntimeError("provider unavailable")})
    acquisition = ProcurementAcquisition(transport, clock=clock)
    with sessions() as db:
        result = acquisition.hydrate(db, NCP, [ResourceKind.CONTRATO_ENTITIES])

    contract = result.get(ResourceKind.CONTRATO_ENTITIES)
    assert contract.state == ResourceState.STALE
    assert contract.data == [{"numeroContrato": "OLD", "objeto": "Serviço"}]
    assert contract.error == "provider unavailable"
    with sessions() as db:
        assert db.query(CacheContratacao).filter_by(
            numero_controle_pncp=NCP,
            source_type="contratos",
        ).one().dados_json.startswith('[{"numeroContrato"')


def test_partial_resource_failure_preserves_successful_sibling(sessions):
    transport = FakeTransport(
        {
            ResourceKind.METADATA.value: RuntimeError("metadata failed"),
            ResourceKind.ITEMS.value: [{"numeroItem": 7}],
        }
    )
    acquisition = ProcurementAcquisition(transport)
    with sessions() as db:
        result = acquisition.hydrate(db, NCP, [ResourceKind.METADATA, ResourceKind.ITEMS])

    assert result.get(ResourceKind.METADATA).state == ResourceState.FAILED
    assert result.get(ResourceKind.ITEMS).state == ResourceState.FRESH
    assert result.get(ResourceKind.ITEMS).data == [{"numeroItem": 7}]


def test_entity_files_have_independent_cache_identity(sessions):
    ata = "00000000000191-1-000010/2026"
    contrato = "00000000000191-1-000020/2026"
    ata_ref = ResourceRef(ResourceKind.ATA_FILES, ata)
    contrato_ref = ResourceRef(ResourceKind.CONTRATO_FILES, contrato)
    transport = FakeTransport(
        {
            ata_ref.key: [{"titulo": "ata.pdf"}],
            contrato_ref.key: [{"titulo": "contrato.pdf"}],
        }
    )
    acquisition = ProcurementAcquisition(transport)
    with sessions() as db:
        result = acquisition.hydrate(db, NCP, [ata_ref, contrato_ref])

    assert result.get(ata_ref).data == [{"titulo": "ata.pdf"}]
    assert result.get(contrato_ref).data == [{"titulo": "contrato.pdf"}]
    with sessions() as db:
        source_types = [row.source_type for row in db.query(CacheContratacao).all()]
    assert f"procurement:v1:ata_files:{ata}" in source_types
    assert f"procurement:v1:contrato_files:{contrato}" in source_types


def test_background_owner_and_foreground_waiter_share_metadata_then_retry_after_owner_failure(sessions):
    background_entered = threading.Event()
    foreground_entered = threading.Event()
    release_background = threading.Event()
    call_lock = threading.Lock()
    calls = 0

    class BlockingTransport:
        def fetch(self, _ncp, ref):
            nonlocal calls
            assert ref.kind == ResourceKind.METADATA
            with call_lock:
                calls += 1
                call_no = calls
            if call_no == 1:
                background_entered.set()
                assert release_background.wait(timeout=3)
                raise RuntimeError("background failed")
            foreground_entered.set()
            return {"objetoCompra": "foreground"}

    clock = FakeClock()
    acquisition = ProcurementAcquisition(BlockingTransport(), clock=clock)
    outcomes = {}

    def run(name, execution_class):
        with sessions() as db:
            outcomes[name] = acquisition.hydrate(
                db,
                NCP,
                [ResourceKind.METADATA],
                execution_class=execution_class,
            )

    background = threading.Thread(target=run, args=("background", ExecutionClass.BACKGROUND))
    foreground = threading.Thread(target=run, args=("foreground", ExecutionClass.FOREGROUND))
    background.start()
    assert background_entered.wait(timeout=3)
    foreground.start()
    assert not foreground_entered.wait(timeout=0.1)
    release_background.set()
    background.join(timeout=3)
    foreground.join(timeout=3)

    assert outcomes["background"].get(ResourceKind.METADATA).state == ResourceState.FAILED
    assert outcomes["foreground"].get(ResourceKind.METADATA).state == ResourceState.FAILED
    with sessions() as db:
        retry = acquisition.hydrate(db, NCP, [ResourceKind.METADATA])
    assert retry.get(ResourceKind.METADATA).state == ResourceState.FRESH
    assert retry.get(ResourceKind.METADATA).data == {"objetoCompra": "foreground"}
    assert calls == 2


def test_metadata_owner_rechecks_cache_after_claim(sessions, monkeypatch):
    transport = FakeTransport({"metadata": {"objetoCompra": "shared"}})
    acquisition = ProcurementAcquisition(transport)
    other = ProcurementAcquisition(transport)
    claim = acquisition._claim_inflight

    def claim_after_other_finishes(key):
        with sessions() as db:
            other.hydrate(db, NCP, [ResourceKind.METADATA])
        return claim(key)

    monkeypatch.setattr(acquisition, "_claim_inflight", claim_after_other_finishes)
    with sessions() as db:
        result = acquisition.hydrate(db, NCP, [ResourceKind.METADATA])

    assert result.get(ResourceKind.METADATA).data == {"objetoCompra": "shared"}
    assert result.get(ResourceKind.METADATA).from_cache
    assert transport.calls == [(NCP, "metadata")]


def test_metadata_waiter_timeout_does_not_release_owner_or_start_duplicate(sessions):
    owner_started = threading.Event()
    release_owner = threading.Event()
    call_lock = threading.Lock()
    calls = 0
    recorder = MemoryPNCPEventRecorder()

    class BlockingTransport:
        def fetch(self, _ncp, ref):
            nonlocal calls
            assert ref.kind is ResourceKind.METADATA
            with call_lock:
                calls += 1
            owner_started.set()
            assert release_owner.wait(timeout=3)
            return {"objetoCompra": "owner"}

    acquisition = ProcurementAcquisition(
        BlockingTransport(),
        metadata_wait_timeout=0.05,
        event_sink=recorder,
    )

    def run_owner():
        with sessions() as db:
            acquisition.hydrate(
                db,
                NCP,
                [ResourceKind.METADATA],
                execution_class=ExecutionClass.BACKGROUND,
            )

    owner = threading.Thread(target=run_owner)
    owner.start()
    assert owner_started.wait(timeout=3)

    for _ in range(2):
        with sessions() as db:
            with pytest.raises(SharedAcquisitionTimeout):
                acquisition.hydrate(
                    db,
                    NCP,
                    [ResourceKind.METADATA],
                    execution_class=ExecutionClass.FOREGROUND,
                )
        assert calls == 1

    timeout_events = [
        event
        for event in recorder.events
        if event.event == "pncp.acquisition.completed" and event.outcome == "timeout"
    ]
    assert len(timeout_events) == 2
    assert all(event.execution_class == "foreground" for event in timeout_events)
    assert all(event.cache_outcome == "coalesced" for event in timeout_events)
    assert all(event.retryable is True for event in timeout_events)

    release_owner.set()
    owner.join(timeout=3)
    assert not owner.is_alive()
    with sessions() as db:
        warm = acquisition.hydrate(db, NCP, [ResourceKind.METADATA])
    assert warm.get(ResourceKind.METADATA).data == {"objetoCompra": "owner"}
    assert calls == 1


def test_foreground_owner_and_background_waiter_share_one_metadata_acquisition(sessions):
    foreground_started = threading.Event()
    release_foreground = threading.Event()
    calls = []

    class BlockingTransport:
        def fetch(self, ncp, ref):
            calls.append((ncp, ref.key))
            foreground_started.set()
            assert release_foreground.wait(timeout=3)
            return {"objetoCompra": "foreground-owner"}

    acquisition = ProcurementAcquisition(BlockingTransport())
    outcomes = {}

    def run(name, execution_class):
        with sessions() as db:
            outcomes[name] = acquisition.hydrate(
                db,
                NCP,
                [ResourceKind.METADATA],
                execution_class=execution_class,
            )

    foreground = threading.Thread(
        target=run,
        args=("foreground", ExecutionClass.FOREGROUND),
    )
    background = threading.Thread(
        target=run,
        args=("background", ExecutionClass.BACKGROUND),
    )
    foreground.start()
    assert foreground_started.wait(timeout=3)
    background.start()
    assert calls == [(NCP, "metadata")]
    release_foreground.set()
    foreground.join(timeout=3)
    background.join(timeout=3)

    assert not foreground.is_alive()
    assert not background.is_alive()
    assert calls == [(NCP, "metadata")]
    assert outcomes["foreground"].get(ResourceKind.METADATA).data == {
        "objetoCompra": "foreground-owner"
    }
    assert outcomes["background"].get(ResourceKind.METADATA).data == {
        "objetoCompra": "foreground-owner"
    }


def test_foreground_admission_pauses_next_background_resource(sessions):
    background_first_started = threading.Event()
    release_background_first = threading.Event()
    foreground_started = threading.Event()
    release_foreground = threading.Event()
    background_second_started = threading.Event()

    class OrderedTransport:
        def fetch(self, _ncp, ref):
            if ref.kind is ResourceKind.METADATA:
                background_first_started.set()
                assert release_background_first.wait(timeout=3)
                return {"objetoCompra": "background"}
            if ref.kind is ResourceKind.ATA_ENTITIES:
                foreground_started.set()
                assert release_foreground.wait(timeout=3)
                return []
            if ref.kind is ResourceKind.ITEMS:
                background_second_started.set()
                return [{"numeroItem": 1}]
            raise AssertionError(f"unexpected resource: {ref.kind}")

    acquisition = ProcurementAcquisition(OrderedTransport())
    observed_condition = ObservedWaitCondition()
    acquisition._admission._condition = observed_condition
    errors = []

    def run_background():
        try:
            with sessions() as db:
                acquisition.hydrate(
                    db,
                    NCP,
                    [ResourceKind.METADATA, ResourceKind.ITEMS],
                    execution_class=ExecutionClass.BACKGROUND,
                )
        except Exception as exc:
            errors.append(exc)

    def run_foreground():
        try:
            with sessions() as db:
                acquisition.hydrate(
                    db,
                    NCP,
                    [ResourceKind.ATA_ENTITIES],
                    execution_class=ExecutionClass.FOREGROUND,
                )
        except Exception as exc:
            errors.append(exc)

    background = threading.Thread(target=run_background)
    foreground = threading.Thread(target=run_foreground)
    background.start()
    assert background_first_started.wait(timeout=3)

    foreground.start()
    assert foreground_started.wait(timeout=3), "foreground waited behind in-flight background"

    release_background_first.set()
    assert observed_condition.wait_started.wait(timeout=3)
    assert not background_second_started.is_set(), (
        "background admitted another resource while foreground was active"
    )

    release_foreground.set()
    assert background_second_started.wait(timeout=3)
    foreground.join(timeout=3)
    background.join(timeout=3)

    assert not foreground.is_alive()
    assert not background.is_alive()
    assert errors == []


def test_shared_pncp_client_cooldown_gate_uses_fake_clock():
    monotonic = [10.0]
    sleeps = []

    def clock():
        return monotonic[0]

    def sleeper(seconds):
        sleeps.append(seconds)
        monotonic[0] += seconds

    client = PNCPClient(clock=clock, sleeper=sleeper)
    client._extend_cooldown(2.5)
    response = MagicMock(status_code=200)
    session = MagicMock()
    session.request.return_value = response

    assert client._request_with_retry(session, "GET", "https://example.test") is response
    assert sleeps == [2.5]
    session.request.assert_called_once()


def test_pncp_cooldown_is_shared_across_client_instances():
    monotonic = [20.0]
    sleeps = []

    def clock():
        return monotonic[0]

    def sleeper(seconds):
        sleeps.append(seconds)
        monotonic[0] += seconds

    first = PNCPClient(clock=clock, sleeper=sleeper)
    second = PNCPClient(clock=clock, sleeper=sleeper)
    first._extend_cooldown(1.75)
    response = MagicMock(status_code=200)
    session = MagicMock()
    session.request.return_value = response

    assert second._request_with_retry(session, "GET", "https://example.test") is response
    assert sleeps == [1.75]
    session.request.assert_called_once()


def test_429_retry_after_extends_common_transport_cooldown():
    import requests

    monotonic = [0.0]
    sleeps = []

    def clock():
        return monotonic[0]

    def sleeper(seconds):
        sleeps.append(seconds)
        monotonic[0] += seconds

    response_429 = MagicMock(status_code=429, headers={"Retry-After": "3"})
    response_429.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=response_429
    )
    response_200 = MagicMock(status_code=200)
    response_200.raise_for_status.return_value = None
    session = MagicMock()
    session.request.side_effect = [response_429, response_200]
    client = PNCPClient(max_attempts=2, clock=clock, sleeper=sleeper)

    assert client._request_with_retry(session, "GET", "https://example.test") is response_200
    assert sleeps == [3.0]
    assert session.request.call_count == 2


def test_terminal_429_keeps_retry_after_for_next_caller():
    import requests

    monotonic = [0.0]
    sleeps = []

    def clock():
        return monotonic[0]

    def sleeper(seconds):
        sleeps.append(seconds)
        monotonic[0] += seconds

    response_429 = MagicMock(status_code=429, headers={"Retry-After": "4"})
    response_429.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=response_429
    )
    first_session = MagicMock()
    first_session.request.return_value = response_429
    client = PNCPClient(max_attempts=1, clock=clock, sleeper=sleeper)

    with pytest.raises(requests.exceptions.HTTPError):
        client._request_with_retry(first_session, "GET", "https://example.test/first")

    response_200 = MagicMock(status_code=200)
    response_200.raise_for_status.return_value = None
    second_session = MagicMock()
    second_session.request.return_value = response_200

    assert client._request_with_retry(second_session, "GET", "https://example.test/second") is response_200
    assert sleeps == [4.0]
    second_session.request.assert_called_once()


@pytest.mark.parametrize(
    ("method_name", "args"),
    [
        ("list_licitacao_itens_strict", (NCP,)),
        ("listar_arquivos_strict", (NCP,)),
        ("buscar_atas_por_compra_strict", ("00000000000191", 2026, 1)),
        ("buscar_contratos_por_compra_strict", ("00000000000191", 2026, 1)),
    ],
)
def test_strict_collection_fetch_rejects_malformed_http_200(method_name, args):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    response.json.return_value = {"unexpected": "shape"}
    response.raise_for_status.return_value = None
    client._request_with_retry = MagicMock(return_value=response)

    with pytest.raises(Exception, match="coleção ausente"):
        getattr(client, method_name)(*args)


def test_strict_ata_fetch_treats_http_204_as_empty_collection():
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=204)
    client._request_with_retry = MagicMock(return_value=response)

    assert client.buscar_atas_por_compra_strict("00000000000191", 2026, 1) == []


@pytest.mark.parametrize("payload", [[], {}])
def test_strict_metadata_fetch_rejects_malformed_http_200(payload):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    client._request_with_retry = MagicMock(return_value=response)

    with pytest.raises(Exception, match="objeto ausente ou inválido"):
        client.buscar_metadados_contratacao_strict(NCP)
