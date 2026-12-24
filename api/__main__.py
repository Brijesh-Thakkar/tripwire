"""Starts the API: python -m api"""

import os
import sys

import uvicorn

from api.build import build
from api.log import say, set_up_logs
from api.settings import StartError, deployment_from, load_live_config, load_secrets
from engine.features.registry import load_registry


def main() -> int:
    set_up_logs()
    try:
        where = deployment_from(os.environ)
        app, _ = build(where, load_secrets(where.secrets), load_live_config(), load_registry())
    except StartError as problem:
        print(f"The API does not start: {problem}", file=sys.stderr)
        return 1
    say("starting", decisions=where.decisions, clock=where.clock)
    uvicorn.run(
        app,
        host=where.host,
        port=where.port,
        loop="uvloop",
        http="httptools",
        ws="none",
        log_config=None,
        access_log=False,
        server_header=False,
        proxy_headers=False,
        backlog=512,
        limit_concurrency=1_000,  # connections. The number of decisions at once is in live.toml
        timeout_keep_alive=30,
        timeout_graceful_shutdown=5,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
