"""End-to-end local split-runtime validation against disposable PostgreSQL.

Run through Railway's Postgres environment injection while an SSH tunnel is
open, for example:

    railway run --service Postgres python benchmarks/runtime/local_split_integration.py --tunnel-port 12345

The harness creates a temporary database in the DEV PostgreSQL cluster, applies
real migrations, starts the API and minimal hydrator as independent processes,
uses a deterministic local PNCP stub, validates shared coordination, and drops
the temporary database on exit.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import uuid

import psutil
import psycopg
from psycopg import sql


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"


API_CHILD = r"""
import os
import sys
import main
import uvicorn
from app.hydration_gateway import wake_after_candidate_commit

@main.app.get('/__split_harness/modules')
def split_harness_modules():
    return {'embedded_scheduler_imported': 'app.services.scheduler' in sys.modules}

@main.app.post('/__split_harness/candidate-commit/{workspace_id}')
def split_harness_candidate_commit(workspace_id: str):
    wake_after_candidate_commit(workspace_id)
    return {'accepted': True}

uvicorn.run(
    main.app,
    host='127.0.0.1',
    port=int(os.environ['PORT']),
    log_level='warning',
    access_log=False,
)
"""


HYDRATOR_CHILD = r"""
import os
import app.minimal_hydrator.pncp_http as pncp_http

stub = os.environ['PNCP_STUB_URL'].rstrip('/')
pncp_http.CONSULTA_BASE_URL = stub + '/api/consulta/v1'
pncp_http.PNCP_BASE_URL = stub + '/api/pncp/v1'

from app.minimal_hydrator.db import DirectHydrationStore
from app.minimal_hydrator.runtime import MinimalHydrationRuntime
from app.minimal_hydrator.server import HydratorHTTPServer

store = DirectHydrationStore(
    os.environ['DATABASE_URL'],
    # SSH forwarding has much higher per-connection latency than Railway's
    # private network. Keep leases comfortably above that artifact so this
    # harness tests ownership semantics instead of tunnel jitter.
    executor_lease_seconds=120.0,
    resource_lease_seconds=120.0,
    poll_interval=0.1,
)
runtime = MinimalHydrationRuntime(store)
server = HydratorHTTPServer(
    ('127.0.0.1', int(os.environ['PORT'])),
    runtime,
    os.environ.get('HYDRATION_RUNTIME_TOKEN', ''),
)
runtime.reconcile_startup()
try:
    server.serve_forever(poll_interval=1.0)
finally:
    server.server_close()
"""


class PNCPStub:
    def __init__(self, delay: float = 0.18) -> None:
        self.delay = delay
        self._lock = threading.Lock()
        self.paths: list[str] = []

    def record(self, path: str) -> None:
        with self._lock:
            self.paths.append(path)

    @property
    def request_count(self) -> int:
        with self._lock:
            return len(self.paths)


def _handler_for(stub: PNCPStub):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *args) -> None:
            return None

        def do_GET(self) -> None:
            stub.record(self.path)
            time.sleep(stub.delay)
            path = self.path.split('?', 1)[0]
            if '/api/consulta/v1/orgaos/' in path and '/compras/' in path:
                payload = {
                    'objetoCompra': 'Codex split integration',
                    'valorTotalEstimado': 1234.5,
                    'valorTotalHomologado': 1200.0,
                    'sigiloso': False,
                }
            elif path.endswith('/itens'):
                payload = {'data': [{'numeroItem': 1, 'descricao': 'split item'}]}
            elif path.endswith('/arquivos'):
                payload = {'data': [{'sequencialDocumento': 1, 'titulo': 'edital.pdf'}]}
            elif path.endswith('/atas'):
                payload = {'data': [{'numeroAtaRegistroPreco': '1/2099', 'objeto': 'split'}]}
            elif '/contratos/contratacao/' in path:
                payload = {
                    'data': [{'numeroContrato': '1/2099', 'objeto': 'split'}],
                    'totalPaginas': 1,
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(payload).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _json_request(url: str, *, method: str = 'GET', payload=None, token: str = ''):
    body = None if payload is None else json.dumps(payload).encode('utf-8')
    headers = {'Content-Type': 'application/json'} if body is not None else {}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = Request(url, data=body, headers=headers, method=method)
    with urlopen(request, timeout=5) as response:
        return int(response.status), json.loads(response.read().decode('utf-8'))


def _wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, OSError, TimeoutError) as exc:
            last_error = exc
        time.sleep(0.1)
    raise RuntimeError(f'process did not become ready: {type(last_error).__name__}')


def _terminate(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _child_output(process: subprocess.Popen | None) -> str:
    if process is None:
        return ''
    stdout = process.stdout.read() if process.stdout else ''
    stderr = process.stderr.read() if process.stderr else ''
    return (stdout + '\n' + stderr).strip()


def _database_url(port: int, database: str) -> str:
    user = os.environ.get('PGUSER') or os.environ.get('POSTGRES_USER') or 'postgres'
    password = os.environ.get('PGPASSWORD') or os.environ.get('POSTGRES_PASSWORD')
    if not password:
        raise RuntimeError('Railway Postgres password is unavailable in the injected environment')
    return (
        f"postgresql://{quote(str(user), safe='')}:{quote(str(password), safe='')}"
        f"@127.0.0.1:{port}/{quote(database, safe='')}"
    )


def _create_database(admin_url: str, database: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)))


def _drop_database(admin_url: str, database: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(
            'SELECT pg_terminate_backend(pid) FROM pg_stat_activity '
            'WHERE datname = %s AND pid <> pg_backend_pid()',
            (database,),
        )
        conn.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(database)))


def _run_migrations(database_url: str) -> None:
    env = os.environ.copy()
    env['DATABASE_URL'] = database_url
    env['PYTHONPATH'] = str(BACKEND_ROOT)
    result = subprocess.run(
        [sys.executable, '-m', 'alembic', '-c', 'alembic.ini', 'upgrade', 'head'],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f'Alembic failed: {result.stderr[-2000:]}')


def _seed(database_url: str) -> tuple[str, int, str]:
    workspace_id = f'codex-split-{uuid.uuid4().hex[:12]}'
    ncp = '99999999999999-1-000001/2099'
    with psycopg.connect(database_url) as conn, conn.transaction():
        conn.execute(
            """
            INSERT INTO workspaces
                (id, descricao_necessidade, criterios_json, total_candidates,
                 status, tipo_busca, modo_operacao, created_at, updated_at)
            VALUES (%s, %s, '{}', 1, 'ready', 'editais', 'pesquisa_precos',
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (workspace_id, 'Codex split-runtime integration'),
        )
        candidate_id = conn.execute(
            """
            INSERT INTO workspace_candidates
                (workspace_id, numero_controle_pncp, title, description, es_rank,
                 tem_resultado, tipo_documento, sigiloso)
            VALUES (%s, %s, 'Split integration', 'isolated row', 1, TRUE, 'edital', FALSE)
            RETURNING id
            """,
            (workspace_id, ncp),
        ).fetchone()[0]
    return workspace_id, int(candidate_id), ncp


def _control(database_url: str) -> dict[str, object]:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            """
            SELECT requested_generation, observed_generation, lifecycle, session_id,
                   executor_owner, executor_token,
                   executor_lease_until > CURRENT_TIMESTAMP AS lease_active
            FROM hydration_runtime_control WHERE id = 1
            """
        ).fetchone()
    return {
        'requested_generation': int(row[0]),
        'observed_generation': int(row[1]),
        'lifecycle': row[2],
        'session_id': row[3],
        'executor_owner': row[4],
        'executor_token': int(row[5]),
        'lease_active': bool(row[6]),
    }


def _register_foreground(database_url: str, presence_id: str, seconds: float = 15.0) -> None:
    lock_key = 0x50524F43
    with psycopg.connect(database_url) as conn, conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(%s)', (lock_key,))
        conn.execute(
            """
            INSERT INTO procurement_foreground_presence
                (presence_id, owner_id, lease_until, updated_at)
            VALUES (%s, %s, CURRENT_TIMESTAMP + (%s * INTERVAL '1 second'), CURRENT_TIMESTAMP)
            """,
            (presence_id, 'split-harness', seconds),
        )


def _release_foreground(database_url: str, presence_id: str) -> None:
    with psycopg.connect(database_url) as conn, conn.transaction():
        conn.execute('DELETE FROM procurement_foreground_presence WHERE presence_id = %s', (presence_id,))


def _wait_idle(database_url: str, timeout: float = 20.0) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = _control(database_url)
        if (
            last['lifecycle'] in {'idle_complete', 'idle_deferred'}
            and last['requested_generation'] == last['observed_generation']
            and not last['lease_active']
        ):
            return last
        time.sleep(0.1)
    raise RuntimeError(f'hydrator did not become idle: {last}')


def _cache_state(database_url: str, ncp: str) -> tuple[int, list[str]]:
    with psycopg.connect(database_url) as conn:
        rows = conn.execute(
            """
            SELECT source_type, cache_state FROM cache_contratacoes
            WHERE numero_controle_pncp = %s ORDER BY source_type
            """,
            (ncp,),
        ).fetchall()
    return len(rows), [row[1] for row in rows]


def _sample_process(process: subprocess.Popen, duration: float, interval: float = 0.1):
    p = psutil.Process(process.pid)
    p.cpu_percent(None)
    deadline = time.monotonic() + duration
    rows = []
    while time.monotonic() < deadline and process.poll() is None:
        cpu = p.cpu_percent(interval=interval) / 100.0
        rows.append((p.memory_info().rss / 1024 / 1024, cpu))
    return rows


def run(tunnel_port: int) -> dict[str, object]:
    admin_database = os.environ.get('PGDATABASE') or os.environ.get('POSTGRES_DB') or 'railway'
    admin_url = _database_url(tunnel_port, admin_database)
    database = f'codexsplit_{uuid.uuid4().hex[:10]}'
    database_url = _database_url(tunnel_port, database)
    api_process = None
    hydrator_process = None
    stub_server = None
    stub_thread = None
    created = False

    try:
        _create_database(admin_url, database)
        created = True
        _run_migrations(database_url)
        workspace_id, _candidate_id, ncp = _seed(database_url)

        stub = PNCPStub()
        stub_port = _free_port()
        stub_server = ThreadingHTTPServer(('127.0.0.1', stub_port), _handler_for(stub))
        stub_thread = threading.Thread(target=stub_server.serve_forever, daemon=True)
        stub_thread.start()

        hydrator_port = _free_port()
        api_port = _free_port()
        token = uuid.uuid4().hex
        child_env = os.environ.copy()
        child_env['PYTHONPATH'] = str(BACKEND_ROOT)
        child_env['DATABASE_URL'] = database_url
        child_env['HYDRATION_RUNTIME_TOKEN'] = token
        child_env['LOG_LEVEL'] = 'WARNING'
        child_env.setdefault('OPENBLAS_NUM_THREADS', '1')
        child_env.setdefault('OMP_NUM_THREADS', '1')
        child_env.setdefault('NUMEXPR_NUM_THREADS', '1')

        hydrator_env = child_env.copy()
        hydrator_env['PORT'] = str(hydrator_port)
        hydrator_env['PNCP_STUB_URL'] = f'http://127.0.0.1:{stub_port}'
        hydrator_process = subprocess.Popen(
            [sys.executable, '-c', HYDRATOR_CHILD],
            cwd=BACKEND_ROOT,
            env=hydrator_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _wait_http(f'http://127.0.0.1:{hydrator_port}/health')

        with tempfile.TemporaryDirectory(prefix='codex-split-agy-', dir=REPO_ROOT) as agy_dir:
            api_env = child_env.copy()
            api_env['PORT'] = str(api_port)
            api_env['HYDRATION_RUNTIME_URL'] = f'http://127.0.0.1:{hydrator_port}'
            api_env['AGY_STORAGE_DIR'] = str(Path(agy_dir).resolve())
            api_env['E2E_TEST_MODE'] = '1'
            api_process = subprocess.Popen(
                [sys.executable, '-c', API_CHILD],
                cwd=BACKEND_ROOT,
                env=api_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            _wait_http(f'http://127.0.0.1:{api_port}/health')

            before_modules = _json_request(f'http://127.0.0.1:{api_port}/__split_harness/modules')[1]
            public_status_before = _json_request(
                f'http://127.0.0.1:{api_port}/api/hydration/status'
            )[1]
            _json_request(
                f'http://127.0.0.1:{api_port}/__split_harness/candidate-commit/{workspace_id}',
                method='POST',
                payload={},
            )
            _json_request(
                f'http://127.0.0.1:{api_port}/__split_harness/candidate-commit/{workspace_id}',
                method='POST',
                payload={},
            )

            dispatch_deadline = time.monotonic() + 35
            first_control = _control(database_url)
            while (
                (first_control['executor_token'] < 1 or first_control['lifecycle'] != 'draining')
                and time.monotonic() < dispatch_deadline
            ):
                time.sleep(0.1)
                first_control = _control(database_url)
            if first_control['executor_token'] < 1 or first_control['lifecycle'] != 'draining':
                raise AssertionError(f'async candidate dispatch did not start hydrator: {first_control}')

            duplicate_control = _control(database_url)
            after_modules = _json_request(f'http://127.0.0.1:{api_port}/__split_harness/modules')[1]

            if before_modules['embedded_scheduler_imported'] or after_modules['embedded_scheduler_imported']:
                raise AssertionError('embedded scheduler was imported in external hydration mode')
            if public_status_before['lifecycle_state'] != 'idle_complete':
                raise AssertionError(f'unexpected public status before wake: {public_status_before}')
            if duplicate_control['requested_generation'] != 2:
                raise AssertionError(f'candidate wake generations did not coalesce durably: {duplicate_control}')
            if duplicate_control['executor_token'] != first_control['executor_token']:
                raise AssertionError('duplicate wake changed executor fencing token')

            # The DEV SSH tunnel adds connection-setup latency that does not
            # exist between Railway services. accept_wake performs several
            # short PostgreSQL reads before the first PNCP request, so give the
            # integration harness enough time without changing production
            # dispatch semantics.
            deadline = time.monotonic() + 30
            while stub.request_count < 1 and time.monotonic() < deadline:
                time.sleep(0.02)
            if stub.request_count < 1:
                raise AssertionError('hydrator never reached PNCP stub')

            presence_id = f'split-{uuid.uuid4().hex}'
            _register_foreground(database_url, presence_id, seconds=15.0)
            count_at_preempt = stub.request_count
            time.sleep(1.0)
            count_while_preempted = stub.request_count
            _release_foreground(database_url, presence_id)
            if count_while_preempted != count_at_preempt:
                raise AssertionError('background admitted a new PNCP request while foreground was active')

            if _control(database_url)['lifecycle'] != 'draining':
                raise AssertionError('hydrator finished before API process-stop validation')
            _terminate(api_process)
            api_process = None

            drain_samples = []
            drain_deadline = time.monotonic() + 600.0
            while True:
                drain_samples.extend(_sample_process(hydrator_process, 0.5, interval=0.25))
                control = _control(database_url)
                if (
                    control['lifecycle'] in {'idle_complete', 'idle_deferred'}
                    and control['requested_generation'] == control['observed_generation']
                    and not control['lease_active']
                ):
                    final_control = control
                    break
                if time.monotonic() >= drain_deadline:
                    raise RuntimeError(
                        f'split hydrator did not finish within measurement window: {control}'
                    )

            cache_rows, cache_states = _cache_state(database_url, ncp)
            if cache_rows != 5 or any(state != 'success' for state in cache_states):
                raise AssertionError(f'incomplete cache after split drain: {cache_rows}, {cache_states}')
            if final_control['lifecycle'] != 'idle_complete':
                raise AssertionError(f'unexpected final lifecycle: {final_control}')

            idle_samples = _sample_process(hydrator_process, 3.0, interval=0.25)
            if not idle_samples:
                raise AssertionError('hydrator exited instead of remaining idle/sleep-eligible')

        rss_values = [row[0] for row in drain_samples]
        cpu_values = [row[1] for row in drain_samples]
        idle_cpu = [row[1] for row in idle_samples]
        idle_rss = [row[0] for row in idle_samples]
        return {
            'public_status_before': public_status_before,
            'candidate_wake_generations': duplicate_control['requested_generation'],
            'single_executor_token': first_control['executor_token'],
            'foreground_preemption': {
                'requests_before': count_at_preempt,
                'requests_during': count_while_preempted,
            },
            'api_stopped_while_draining': True,
            'final_lifecycle': final_control['lifecycle'],
            'cache_rows': cache_rows,
            'pncp_requests': stub.request_count,
            'hydrator_drain_rss_max_mib': round(max(rss_values), 2),
            'hydrator_drain_rss_avg_mib': round(sum(rss_values) / len(rss_values), 2),
            'hydrator_drain_cpu_avg_vcpu': round(sum(cpu_values) / len(cpu_values), 5),
            'hydrator_drain_cpu_max_vcpu': round(max(cpu_values), 5),
            'hydrator_idle_rss_avg_mib': round(sum(idle_rss) / len(idle_rss), 2),
            'hydrator_idle_cpu_avg_vcpu': round(sum(idle_cpu) / len(idle_cpu), 6),
            'hydrator_idle_cpu_max_vcpu': round(max(idle_cpu), 6),
            'embedded_scheduler_imported': False,
            'disposable_database': 'created_migrated_and_dropped',
        }
    except Exception as exc:
        api_output = _child_output(api_process) if api_process and api_process.poll() is not None else ''
        hydrator_output = (
            _child_output(hydrator_process)
            if hydrator_process and hydrator_process.poll() is not None
            else ''
        )
        if api_output or hydrator_output:
            raise RuntimeError(
                f'{exc}\nAPI child output:\n{api_output}\nHydrator child output:\n{hydrator_output}'
            ) from exc
        raise
    finally:
        _terminate(api_process)
        _terminate(hydrator_process)
        if stub_server is not None:
            stub_server.shutdown()
            stub_server.server_close()
        if stub_thread is not None:
            stub_thread.join(timeout=2)
        if created:
            _drop_database(admin_url, database)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--tunnel-port', type=int, required=True)
    args = parser.parse_args()
    result = run(args.tunnel_port)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
