"""Shared FastAPI dependency helpers."""

from __future__ import annotations

from fastapi import Request

from src.services.masking_service import MaskingService


def get_app_components(request: Request):
    """Return lazily-initialized application components."""
    components = getattr(request.app.state, "components", None)
    if components is None:
        raise RuntimeError("应用组件尚未初始化")
    return components


def get_masking_service(request: Request) -> MaskingService:
    """Provide the shared masking service instance."""
    service = getattr(request.app.state, "masking_service", None)
    if service is None:
        components = get_app_components(request)
        service = getattr(components, "masking_service", None)
    if service is None:
        raise RuntimeError("脱敏服务尚未初始化")
    return service
