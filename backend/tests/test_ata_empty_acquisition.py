"""HTTP 204 atas through real acquisition, persistence and Documents projection."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
import requests

from app.candidate_dossier import CandidateDossierCases
from app.integrations.pncp import PNCPClient
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ResourceKind,
    ResourceRef,
    ResourceState,
)
from app.procurement.cache_store import SQLAlchemyProcurementCacheStore
from app.procurement.transport import PNCPMetadataTransport
from app.workspace_core import ExecutionContext
from tests.test_candidate_dossier import _database, _workspace


NOW = datetime(2026, 10, 17, 12, tzinfo=timezone.utc)


def _fake_pncp(ncp, *, ata_status=204, ata_payload=None, contracts_error=False):
    client = PNCPClient(max_attempts=1)

    def request(method, url, **_kwargs):
        assert method == 'GET'
        response = MagicMock(status_code=200)
        if url.endswith('/atas'):
            response.status_code = ata_status
            response.json.return_value = ata_payload
            if ata_status in (204, 404):
                response.json.side_effect = AssertionError('empty HTTP response has no JSON')
        elif '/contratos/contratacao/' in url:
            if contracts_error:
                raise requests.exceptions.Timeout('fake PNCP timeout')
            response.json.return_value = []
        elif url.endswith('/arquivos'):
            response.json.return_value = [
                {'sequencialDocumento': 7, 'titulo': 'edital.pdf', 'tipoDocumentoId': 2}
            ]
        elif url.endswith('/itens'):
            response.json.return_value = []
        elif url.endswith('/compras/2026/41'):
            response.json.return_value = {'numeroControlePNCP': ncp, 'objetoCompra': 'Notebooks'}
        else:
            raise AssertionError(f'Unexpected PNCP request: {url}')
        if response.status_code >= 500:
            response.raise_for_status.side_effect = requests.exceptions.HTTPError(response=response)
        return response

    client.pncp_session.request = MagicMock(side_effect=request)
    client.search_session.request = MagicMock(side_effect=AssertionError('unexpected search request'))
    return client


@pytest.mark.parametrize('ata_status', [204, 404])
@pytest.mark.parametrize('prior_state', [None, 'failed', 'stale'])
def test_documents_retries_persisted_ata_error_and_caches_authoritative_empty(ata_status, prior_state):
    with _database() as db:
        workspace, candidate = _workspace(db)
        ncp, workspace_id, candidate_id = candidate.numero_controle_pncp, workspace.id, candidate.id
        db.rollback()
        ref = ResourceRef(ResourceKind.ATA_ENTITIES)
        store = SQLAlchemyProcurementCacheStore.from_session(db)
        if prior_state:
            if prior_state == 'stale':
                store.write_success(
                    ncp, ref, [{'numeroControlePNCP': f'{ncp}-000001'}],
                    attempted_at=NOW - timedelta(days=91),
                    fetched_at=NOW - timedelta(days=91),
                )
            store.write_failure(ncp, ref, attempted_at=NOW - timedelta(hours=1),
                                error='PNCP atas retornou HTTP 204')

        client = _fake_pncp(ncp, ata_status=ata_status)
        acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=lambda: NOW)
        if prior_state:
            # A local status read truthfully retains the old runtime failure until retry.
            previous = acquisition.local_state(db, ncp, [ref]).get(ref)
            assert previous.state.value == prior_state
            assert previous.error == 'PNCP atas retornou HTTP 204'
            client.pncp_session.request.assert_not_called()

        cases = CandidateDossierCases(procurement_acquisition=acquisition)
        context = ExecutionContext.http(workspace_id)
        detail = cases.candidate_details(db, context, workspace_id, candidate_id)
        assert detail.atas == []
        assert [item['id'] for item in detail.arquivos] == ['compra__7']
        assert detail.sections['atas']['state'] == 'empty'
        assert detail.sections['files']['state'] == 'fresh'
        assert not detail.sections['files'].get('errors')
        assert 'PNCP atas retornou HTTP 204' not in str(detail.to_dict())

        focus = cases.focus_packet(db, context, workspace_id, candidate_id)
        assert focus.sections['atas']['state'] == 'empty'
        assert focus.sections['files']['state'] == 'fresh'
        assert not focus.sections['files'].get('errors')
        calls = list(client.pncp_session.request.call_args_list)
        assert sum(call.kwargs['url'].endswith('/atas') for call in calls) == 1
        assert not any('/atas/' in call.kwargs['url'] for call in calls)

        # A fresh acquisition instance must read the successful empty result after restart.
        restarted = ProcurementAcquisition(PNCPMetadataTransport(client), clock=lambda: NOW)
        for snapshot in (
            restarted.local_state(db, ncp, [ref]),
            restarted.read_cached_batch(db, [ncp], [ref])[ncp],
            restarted.hydrate(db, ncp, [ref], execution_class=ExecutionClass.BACKGROUND),
        ):
            result = snapshot.get(ref)
            assert result.state == ResourceState.EMPTY
            assert result.data == []
            assert result.error is None
        record = store.read(ncp, ref)
        assert record.state.value == 'success'
        assert record.error is None
        assert client.pncp_session.request.call_args_list == calls


@pytest.mark.parametrize('failure', ['http_403', 'http_500', 'malformed_200', 'contracts_timeout'])
def test_documents_preserves_real_partial_failures_with_empty_atas(failure):
    with _database() as db:
        workspace, candidate = _workspace(db)
        client = _fake_pncp(
            candidate.numero_controle_pncp,
            ata_status={'http_403': 403, 'http_500': 500, 'malformed_200': 200}.get(failure, 204),
            ata_payload={'unexpected': 'shape'},
            contracts_error=failure == 'contracts_timeout',
        )
        acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=lambda: NOW)
        detail = CandidateDossierCases(procurement_acquisition=acquisition).candidate_details(
            db, ExecutionContext.http(workspace.id), workspace.id, candidate.id,
        )
        assert [item['id'] for item in detail.arquivos] == ['compra__7']
        assert detail.sections['files']['state'] == 'partial'
        assert detail.sections['files']['errors']
        failed_kind = ResourceKind.CONTRATO_ENTITIES if failure == 'contracts_timeout' else ResourceKind.ATA_ENTITIES
        result = acquisition.local_state(db, candidate.numero_controle_pncp, [failed_kind]).get(failed_kind)
        assert result.state == ResourceState.FAILED
        assert result.error
        if failure == 'contracts_timeout':
            assert detail.sections['atas']['state'] == 'empty'
        elif failure == 'http_403':
            assert 'PNCP atas retornou HTTP 403' in detail.sections['files']['errors']
        elif failure == 'http_500':
            assert 'Falha de transporte PNCP' in detail.sections['files']['errors']
        else:
            assert any('coleção ausente' in error for error in detail.sections['files']['errors'])


def test_old_runtime_204_failure_is_projected_until_natural_detail_retry(monkeypatch):
    with _database() as db:
        workspace, candidate = _workspace(db)
        ncp, workspace_id, candidate_id = candidate.numero_controle_pncp, workspace.id, candidate.id
        client = _fake_pncp(ncp)
        strict_fetch = client.buscar_atas_por_compra_strict

        def old_runtime_fetch(*args):
            strict_fetch(*args)
            raise RuntimeError('PNCP atas retornou HTTP 204')

        acquisition = ProcurementAcquisition(PNCPMetadataTransport(client), clock=lambda: NOW)
        context = ExecutionContext.http(workspace_id)
        with monkeypatch.context() as old_runtime:
            old_runtime.setattr(client, 'buscar_atas_por_compra_strict', old_runtime_fetch)
            detail = CandidateDossierCases(procurement_acquisition=acquisition).candidate_details(
                db, context, workspace_id, candidate_id,
            )
        assert detail.sections['files']['state'] == 'partial'
        assert detail.sections['files']['errors'] == ['PNCP atas retornou HTTP 204']

        # Replacing the process/code does not rewrite previously persisted failures.
        restarted = ProcurementAcquisition(PNCPMetadataTransport(client), clock=lambda: NOW)
        previous = restarted.local_state(db, ncp, [ResourceKind.ATA_ENTITIES]).get(ResourceKind.ATA_ENTITIES)
        assert previous.state == ResourceState.FAILED
        assert previous.error == 'PNCP atas retornou HTTP 204'
        refreshed = CandidateDossierCases(procurement_acquisition=restarted).candidate_details(
            db, context, workspace_id, candidate_id,
        )
        assert refreshed.sections['atas']['state'] == 'empty'
        assert refreshed.sections['files']['state'] == 'fresh'
        assert not refreshed.sections['files'].get('errors')
