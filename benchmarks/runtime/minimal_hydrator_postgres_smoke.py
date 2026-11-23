"""Real-PostgreSQL smoke test for the standalone hydrator data path.

The harness creates one isolated workspace/candidate, exercises the minimal
runtime with a deterministic in-memory PNCP client, verifies cache/projection
state, and removes every test row before exiting.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from urllib.parse import quote

import psycopg


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.minimal_hydrator.db import ControlSnapshot, DirectHydrationStore  # noqa: E402
from app.minimal_hydrator.runtime import ALL_RESOURCES, MinimalHydrationRuntime  # noqa: E402
from app.procurement.cache_codec import versioned_source_type  # noqa: E402


class DeterministicClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, _numero_controle_pncp: str, kind: str):
        self.calls.append(kind)
        return {
            "metadata": {
                "objetoCompra": "Codex hydrator smoke",
                "valorTotalEstimado": 1234.5,
                "valorTotalHomologado": 1200.0,
                "sigiloso": False,
            },
            "items": [{"numeroItem": 1, "descricao": "smoke item"}],
            "contratacao_files": [{"sequencialDocumento": 1, "titulo": "edital.pdf"}],
            "ata_entities": [{"numeroAtaRegistroPreco": "1/2099", "objeto": "smoke"}],
            "contrato_entities": [{"numeroContrato": "1/2099", "objeto": "smoke"}],
        }[kind]


def _snapshot(workspace_id: str) -> ControlSnapshot:
    return ControlSnapshot(
        requested_generation=1,
        observed_generation=0,
        priority_generation=1,
        lifecycle="draining",
        session_id="smoke",
        active_workspace_id=workspace_id,
        focused_workspace_id=None,
        focused_candidate_id=None,
        executor_owner=None,
        executor_token=0,
        executor_lease_active=False,
    )


def run(database_url: str) -> dict[str, object]:
    suffix = uuid.uuid4().hex[:12]
    workspace_id = f"codex-hydrator-smoke-{suffix}"
    ncp = f"99999999999999-1-{int(suffix[:6], 16) % 999999:06d}/2099"
    store = DirectHydrationStore(database_url, owner_id=f"smoke-{suffix}", poll_interval=0.01)
    client = DeterministicClient()
    runtime = MinimalHydrationRuntime(store, client, sleep_fn=lambda _seconds: None)

    candidate_id = None
    try:
        with psycopg.connect(store.database_url) as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO workspaces
                    (id, descricao_necessidade, criterios_json, total_candidates,
                     status, tipo_busca, modo_operacao, created_at, updated_at)
                VALUES (%s, %s, '{}', 1, 'ready', 'editais', 'pesquisa_precos',
                        CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """,
                (workspace_id, "Codex minimal hydrator PostgreSQL smoke"),
            )
            candidate_id = conn.execute(
                """
                INSERT INTO workspace_candidates
                    (workspace_id, numero_controle_pncp, title, description, es_rank,
                     tem_resultado, tipo_documento, sigiloso)
                VALUES (%s, %s, 'Hydrator smoke', 'isolated test row', 1, TRUE, 'edital', FALSE)
                RETURNING id
                """,
                (workspace_id, ncp),
            ).fetchone()[0]

        control = _snapshot(workspace_id)
        executed: list[tuple[str, tuple[str, ...]]] = []
        for _ in range(12):
            work = runtime._next_work(control)
            if work is None or work.workspace_id != workspace_id:
                break
            executed.append((work.track, work.resources))
            runtime._execute_work(work, control)

        states = store.read_state_batch([ncp], ALL_RESOURCES)
        missing = [
            kind
            for kind in ALL_RESOURCES
            if states.get((ncp, kind)) is None
            or states[(ncp, kind)].state != "success"
        ]
        if missing:
            raise AssertionError(f"resources not hydrated successfully: {missing}")

        with psycopg.connect(store.database_url) as conn:
            cache_rows = conn.execute(
                """
                SELECT source_type, cache_state
                FROM cache_contratacoes
                WHERE numero_controle_pncp = %s
                ORDER BY source_type
                """,
                (ncp,),
            ).fetchall()
            projection = conn.execute(
                """
                SELECT metadata_json, arquivos_json, valor_estimado,
                       valor_homologado, sigiloso
                FROM workspace_candidates WHERE id = %s
                """,
                (candidate_id,),
            ).fetchone()

        expected_sources = sorted(versioned_source_type(kind) for kind in ALL_RESOURCES)
        actual_sources = sorted(row[0] for row in cache_rows)
        if actual_sources != expected_sources:
            raise AssertionError(f"unexpected cache sources: {actual_sources}")
        if any(row[1] != "success" for row in cache_rows):
            raise AssertionError(f"unexpected cache states: {cache_rows}")
        metadata = json.loads(projection[0])
        files = json.loads(projection[1])
        if metadata.get("objetoCompra") != "Codex hydrator smoke":
            raise AssertionError("metadata projection mismatch")
        if files != [{"sequencialDocumento": 1, "titulo": "edital.pdf"}]:
            raise AssertionError("file projection mismatch")
        if float(projection[2]) != 1234.5 or float(projection[3]) != 1200.0:
            raise AssertionError("value projection mismatch")
        if projection[4] is not False:
            raise AssertionError("sigiloso projection mismatch")

        return {
            "workspace_id": workspace_id,
            "candidate_id": candidate_id,
            "resources": list(client.calls),
            "work_units": executed,
            "cache_rows": len(cache_rows),
            "projection_ok": True,
        }
    finally:
        with psycopg.connect(store.database_url) as conn, conn.transaction():
            conn.execute("DELETE FROM cache_contratacoes WHERE numero_controle_pncp = %s", (ncp,))
            conn.execute(
                "DELETE FROM procurement_resource_claims WHERE owner_id = %s",
                (store.owner_id,),
            )
            conn.execute("DELETE FROM workspace_candidates WHERE workspace_id = %s", (workspace_id,))
            conn.execute("DELETE FROM workspaces WHERE id = %s", (workspace_id,))


def main() -> None:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--database-url")
    source.add_argument("--railway-vars-json")
    parser.add_argument("--tunnel-port", type=int)
    args = parser.parse_args()
    database_url = args.database_url
    if args.railway_vars_json:
        if not args.tunnel_port:
            parser.error("--tunnel-port is required with --railway-vars-json")
        values = json.loads(Path(args.railway_vars_json).read_text(encoding="utf-8"))
        password = values.get("PGPASSWORD") or values.get("POSTGRES_PASSWORD")
        user = values.get("PGUSER") or values.get("POSTGRES_USER") or "postgres"
        database = values.get("PGDATABASE") or values.get("POSTGRES_DB") or "railway"
        if not password:
            parser.error("Railway vars JSON does not contain a PostgreSQL password")
        database_url = (
            f"postgresql://{quote(str(user), safe='')}:{quote(str(password), safe='')}"
            f"@127.0.0.1:{args.tunnel_port}/{quote(str(database), safe='')}"
        )
    result = run(database_url)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
