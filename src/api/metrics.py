"""Metrics endpoint that exposes Prometheus compatible data."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST

from src.core.metrics import render_latest_metrics
from src.core.settings import AppSettings
from src.dependencies import get_app_settings

router = APIRouter()


@router.get("/metrics", include_in_schema=False)
async def metrics_endpoint(settings: AppSettings = Depends(get_app_settings)) -> Response:
    """Expose Prometheus metrics when enabled in configuration."""

    if not settings.metrics_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metrics disabled")

    payload = render_latest_metrics()
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)


__all__ = ["router"]
