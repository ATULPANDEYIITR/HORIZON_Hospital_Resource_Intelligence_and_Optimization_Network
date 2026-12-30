"""Bounded, dependency-free Prometheus metrics for HORIZON."""

from __future__ import annotations

from collections import Counter
from threading import Lock
from typing import Any


_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"})
_DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape_label(value: Any) -> str:
    """Escape a label value according to the Prometheus text exposition format."""
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


class MetricsRegistry:
    """Thread-safe request counters and bounded latency histogram."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: Counter[tuple[str, int]] = Counter()
        self._duration_counts: Counter[tuple[str, float]] = Counter()
        self._duration_totals: Counter[str] = Counter()
        self._duration_sums: Counter[str] = Counter()

    def observe_request(self, method: str, status_code: int, duration_seconds: float) -> None:
        """Record one completed HTTP response without retaining request paths or values."""
        normalized_method = method.upper()
        if normalized_method not in _METHODS:
            normalized_method = "OTHER"
        if type(status_code) is not int or not 100 <= status_code <= 599:
            status_code = 500
        duration = max(0.0, float(duration_seconds))

        with self._lock:
            self._requests[(normalized_method, status_code)] += 1
            self._duration_totals[normalized_method] += 1
            self._duration_sums[normalized_method] += duration
            for upper_bound in _DURATION_BUCKETS:
                if duration <= upper_bound:
                    self._duration_counts[(normalized_method, upper_bound)] += 1

    def render(self, summary: dict[str, Any]) -> str:
        """Render service totals and request metrics as Prometheus text exposition."""
        with self._lock:
            requests = dict(self._requests)
            duration_counts = dict(self._duration_counts)
            duration_totals = dict(self._duration_totals)
            duration_sums = dict(self._duration_sums)

        lines = [
            "# HELP horizon_http_requests_total Completed HTTP responses by method and status.",
            "# TYPE horizon_http_requests_total counter",
        ]
        for (method, status), count in sorted(requests.items()):
            lines.append(
                f'horizon_http_requests_total{{method="{method}",status="{status}"}} {count}'
            )

        lines.extend([
            "# HELP horizon_http_request_duration_seconds HTTP response duration in seconds.",
            "# TYPE horizon_http_request_duration_seconds histogram",
        ])
        for method in sorted(duration_totals):
            for upper_bound in _DURATION_BUCKETS:
                count = duration_counts.get((method, upper_bound), 0)
                lines.append(
                    f'horizon_http_request_duration_seconds_bucket{{method="{method}",le="{upper_bound:g}"}} {count}'
                )
            lines.append(
                f'horizon_http_request_duration_seconds_bucket{{method="{method}",le="+Inf"}} '
                f'{duration_totals[method]}'
            )
            lines.append(
                f'horizon_http_request_duration_seconds_sum{{method="{method}"}} '
                f'{duration_sums[method]:.9g}'
            )
            lines.append(
                f'horizon_http_request_duration_seconds_count{{method="{method}"}} '
                f'{duration_totals[method]}'
            )

        gauges = (
            ("horizon_hospitals_total", "Registered hospitals.", "hospital_count"),
            ("horizon_open_demands_total", "Open resource demands.", "open_demand_count"),
            ("horizon_planning_runs_total", "Persisted dry-run planning runs.", "planning_run_count"),
            ("horizon_audit_events_total", "Application audit events.", "audit_event_count"),
        )
        for metric_name, description, key in gauges:
            lines.extend([
                f"# HELP {metric_name} {description}",
                f"# TYPE {metric_name} gauge",
                f"{metric_name} {int(summary.get(key, 0))}",
            ])

        resource_metrics = (
            ("horizon_resource_quantity", "Recorded resource quantity.", "quantity"),
            ("horizon_resource_reserved_quantity", "Reserved resource quantity.", "reserved"),
            ("horizon_resource_min_reserve_quantity", "Minimum safety reserve quantity.", "min_reserve"),
            ("horizon_resource_available_quantity", "Transferable resource quantity after reserves.", "available"),
        )
        resources = sorted(
            summary.get("resources", []),
            key=lambda item: (str(item.get("resource_type", "")), str(item.get("unit", ""))),
        )
        for metric_name, description, key in resource_metrics:
            lines.extend([
                f"# HELP {metric_name} {description}",
                f"# TYPE {metric_name} gauge",
            ])
            for item in resources:
                resource_type = _escape_label(item.get("resource_type", ""))
                unit = _escape_label(item.get("unit", ""))
                value = int(item.get(key, 0))
                lines.append(
                    f'{metric_name}{{resource_type="{resource_type}",unit="{unit}"}} {value}'
                )

        return "\n".join(lines) + "\n"
