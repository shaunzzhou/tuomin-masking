"""Prometheus metrics helpers for the masking service."""

from __future__ import annotations

from typing import Literal

from prometheus_client import Counter, Histogram, Gauge, CollectorRegistry, generate_latest

from .settings import get_settings

REGISTRY = CollectorRegistry()

MASK_REQUESTS = Counter(
    "mask_requests_total",
    "Total number of masking requests processed by the service.",
    labelnames=("status",),
    registry=REGISTRY,
)

MASK_REQUEST_DURATION = Histogram(
    "mask_request_duration_seconds",
    "Time spent processing masking requests.",
    registry=REGISTRY,
)

FILE_CLEANUP_FILES = Counter(
    "file_cleanup_files_total",
    "Count of files touched during cleanup, partitioned by outcome.",
    labelnames=("outcome",),
    registry=REGISTRY,
)

FILE_CLEANUP_DURATION = Histogram(
    "file_cleanup_duration_seconds",
    "Duration of cleanup sweeps in seconds.",
    registry=REGISTRY,
)

ACTIVE_FILES_GAUGE = Gauge(
    "active_files",
    "Current number of files tracked by the FileManager.",
    registry=REGISTRY,
)


def record_mask_request(status: Literal["success", "failed"], duration_seconds: float) -> None:
    """Record metrics for a completed masking request."""

    if not _metrics_enabled():
        return
    MASK_REQUESTS.labels(status=status).inc()
    MASK_REQUEST_DURATION.observe(duration_seconds)


def record_cleanup_run(files_deleted: int, files_failed: int, duration_seconds: float) -> None:
    """Record metrics for a cleanup pass."""

    if not _metrics_enabled():
        return
    if files_deleted:
        FILE_CLEANUP_FILES.labels(outcome="deleted").inc(files_deleted)
    if files_failed:
        FILE_CLEANUP_FILES.labels(outcome="failed").inc(files_failed)
    FILE_CLEANUP_DURATION.observe(duration_seconds)


def update_active_files(total_active: int) -> None:
    """Update active file gauge."""

    if not _metrics_enabled():
        return
    ACTIVE_FILES_GAUGE.set(total_active)


def render_latest_metrics() -> bytes:
    """Return raw metrics payload."""

    return generate_latest(REGISTRY)


def _metrics_enabled() -> bool:
    return get_settings().metrics_enabled


__all__ = [
    "REGISTRY",
    "record_mask_request",
    "record_cleanup_run",
    "update_active_files",
    "render_latest_metrics",
]
