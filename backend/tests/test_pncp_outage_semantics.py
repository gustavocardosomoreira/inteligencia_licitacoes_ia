import pytest
from unittest.mock import MagicMock
from app.integrations.pncp import PNCPClient
from app.procurement import ExecutionClass, ProcurementAcquisition, ResourceKind, ResourceState, ResourceRef
from tests.test_procurement_acquisition_117 import NCP, sessions
from datetime import timedelta
import requests
from tests.test_procurement_acquisition_117 import FakeClock
from app.procurement.transport import PNCPMetadataTransport


COLLECTION_CALLS = [
    ("list_licitacao_itens", (NCP,)),
    ("list_licitacao_itens_strict", (NCP,)),
    ("list_licitacao_resultados", (NCP, 1)),
    ("listar_arquivos", (NCP,)),
    ("listar_arquivos_strict", (NCP,)),
    ("buscar_atas_por_compra", ("00000000000191", 2026, 1)),
    ("buscar_atas_por_compra_strict", ("00000000000191", 2026, 1)),
    ("buscar_contratos_por_compra", ("00000000000191", 2026, 1)),
    ("buscar_contratos_por_compra_strict", ("00000000000191", 2026, 1)),
    ("buscar_partes_por_ata", (NCP + "-000001",)),
    ("buscar_partes_por_ata_strict", (NCP + "-000001",)),
    ("buscar_contratos_por_ata", (NCP + "-000001",)),
    ("buscar_contratos_por_ata_strict", (NCP + "-000001",)),
]


@pytest.mark.parametrize("method,args", COLLECTION_CALLS)
@pytest.mark.parametrize("failure", ["timeout", "http_503", "invalid_json", "error_envelope"])
def test_all_collection_entrypoints_preserve_failure(method, args, failure):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=503 if failure == "http_503" else 200)
    response.json.return_value = {"message": "Serviço indisponível"}
    if failure == "invalid_json":
        response.json.side_effect = ValueError("invalid JSON")
    client._request_with_retry = MagicMock(
        side_effect=requests.Timeout("offline") if failure == "timeout" else None,
        return_value=response,
    )
    with pytest.raises(Exception):
        getattr(client, method)(*args)


@pytest.mark.parametrize("method,args", COLLECTION_CALLS)
@pytest.mark.parametrize("status", [200, 204, 404])
def test_collections_accept_confirmed_empty(method, args, status):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=status)
    response.json.return_value = []
    client._request_with_retry = MagicMock(return_value=response)
    assert getattr(client, method)(*args) == []


def test_old_successful_empty_cache_is_rechecked_without_deleting_data(sessions):
    clock = FakeClock()
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    response.json.return_value = []
    client._request_with_retry = MagicMock(return_value=response)
    acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=clock)
    with sessions() as db:
        assert acquisition.hydrate(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS).state == ResourceState.EMPTY
    clock.advance(timedelta(minutes=6))
    response.json.return_value = [{"numeroItem": 1, "descricao": "Ar condicionado"}]
    restarted = ProcurementAcquisition(PNCPMetadataTransport(client), clock=clock)
    with sessions() as db:
        assert restarted.local_state(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS).state == ResourceState.STALE
        result = restarted.hydrate(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS)
    assert result.state == ResourceState.FRESH
    assert result.data == response.json.return_value


@pytest.mark.parametrize("stream", [False, True])
def test_document_outage_is_not_reported_as_missing(stream):
    client = PNCPClient(max_attempts=1)
    client._request_with_retry = MagicMock(side_effect=[
        requests.Timeout("offline"), MagicMock(status_code=404),
    ])
    with pytest.raises(RuntimeError, match="PNCP"):
        if stream:
            list(client.iterar_arquivo(NCP, 1))
        else:
            client.baixar_arquivo(NCP, 1)


@pytest.mark.parametrize("kind", [ResourceKind.ITEMS, ResourceKind.METADATA])
def test_authoritative_fallback_can_recover_primary_outage(kind):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    payload = [] if kind == ResourceKind.ITEMS else {"objetoCompra": "Ar condicionado"}
    response.json.return_value = payload
    client._request_with_retry = MagicMock(side_effect=[requests.Timeout(), response])
    assert PNCPMetadataTransport(client).fetch(NCP, ResourceRef(kind)) == payload


@pytest.mark.parametrize("method", ["buscar_metadados_contratacao", "buscar_metadados_contratacao_strict"])
@pytest.mark.parametrize("payload", [{"message": "indisponível"}, {"error": "offline"}, {}, {"status": 503, "message": "Unavailable", "requestId": "abc"}])
def test_metadata_rejects_error_objects(method, payload):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    client._request_with_retry = MagicMock(return_value=response)
    with pytest.raises(RuntimeError):
        getattr(client, method)(NCP)


@pytest.mark.parametrize("method,args", [
    ("buscar_contratacoes_por_texto", ("ar condicionado",)),
    ("search_atas_rp", ()),
])
@pytest.mark.parametrize("payload", [{}, {"message": "offline"}, {"items": [], "error": "offline"}])
def test_search_rejects_200_error_envelopes(method, args, payload):
    client = PNCPClient(max_attempts=1)
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    client._request_with_retry = MagicMock(return_value=response)
    result = getattr(client, method)(*args)
    assert result["error"] == "pncp_request_failed"


def test_hours_long_outage_preserves_last_items_then_recovers(sessions):
    clock = FakeClock()
    response = MagicMock(status_code=200)
    response.json.return_value = [{"numeroItem": 1, "descricao": "Anterior"}]
    client = PNCPClient(max_attempts=1)
    client._request_with_retry = MagicMock(return_value=response)
    acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=clock, ttl=timedelta(minutes=1))
    with sessions() as db:
        first = acquisition.hydrate(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS)
    client._request_with_retry.side_effect = requests.Timeout("offline")
    for _ in range(3):
        clock.advance(timedelta(hours=2))
        with sessions() as db:
            stale = acquisition.hydrate(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS)
        assert stale.state == ResourceState.STALE
        assert stale.data == first.data
        assert stale.fetched_at == first.fetched_at
        assert stale.error
    client._request_with_retry.side_effect = None
    response.json.return_value = [{"numeroItem": 1, "descricao": "Atualizado"}]
    with sessions() as db:
        recovered = acquisition.hydrate(db, NCP, [ResourceKind.ITEMS]).get(ResourceKind.ITEMS)
    assert recovered.state == ResourceState.FRESH
    assert recovered.data == response.json.return_value
    assert recovered.error is None


def test_dossier_foreground_outage_recovers_on_later_attempt():
    import json
    from app.candidate_dossier import CandidateDossierCases
    from app.workspace_core import ExecutionContext
    from tests.test_candidate_dossier import _database, _workspace

    clock = FakeClock()
    waits, calls = [], []
    client = PNCPClient(max_attempts=2, sleeper=waits.append)
    offline = True

    def request(*, url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response.status_code = 200
        data = []
        if url.endswith('/itens'):
            if offline:
                response.status_code = 503 if '/api/pncp/' in url else 404
            else:
                data = [{"numeroItem": 1, "descricao": "Ar condicionado"}]
        elif url.endswith('/compras/2026/41'):
            data = {"numeroControlePNCP": "00000000000191-1-000041/2026", "objetoCompra": "Ar condicionado"}
        response._content = json.dumps(data).encode()
        return response

    client.pncp_session.request = MagicMock(side_effect=request)
    with _database() as db:
        workspace, candidate = _workspace(db)
        workspace_id, candidate_id = workspace.id, candidate.id
        context = ExecutionContext.http(workspace_id)
        acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=clock)
        cases = CandidateDossierCases(procurement_acquisition=acquisition)
        failed = cases.candidate_details(db, context, workspace_id, candidate_id)
        assert failed.sections['items']['state'] == 'failed'
        assert failed.sections['items']['errors']
        assert failed.items == []
        assert len([url for url in calls if url.endswith('/itens')]) == 2
        assert waits == []
        clock.advance(timedelta(hours=6))
        offline = False
        restarted = CandidateDossierCases(procurement_acquisition=ProcurementAcquisition(
            PNCPMetadataTransport(client), clock=clock,
        ))
        recovered = restarted.candidate_details(db, context, workspace_id, candidate_id)
        assert recovered.sections['items']['state'] == 'fresh'
        assert recovered.items[0]['descricao'] == 'Ar condicionado'
        assert not recovered.sections['items'].get('errors')


def test_foreground_dossier_does_not_spend_background_retry_budget_on_outage():
    import json
    from app.candidate_dossier import CandidateDossierCases
    from app.workspace_core import ExecutionContext
    from tests.test_candidate_dossier import _database, _workspace

    calls = []
    client = PNCPClient(timeout=27, max_attempts=3, sleeper=lambda _seconds: None)

    def request(*, url, **kwargs):
        calls.append((url, kwargs.get("timeout")))
        if url.endswith("/compras/2026/41"):
            response = requests.Response()
            response.status_code = 200
            response._content = json.dumps({
                "numeroControlePNCP": "00000000000191-1-000041/2026",
                "objetoCompra": "Ar condicionado",
            }).encode()
            return response
        raise requests.Timeout("PNCP detail family unavailable")

    client.pncp_session.request = MagicMock(side_effect=request)
    with _database() as db:
        workspace, candidate = _workspace(db)
        context = ExecutionContext.http(workspace.id)
        cases = CandidateDossierCases(
            procurement_acquisition=ProcurementAcquisition(PNCPMetadataTransport(client))
        )
        detail = cases.candidate_details(db, context, workspace.id, candidate.id)

    assert detail.sections["items"]["state"] == "failed"
    remote_calls = [(url, timeout) for url, timeout in calls if not url.endswith("/compras/2026/41")]
    assert remote_calls
    assert max(timeout for _url, timeout in remote_calls) <= 5


@pytest.mark.parametrize(
    "execution_class",
    [ExecutionClass.ACTIVE_BACKGROUND, ExecutionClass.BACKGROUND],
)
def test_background_hydration_keeps_full_pncp_retry_budget(execution_class, sessions):
    calls = []
    waits = []
    client = PNCPClient(timeout=27, max_attempts=3, sleeper=waits.append)

    def request(*, url, **kwargs):
        calls.append((url, kwargs.get("timeout")))
        raise requests.Timeout("PNCP unavailable")

    client.pncp_session.request = MagicMock(side_effect=request)
    acquisition = ProcurementAcquisition(PNCPMetadataTransport(client))
    with sessions() as db:
        result = acquisition.hydrate(
            db,
            NCP,
            [ResourceKind.ATA_ENTITIES],
            execution_class=execution_class,
        ).get(ResourceKind.ATA_ENTITIES)

    assert result.state == ResourceState.FAILED
    assert len(calls) == 3
    assert all(timeout == 27 for _url, timeout in calls)
    assert waits == [0.5, 1.0]


@pytest.mark.parametrize('status', [200, 204, 404])
def test_contracts_reject_missing_advertised_page(status):
    client = PNCPClient(max_attempts=1)
    first = MagicMock(status_code=200)
    first.json.return_value = {'data': [{'numeroContrato': '1'}], 'totalPaginas': 2}
    missing = MagicMock(status_code=status)
    missing.json.return_value = []
    client._request_with_retry = MagicMock(side_effect=[first, missing])
    with pytest.raises(RuntimeError):
        client.buscar_contratos_por_compra_strict('00000000000191', 2026, 1)


def test_buffered_download_recovers_after_body_timeout():
    from unittest.mock import PropertyMock
    client = PNCPClient(max_attempts=1)
    broken = MagicMock(status_code=200)
    type(broken).content = PropertyMock(side_effect=requests.Timeout('body timeout'))
    healthy = MagicMock(status_code=200, content=b'%PDF-valid')
    client._request_with_retry = MagicMock(side_effect=[broken, healthy])
    assert client.baixar_arquivo(NCP, 1) == b'%PDF-valid'
    broken.close.assert_called_once()


def test_expired_empties_do_not_reenter_same_scheduler_drain(sessions):
    from tests.test_hydration_coordinator_170 import _candidate, FakeTransport
    from app.services.scheduler import HydrationCoordinator
    _candidate(sessions)
    _candidate(sessions, workspace_id='ws-other', ncp='ncp-other')
    clock = FakeClock()
    transport = FakeTransport()
    coordinator = HydrationCoordinator(
        procurement_acquisition=ProcurementAcquisition(transport, clock=clock),
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )
    coordinator.set_active_workspace_id('ws-170')
    # Drive the real scheduler seam with virtual elapsed time and a finite cap.
    for _ in range(12):
        with sessions() as db:
            work = coordinator._next_work_item(db)
        if work is None:
            break
        coordinator._execute_work_item(work)
        clock.advance(timedelta(minutes=6))
    else:
        pytest.fail('Empty TTL creates an endless drain')
    assert len(transport.calls) == 10
    coordinator.wake(reason='later_retry')
    assert coordinator.wait_for_idle(timeout=3)
    assert len(transport.calls) == 20


@pytest.mark.parametrize("kind", [ResourceKind.ITEMS, ResourceKind.METADATA])
def test_outage_then_fallback_404_is_failed_and_recovers_after_restart(sessions, kind):
    """An unavailable primary route must never create a successful empty cache."""
    import requests
    from app.procurement.transport import PNCPMetadataTransport

    client = PNCPClient(max_attempts=1)
    client._request_with_retry = MagicMock(side_effect=[
        requests.Timeout("PNCP unavailable"),
        MagicMock(status_code=404),
    ])
    acquisition = ProcurementAcquisition(PNCPMetadataTransport(client))
    with sessions() as db:
        failed = acquisition.hydrate(db, NCP, [kind]).get(kind)
    assert failed.state == ResourceState.FAILED
    assert failed.fetched_at is None
    assert failed.error

    payload = ([{"numeroItem": 1, "descricao": "Ar condicionado"}]
               if kind == ResourceKind.ITEMS else {"objetoCompra": "Ar condicionado"})
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    client._request_with_retry = MagicMock(return_value=response)
    restarted = ProcurementAcquisition(PNCPMetadataTransport(client))
    with sessions() as db:
        recovered = restarted.hydrate(db, NCP, [kind]).get(kind)
    assert recovered.state == ResourceState.FRESH
    assert recovered.data == payload
    client._request_with_retry.assert_called_once()
