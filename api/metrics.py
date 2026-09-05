"""Prometheus & CloudWatch compatible observability metrics registry."""

import time
from collections import defaultdict
from typing import Dict
from fastapi import APIRouter, Response

router = APIRouter(tags=["Observability & Metrics"])

# In-memory metrics counters
_request_counts = defaultdict(int)
_request_latencies = defaultdict(list)
_close_counts = defaultdict(int)
_exceptions_counts = defaultdict(int)


def record_request_metric(method: str, path: str, status_code: int, duration_ms: float) -> None:
    """Record an HTTP request in the metrics registry."""
    norm_path = path.split("?")[0]
    key = f"{method}_{norm_path}_{status_code}"
    _request_counts[key] += 1
    _request_latencies[key].append(duration_ms)
    # Keep only last 1000 latencies per endpoint to bound memory
    if len(_request_latencies[key]) > 1000:
        _request_latencies[key] = _request_latencies[key][-1000:]


@router.get("/metrics")
def get_prometheus_metrics():
    """Prometheus exposition format /metrics endpoint."""
    lines = [
        "# HELP nivara_http_requests_total Total number of HTTP requests processed.",
        "# TYPE nivara_http_requests_total counter",
    ]

    for key, count in _request_counts.items():
        parts = key.rsplit("_", 2)
        if len(parts) == 3:
            method, path, status = parts
            lines.append(f'nivara_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}')

    lines.append("")
    lines.append("# HELP nivara_http_request_duration_ms Average HTTP request latency in ms.")
    lines.append("# TYPE nivara_http_request_duration_ms gauge")

    for key, latencies in _request_latencies.items():
        if latencies:
            parts = key.rsplit("_", 2)
            if len(parts) == 3:
                method, path, status = parts
                avg_lat = round(sum(latencies) / len(latencies), 2)
                lines.append(f'nivara_http_request_duration_ms{{method="{method}",path="{path}",status="{status}"}} {avg_lat}')

    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
