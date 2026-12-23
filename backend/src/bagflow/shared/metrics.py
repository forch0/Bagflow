"""Prometheus metrics (doc 15). Process-local counters; `/metrics`
renders them for scraping. Keep cardinality bounded — no per-bag or
per-flight labels."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter(
    "bagflow_http_requests_total", "HTTP requests", ["method", "status_class"]
)
HTTP_LATENCY = Histogram(
    "bagflow_http_request_duration_seconds",
    "HTTP request latency",
    ["method"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
EVENTS_INGESTED = Counter(
    "bagflow_events_ingested_total", "Intake results", ["status"]
)
ASSESSMENTS_APPENDED = Counter(
    "bagflow_assessments_appended_total", "Connection assessments written"
)
CASES_OPENED = Counter(
    "bagflow_cases_opened_total", "Recovery cases opened"
)


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
