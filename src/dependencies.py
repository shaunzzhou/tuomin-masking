"""Shared FastAPI dependency helpers."""

from __future__ import annotations

from fastapi import Request

from src.core.file_manager import FileManager
from src.core.settings import AppSettings
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.core.output_manager import OutputManager
from src.doc_preprocess.core.router import ProcessingRouter
from src.doc_preprocess.pdf.docling import DoclingDocumentParser
from src.services.masking_service import MaskingService


def _require_state_attr(request: Request, attr: str):
    value = getattr(request.app.state, attr, None)
    if value is None:
        raise RuntimeError(f"应用状态中缺少 {attr}, 请确认应用已正确初始化")
    return value


def get_masking_service(request: Request) -> MaskingService:
    return _require_state_attr(request, "masking_service")


def get_file_manager(request: Request) -> FileManager:
    return _require_state_attr(request, "file_manager")


def get_document_masker(request: Request) -> DocumentMasker:
    return _require_state_attr(request, "document_masker")


def get_docling_parser(request: Request) -> DoclingDocumentParser:
    return _require_state_attr(request, "docling_parser")


def get_processing_router(request: Request) -> ProcessingRouter:
    return _require_state_attr(request, "processing_router")


def get_output_manager(request: Request) -> OutputManager:
    return _require_state_attr(request, "output_manager")


def get_app_settings(request: Request) -> AppSettings:
    return _require_state_attr(request, "settings")
