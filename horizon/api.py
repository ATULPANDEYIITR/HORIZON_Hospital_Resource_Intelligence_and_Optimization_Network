"""Small JSON API built only on the Python standard library."""

from __future__ import annotations

import hmac
import json
import logging
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ipaddress import ip_address
from urllib.parse import parse_qs, unquote, urlsplit
from typing import Any

from .domain import (
    ValidationError,
    close_demand_payload,
    demand_payload,
    hospital_payload,
    inventory_payload,
    resource_type,
    utc_now,
)
from .metrics import MetricsRegistry
from .planner import build_plan
from .store import ConflictError, NotFoundError, Store

LOGGER = logging.getLogger("horizon.api")
MAX_BODY_BYTES = 1_048_576


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key.")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON numbers are not supported.")


class _ThreadingServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def make_server(host: str, port: int, database_path: str, api_token: str | None = None) -> ThreadingHTTPServer:
    """Create an HTTP server. Non-loopback listeners require a bearer token."""
    if not _is_loopback(host) and not api_token:
        raise ValueError("HORIZON_API_TOKEN is required when binding to a non-loopback address.")
    if api_token is not None and (len(api_token) < 24 or any(ord(ch) < 33 for ch in api_token)):
        raise ValueError("HORIZON_API_TOKEN must contain at least 24 non-whitespace characters.")
    store = Store(database_path)
    metrics = MetricsRegistry()

    class HorizonHandler(BaseHTTPRequestHandler):
        server_version = "HORIZON/1.0"
        sys_version = ""

        def setup(self) -> None:
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, fmt: str, *args: Any) -> None:
            LOGGER.info("%s - %s", self.address_string(), fmt % args)

        def _send_json(self, status: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
            self._response_status = status
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            if extra_headers:
                for name, value in extra_headers.items():
                    self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

        def _error(self, status: int, message: str, headers: dict[str, str] | None = None) -> None:
            self._send_json(status, {"error": message}, headers)

        def _send_metrics(self) -> None:
            """Expose aggregate operational and bounded HTTP metrics in Prometheus format."""
            encoded = metrics.render(store.summary()).encode("utf-8")
            self._response_status = 200
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(encoded)

        def _send_static(self, filename: str, content_type: str) -> None:
            """Serve one explicitly allow-listed file from the bundled dashboard."""
            asset_path = Path(__file__).resolve().parent.parent / "web" / filename
            try:
                content = asset_path.read_bytes()
            except FileNotFoundError:
                self._error(404, "Dashboard asset not found.")
                return
            self._response_status = 200
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'",
            )
            self.end_headers()
            self.wfile.write(content)

        def _authorize(self, path: str) -> bool:
            if path in (
                "/healthz", "/readyz", "/", "/dashboard",
                "/assets/app.js", "/assets/styles.css",
            ) or api_token is None:
                return True
            supplied = self.headers.get("Authorization", "")
            expected = f"Bearer {api_token}"
            if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
                self._error(401, "Authentication required.", {"WWW-Authenticate": "Bearer"})
                return False
            return True

        def _idempotency_key(self) -> str | None:
            key = self.headers.get("Idempotency-Key")
            if key is None:
                return None
            if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key):
                raise ValidationError(
                    "Idempotency-Key must contain 8-128 letters, digits, dots, underscores, colons, or hyphens."
                )
            return key

        def _query_parameters(self, allowed: set[str]) -> dict[str, str]:
            try:
                parsed = parse_qs(
                    urlsplit(self.path).query, keep_blank_values=True, strict_parsing=True
                )
            except ValueError as exc:
                raise ValidationError("Invalid query string.") from exc
            if set(parsed) - allowed or any(len(values) != 1 for values in parsed.values()):
                raise ValidationError("Unknown or repeated query parameter.")
            return {key: values[0] for key, values in parsed.items()}

        def _pagination(self, allowed: set[str] | None = None) -> tuple[int, int, dict[str, str]]:
            parameters = self._query_parameters(allowed or {"limit", "offset"})
            try:
                limit = int(parameters.get("limit", "20"))
                offset = int(parameters.get("offset", "0"))
            except ValueError as exc:
                raise ValidationError("limit and offset must be integers.") from exc
            if not 1 <= limit <= 100:
                raise ValidationError("limit must be between 1 and 100.")
            if not 0 <= offset <= 1_000_000:
                raise ValidationError("offset must be between 0 and 1000000.")
            return limit, offset, parameters

        def _path_parts(self) -> list[str]:
            raw_path = urlsplit(self.path).path
            try:
                decoded = unquote(raw_path, errors="strict")
            except UnicodeDecodeError as exc:
                raise ValidationError("Invalid request path encoding.") from exc
            if "\\" in decoded or "\x00" in decoded:
                raise ValidationError("Invalid request path.")
            return [part for part in decoded.split("/") if part]

        def _read_json(self) -> dict[str, Any]:
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                raise ValidationError("Content-Type must be application/json.")
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                raise ValidationError("Content-Length is required.")
            try:
                length = int(raw_length)
            except ValueError as exc:
                raise ValidationError("Content-Length must be a valid integer.") from exc
            if length <= 0 or length > MAX_BODY_BYTES:
                raise ValidationError(f"Request body must be between 1 and {MAX_BODY_BYTES} bytes.")
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValidationError("Request body was incomplete.")
            try:
                payload = json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=_unique_object,
                    parse_constant=_reject_constant,
                )
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
                raise ValidationError("Request body must contain valid UTF-8 JSON.") from exc
            if not isinstance(payload, dict):
                raise ValidationError("The request body must be a JSON object.")
            return payload

        def _handle(self, method: str) -> None:
            started_at = time.perf_counter()
            self._response_status = None
            try:
                parts = self._path_parts()
                path = "/" + "/".join(parts)
                if not self._authorize(path):
                    return
                if method == "GET":
                    self._get(parts)
                elif method == "POST":
                    self._post(parts)
                elif method == "PUT":
                    self._put(parts)
                elif method == "PATCH":
                    self._patch(parts)
                else:
                    self._error(405, "Method not allowed.", {"Allow": "GET, POST, PUT, PATCH"})
            except ValidationError as exc:
                self._error(400, str(exc))
            except NotFoundError as exc:
                self._error(404, str(exc))
            except ConflictError as exc:
                self._error(409, str(exc))
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                LOGGER.exception("Unhandled API error")
                self._error(500, "Internal server error.")
            finally:
                if self._response_status is not None:
                    metrics.observe_request(
                        method, self._response_status, time.perf_counter() - started_at
                    )

        def _get(self, parts: list[str]) -> None:
            if parts in ([], ["dashboard"]):
                self._send_static("index.html", "text/html; charset=utf-8")
            elif parts == ["assets", "app.js"]:
                self._send_static("app.js", "application/javascript; charset=utf-8")
            elif parts == ["assets", "styles.css"]:
                self._send_static("styles.css", "text/css; charset=utf-8")
            elif parts == ["healthz"]:
                self._send_json(200, {"status": "ok", "service": "horizon"})
            elif parts == ["readyz"]:
                ready = store.is_ready()
                self._send_json(
                    200 if ready else 503,
                    {"status": "ready" if ready else "not_ready",
                     "database": "ok" if ready else "unavailable"},
                )
            elif parts == ["metrics"]:
                self._send_metrics()
            elif parts == ["api", "v1", "summary"]:
                self._send_json(200, store.summary())
            elif parts == ["api", "v1", "hospitals"]:
                self._send_json(200, {"hospitals": store.list_hospitals()})
            elif len(parts) == 4 and parts[:3] == ["api", "v1", "hospitals"]:
                self._send_json(200, store.get_hospital(parts[3]))
            elif len(parts) == 5 and parts[:3] == ["api", "v1", "hospitals"] and parts[4] == "inventory":
                self._send_json(200, {"inventory": store.inventory_for_hospital(parts[3])})
            elif parts == ["api", "v1", "inventory"]:
                self._send_json(200, {"inventory": store.list_inventory()})
            elif parts == ["api", "v1", "demands"]:
                self._send_json(200, {"demands": store.list_demands(include_closed=True)})
            elif parts == ["api", "v1", "planning-runs"]:
                limit, offset, _ = self._pagination()
                runs, has_more = store.list_planning_runs(limit, offset)
                self._send_json(200, {
                    "planning_runs": runs, "pagination": {
                        "limit": limit, "offset": offset, "has_more": has_more
                    }
                })
            elif len(parts) == 4 and parts[:3] == ["api", "v1", "planning-runs"]:
                self._query_parameters(set())
                self._send_json(200, store.get_planning_run(parts[3]))
            elif parts == ["api", "v1", "audit-events"]:
                limit, offset, parameters = self._pagination({"limit", "offset", "event_type"})
                event_type = parameters.get("event_type")
                if event_type is not None and not re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", event_type):
                    raise ValidationError("event_type has an invalid format.")
                events, has_more = store.list_audit_events(limit, offset, event_type)
                self._send_json(200, {
                    "events": events, "pagination": {
                        "limit": limit, "offset": offset, "has_more": has_more
                    }
                })
            else:
                self._error(404, "Endpoint not found.")

        def _post(self, parts: list[str]) -> None:
            if parts == ["api", "v1", "hospitals"]:
                record = store.create_hospital(
                    hospital_payload(self._read_json()), self._idempotency_key()
                )
                self._send_json(201, record)
            elif parts == ["api", "v1", "demands"]:
                record = store.create_demand(
                    demand_payload(self._read_json()), self._idempotency_key()
                )
                self._send_json(201, record)
            elif parts == ["api", "v1", "optimize"]:
                if self.headers.get("Content-Length", "0") not in ("0", ""):
                    raise ValidationError("The optimization endpoint does not accept a request body.")
                hospitals, inventory, demands = store.planning_snapshot()
                plan = store.save_planning_run(build_plan(hospitals, inventory, demands))
                self._send_json(200, plan)
            else:
                self._error(404, "Endpoint not found.")

        def _put(self, parts: list[str]) -> None:
            if len(parts) == 6 and parts[:3] == ["api", "v1", "hospitals"] and parts[4] == "inventory":
                hospital_id = parts[3]
                resource = resource_type(parts[5])
                item = inventory_payload(self._read_json())
                saved = store.upsert_inventory(hospital_id, resource, item, utc_now())
                self._send_json(200, saved)
            else:
                self._error(404, "Endpoint not found.")

        def _patch(self, parts: list[str]) -> None:
            if len(parts) == 4 and parts[:3] == ["api", "v1", "demands"]:
                close_demand_payload(self._read_json())
                self._send_json(200, store.close_demand(parts[3]))
            else:
                self._error(404, "Endpoint not found.")

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler interface
            self._handle("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._handle("PUT")

        def do_PATCH(self) -> None:  # noqa: N802
            self._handle("PATCH")

        def do_DELETE(self) -> None:  # noqa: N802
            self._handle("DELETE")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._handle("OPTIONS")

    try:
        server = _ThreadingServer((host, port), HorizonHandler)
    except Exception:
        store.close()
        raise
    server.horizon_store = store  # type: ignore[attr-defined]
    return server
