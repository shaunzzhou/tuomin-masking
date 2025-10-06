"""Application factory and dependency wiring."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.api.endpoints import router as api_router
from src.api.metrics import router as metrics_router
from src.core.file_manager import FileManager
from src.core.logging import setup_logging
from src.core.settings import get_settings
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.core.output_manager import OutputManager
from src.doc_preprocess.core.router import ProcessingRouter
from src.doc_preprocess.pdf.docling import DoclingDocumentParser
from src.services.masking_service import MaskingService
from src.web_app import router as web_router

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    load_dotenv()
    settings = get_settings()

    setup_logging(log_level=settings.log_level, log_format=settings.log_format)

    file_manager = FileManager(
        ttl_minutes=settings.file_retention_minutes,
        cleanup_interval=settings.cleanup_interval_seconds,
    )
    document_masker = DocumentMasker()
    docling_parser = DoclingDocumentParser(settings)
    processing_router = ProcessingRouter(settings)

    upload_dir = settings.upload_dir
    output_dir = settings.output_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    output_manager = OutputManager(output_dir, upload_dir)
    masking_service = MaskingService(
        file_manager=file_manager,
        document_masker=document_masker,
        processing_router=processing_router,
        output_manager=output_manager,
        upload_dir=upload_dir,
        output_dir=output_dir,
    )

    if docling_parser.validate_config():
        logger.info("Docling 配置验证通过")
    else:
        logger.warning("Docling 配置无效，将回退到其他解析器")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await file_manager.start_cleanup_scheduler()
        app.state.file_manager = file_manager
        app.state.document_masker = document_masker
        app.state.docling_parser = docling_parser
        app.state.processing_router = processing_router
        app.state.output_manager = output_manager
        app.state.masking_service = masking_service
        app.state.upload_dir = upload_dir
        app.state.output_dir = output_dir
        app.state.settings = settings
        try:
            yield
        finally:
            await file_manager.stop_cleanup_scheduler()

    app = FastAPI(
        title="文档脱敏微服务",
        description="基于AI的文档敏感信息识别与脱敏处理服务",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    static_dir = Path("static")
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory="static"), name="static")

    app.include_router(api_router)
    app.include_router(metrics_router)
    app.include_router(web_router)

    @app.get("/")
    async def root():
        return {"message": "文档脱敏微服务正在运行", "version": "1.0.0"}

    from src.dependencies import (  # delayed import to avoid circular refs
        get_docling_parser,
        get_document_masker,
        get_file_manager,
    )

    @app.get("/health")
    async def health(
        file_manager=Depends(get_file_manager),
        document_masker=Depends(get_document_masker),
        docling_parser=Depends(get_docling_parser),
    ):
        status = {
            "service": "document-masking",
            "status": "healthy",
            "components": {
                "file_manager": file_manager is not None,
                "document_masker": document_masker is not None,
                "docling_parser": docling_parser is not None,
            },
        }
        if docling_parser and not docling_parser.validate_config():
            status["components"]["docling_parser"] = False
            status["status"] = "degraded"
        return status

    return app


__all__ = ["create_app"]
