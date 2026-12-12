from __future__ import annotations

import logging

from app.minimal_download_worker.config import DownloadWorkerConfig
from app.minimal_download_worker.db import DirectExportStore
from app.minimal_download_worker.pncp import MinimalExportPNCPClient, MinimalExportSource
from app.minimal_download_worker.runtime import MinimalDownloadWorkerRuntime
from app.minimal_download_worker.server import build_server


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    config = DownloadWorkerConfig.from_env()
    store = DirectExportStore(config.database_url)
    source = MinimalExportSource(MinimalExportPNCPClient(store))
    runtime = MinimalDownloadWorkerRuntime(
        store,
        source,
        storage_root=config.storage_root,
        limits=config.limits,
    )
    server = build_server(
        ("0.0.0.0", config.port),
        runtime=runtime,
        store=store,
        token=config.token,
        storage_root=config.storage_root,
    )
    runtime.accept_wake()
    logging.getLogger(__name__).info("minimal download worker listening on port %s", config.port)
    try:
        server.serve_forever(poll_interval=1.0)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
