"""Run the HORIZON hospital resource planning API."""

from __future__ import annotations

import logging
import os
import sys
from horizon.api import make_server


def _port_from_environment() -> int:
    raw = os.environ.get("HORIZON_PORT", "8000")
    try:
        port = int(raw)
    except ValueError as exc:
        raise ValueError("HORIZON_PORT must be an integer between 1 and 65535.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("HORIZON_PORT must be an integer between 1 and 65535.")
    return port


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("HORIZON_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    host = os.environ.get("HORIZON_HOST", "127.0.0.1").strip()
    database_path = os.environ.get("HORIZON_DB_PATH", "./data/horizon.db").strip()
    api_token = os.environ.get("HORIZON_API_TOKEN") or None
    if not host or not database_path:
        print("HORIZON_HOST and HORIZON_DB_PATH must not be empty.", file=sys.stderr)
        return 2
    try:
        server = make_server(host, _port_from_environment(), database_path, api_token)
    except (ValueError, OSError) as exc:
        print(f"Unable to start HORIZON: {exc}", file=sys.stderr)
        return 2
    print(f"HORIZON API listening on http://{host}:{server.server_port}")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nShutting down HORIZON.")
    finally:
        server.shutdown()
        server.server_close()
        server.horizon_store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
