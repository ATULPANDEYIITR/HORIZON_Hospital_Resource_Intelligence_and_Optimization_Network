import unittest

from horizon.metrics import MetricsRegistry


class MetricsRegistryTests(unittest.TestCase):
    def test_http_methods_and_status_codes_have_bounded_labels(self):
        registry = MetricsRegistry()
        registry.observe_request("GET", 200, 0.003)
        registry.observe_request("TRACE", 700, 0.02)

        rendered = registry.render({})
        self.assertIn('horizon_http_requests_total{method="GET",status="200"} 1', rendered)
        self.assertIn('horizon_http_requests_total{method="OTHER",status="500"} 1', rendered)
        self.assertIn(
            'horizon_http_request_duration_seconds_bucket{method="GET",le="0.005"} 1',
            rendered,
        )
        self.assertIn('horizon_http_request_duration_seconds_count{method="GET"} 1', rendered)

    def test_aggregate_resource_metrics_escape_label_values(self):
        registry = MetricsRegistry()
        rendered = registry.render({
            "hospital_count": 2,
            "open_demand_count": 3,
            "planning_run_count": 4,
            "audit_event_count": 5,
            "resources": [{
                "resource_type": 'oxygen"reserve',
                "unit": "cylinders\\bulk",
                "quantity": 40,
                "reserved": 5,
                "min_reserve": 10,
                "available": 25,
            }],
        })

        self.assertIn('horizon_hospitals_total 2', rendered)
        self.assertIn('horizon_open_demands_total 3', rendered)
        self.assertIn('horizon_planning_runs_total 4', rendered)
        self.assertIn('horizon_audit_events_total 5', rendered)
        self.assertIn(
            'horizon_resource_available_quantity{resource_type="oxygen\\"reserve",unit="cylinders\\\\bulk"} 25',
            rendered,
        )

    def test_empty_registry_renders_valid_empty_histogram_metadata(self):
        rendered = MetricsRegistry().render({})
        self.assertIn("# TYPE horizon_http_request_duration_seconds histogram", rendered)
        self.assertIn("horizon_resource_available_quantity", rendered)
        self.assertTrue(rendered.endswith("\n"))


if __name__ == "__main__":
    unittest.main()
