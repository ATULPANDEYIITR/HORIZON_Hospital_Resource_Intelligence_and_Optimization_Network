import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from horizon.api import make_server


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.server = make_server("127.0.0.1", 0, str(Path(self.temporary_directory.name) / "api.db"))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.horizon_store.close()
        self.thread.join(timeout=2)
        self.temporary_directory.cleanup()

    def request(self, method, path, payload=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        body = None if payload is None else json.dumps(payload)
        request_headers = dict(headers or {})
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        raw = response.read()
        parsed = json.loads(raw) if raw else None
        result = (response.status, parsed, dict(response.getheaders()))
        connection.close()
        return result

    def test_health_and_security_headers(self):
        status, payload, headers = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cache-Control"], "no-store")
        ready_status, ready_payload, _ = self.request("GET", "/readyz")
        self.assertEqual(ready_status, 200)
        self.assertEqual(ready_payload, {"status": "ready", "database": "ok"})

    def test_hospital_inventory_demand_and_dry_run(self):
        status, hospital, _ = self.request("POST", "/api/v1/hospitals", {
            "code": "NORTH", "name": "North Hospital", "region": "North"
        })
        self.assertEqual(status, 201)
        status, donor, _ = self.request("POST", "/api/v1/hospitals", {
            "code": "SOUTH", "name": "South Hospital", "region": "South"
        })
        self.assertEqual(status, 201)
        status, inventory, _ = self.request(
            "PUT", f"/api/v1/hospitals/{donor['id']}/inventory/icu_bed",
            {"quantity": 10, "reserved": 1, "min_reserve": 2, "unit": "beds"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(inventory["quantity"], 10)
        status, demand, _ = self.request("POST", "/api/v1/demands", {
            "hospital_id": hospital["id"], "resource_type": "icu_bed", "quantity": 8,
            "priority": 5, "unit": "beds"
        })
        self.assertEqual(status, 201)
        status, plan, _ = self.request("POST", "/api/v1/optimize")
        self.assertEqual(status, 200)
        self.assertTrue(plan["is_dry_run"])
        self.assertEqual(plan["allocations"][0]["quantity"], 7)
        self.assertEqual(plan["demands"][0]["unfilled_quantity"], 1)
        self.assertTrue(plan["run_id"])
        status, run_record, _ = self.request("GET", f"/api/v1/planning-runs/{plan['run_id']}")
        self.assertEqual(status, 200)
        self.assertEqual(run_record["plan"]["run_id"], plan["run_id"])
        status, run_list, _ = self.request("GET", "/api/v1/planning-runs?limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(run_list["planning_runs"]), 1)
        status, audit, _ = self.request("GET", "/api/v1/audit-events?limit=100")
        self.assertEqual(status, 200)
        event_types = [event["event_type"] for event in audit["events"]]
        self.assertIn("inventory.upserted", event_types)
        self.assertIn("demand.created", event_types)
        self.assertIn("planning.generated", event_types)
        status, filtered, _ = self.request(
            "GET", "/api/v1/audit-events?event_type=planning.generated&limit=10"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(filtered["events"]), 1)
        status, after, _ = self.request("GET", f"/api/v1/hospitals/{donor['id']}/inventory")
        self.assertEqual(status, 200)
        self.assertEqual(after["inventory"][0]["quantity"], 10)
        self.assertEqual(after["inventory"][0]["min_reserve"], 2)

    def test_prometheus_metrics_export_aggregate_state_and_http_metrics(self):
        self.request("GET", "/healthz")
        status, hospital, _ = self.request("POST", "/api/v1/hospitals", {
            "code": "METRICS-01", "name": "Metrics Hospital", "region": "Central"
        })
        self.assertEqual(status, 201)
        status, _, _ = self.request(
            "PUT", f"/api/v1/hospitals/{hospital['id']}/inventory/oxygen",
            {"quantity": 40, "reserved": 5, "min_reserve": 10, "unit": "cylinders"}
        )
        self.assertEqual(status, 200)

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("GET", "/metrics")
        response = connection.getresponse()
        body = response.read().decode("utf-8")
        headers = dict(response.getheaders())
        connection.close()

        self.assertEqual(response.status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/plain; version=0.0.4"))
        self.assertIn('horizon_hospitals_total 1', body)
        self.assertIn(
            'horizon_resource_available_quantity{resource_type="oxygen",unit="cylinders"} 25',
            body,
        )
        self.assertIn('horizon_http_requests_total{method="GET",status="200"} 1', body)
        self.assertIn('horizon_http_requests_total{method="POST",status="201"} 1', body)
        self.assertIn('horizon_http_requests_total{method="PUT",status="200"} 1', body)
        self.assertNotIn("hospital_name", body)
        self.assertNotIn("Metrics Hospital", body)

    def test_duplicate_json_keys_are_rejected(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request(
            "POST",
            "/api/v1/hospitals",
            body='{"code":"A1","code":"B1","name":"Test","region":"West"}',
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        self.assertEqual(response.status, 400)
        self.assertIn("valid UTF-8 JSON", payload["error"])

    def test_idempotency_replays_hospital_and_demand_creates(self):
        hospital_payload = {"code": "IDEM-01", "name": "Idempotency Hospital", "region": "Central"}
        hospital_headers = {"Idempotency-Key": "hospital-create-0001"}
        first_status, first, _ = self.request("POST", "/api/v1/hospitals", hospital_payload, hospital_headers)
        replay_status, replay, _ = self.request("POST", "/api/v1/hospitals", hospital_payload, hospital_headers)
        self.assertEqual(first_status, 201)
        self.assertEqual(replay_status, 201)
        self.assertEqual(first["id"], replay["id"])

        demand_payload = {
            "hospital_id": first["id"], "resource_type": "oxygen",
            "quantity": 5, "priority": 4, "unit": "cylinders"
        }
        demand_headers = {"Idempotency-Key": "demand-create-0001"}
        status, demand, _ = self.request("POST", "/api/v1/demands", demand_payload, demand_headers)
        replay_status, replayed, _ = self.request("POST", "/api/v1/demands", demand_payload, demand_headers)
        self.assertEqual(status, 201)
        self.assertEqual(replay_status, 201)
        self.assertEqual(demand["id"], replayed["id"])

        conflict_status, conflict, _ = self.request(
            "POST", "/api/v1/demands", dict(demand_payload, quantity=6), demand_headers
        )
        self.assertEqual(conflict_status, 409)
        self.assertIn("Idempotency-Key", conflict["error"])

    def test_idempotency_key_format_is_validated(self):
        status, payload, _ = self.request(
            "POST", "/api/v1/hospitals",
            {"code": "BAD-KEY", "name": "Bad Key Hospital", "region": "West"},
            {"Idempotency-Key": "short"},
        )
        self.assertEqual(status, 400)
        self.assertIn("Idempotency-Key", payload["error"])

    def test_history_pagination_is_bounded(self):
        status, payload, _ = self.request("GET", "/api/v1/planning-runs?limit=101")
        self.assertEqual(status, 400)
        self.assertIn("limit", payload["error"])
        status, payload, _ = self.request("GET", "/api/v1/audit-events?unexpected=1")
        self.assertEqual(status, 400)
        self.assertIn("query parameter", payload["error"])

    def test_unknown_route_returns_json_404(self):
        status, payload, _ = self.request("GET", "/missing")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "Endpoint not found.")


class ApiSecurityTests(unittest.TestCase):
    def test_non_loopback_listener_requires_token(self):
        with self.assertRaises(ValueError):
            make_server("0.0.0.0", 0, ":memory:")

    def test_token_is_required_when_configured(self):
        server = make_server("127.0.0.1", 0, ":memory:", "a" * 32)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/api/v1/summary")
            response = connection.getresponse()
            payload = json.loads(response.read())
            connection.close()
            self.assertEqual(response.status, 401)
            self.assertEqual(payload["error"], "Authentication required.")

            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/api/v1/summary", headers={"Authorization": "Bearer " + "a" * 32})
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
            connection.close()

            # The static dashboard is public so a user can enter the token;
            # data-bearing API endpoints remain protected.
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/")
            response = connection.getresponse()
            page = response.read().decode("utf-8")
            connection.close()
            self.assertEqual(response.status, 200)
            self.assertIn("HORIZON | Hospital Resource Intelligence", page)

            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/assets/app.js")
            response = connection.getresponse()
            script = response.read().decode("utf-8")
            connection.close()
            self.assertEqual(response.status, 200)
            self.assertIn("use strict", script)

            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/metrics")
            response = connection.getresponse()
            response.read()
            connection.close()
            self.assertEqual(response.status, 401)

            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request(
                "GET", "/metrics",
                headers={"Authorization": "Bearer " + "a" * 32},
            )
            response = connection.getresponse()
            metrics_body = response.read().decode("utf-8")
            connection.close()
            self.assertEqual(response.status, 200)
            self.assertIn("# TYPE horizon_http_requests_total counter", metrics_body)
        finally:
            server.shutdown()
            server.server_close()
            server.horizon_store.close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
