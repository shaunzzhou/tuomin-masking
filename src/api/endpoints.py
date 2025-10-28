"""
REST API endpoints for the masking microservice.
"""

import os
import json
import time
import logging
from typing import Dict, Any, Optional
from pathlib import Path

from fastapi import APIRouter, File, UploadFile, Form, HTTPException, Depends, Request
from fastapi.responses import FileResponse

from ..core.auth import required_auth
from ..core.logging import create_request_logger, security_logger
from ..core.schemas import ErrorResponse, ErrorCodes
from ..core.settings import AppSettings
from ..dependencies import (
    get_app_settings,
    get_document_masker,
    get_docling_parser,
    get_file_manager,
    get_masking_service,
)
from ..services.masking_service import MaskingService, MaskingServiceError

logger = logging.getLogger(__name__)

# 创建API路由器
router = APIRouter(tags=["Document Masking API"])

# 配置参数
SUPPORTED_EXTENSIONS = {
    '.pdf',
    '.docx',
    '.doc',
    '.pptx',
    '.ppt',
    '.jpg',
    '.jpeg',
    '.png',
    '.bmp',
    '.tiff',
}


def validate_file(file: UploadFile, settings: AppSettings) -> None:
    """
    验证上传文件

    Args:
        file: 上传的文件

    Raises:
        HTTPException: 文件验证失败时抛出
    """
    # 检查文件名
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse.create_error(
                ErrorCodes.INVALID_FILE_TYPE,
                "文件名不能为空",
                suggestion="请上传有效的文件"
            ).to_dict()
        )

    # 检查文件扩展名
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse.create_error(
                ErrorCodes.INVALID_FILE_TYPE,
                f"不支持的文件类型: {file_ext}",
                details=f"支持的格式: {', '.join(SUPPORTED_EXTENSIONS)}",
                suggestion="请上传支持的文件格式"
            ).to_dict()
        )


async def validate_file_size(file: UploadFile, settings: AppSettings) -> bytes:
    """
    验证文件大小并读取内容

    Args:
        file: 上传的文件

    Returns:
        bytes: 文件内容

    Raises:
        HTTPException: 文件过大时抛出
    """
    content = await file.read()

    if len(content) > settings.max_file_size:
        raise HTTPException(
            status_code=413,
            detail=ErrorResponse.create_error(
                ErrorCodes.FILE_TOO_LARGE,
                f"文件过大: {len(content)} bytes",
                details=f"最大允许大小: {settings.max_file_size} bytes",
                suggestion="请上传较小的文件或联系管理员调整限制"
            ).to_dict()
        )

    return content


@router.post("/mask")
async def mask_document(
    request: Request,
    file: UploadFile = File(...),
    options: Optional[str] = Form(None),
    api_key: str = Depends(required_auth),
    masking_service: MaskingService = Depends(get_masking_service),
    settings: AppSettings = Depends(get_app_settings),
):
    """文档脱敏API接口"""

    req_logger = create_request_logger()
    client_ip = request.client.host if request.client else "unknown"

    try:
        validate_file(file, settings)
        file_content = await validate_file_size(file, settings)

        security_logger.log_auth_success(client_ip, api_key[:8] + "...")
        req_logger.log_request_start(
            client_ip=client_ip,
            file_name=file.filename,
            file_size=len(file_content),
            api_key_prefix=api_key[:8] + "...",
        )

        masking_options: Dict[str, Any] = {}
        if options:
            try:
                masking_options = json.loads(options)
            except json.JSONDecodeError as exc:
                req_logger.log_error(
                    ErrorCodes.INVALID_API_KEY,
                    "脱敏配置格式错误",
                    component="mask_document",
                )
                req_logger.log_request_end(
                    "failed", error_message="脱敏配置格式错误"
                )
                raise HTTPException(
                    status_code=400,
                    detail=ErrorResponse.create_error(
                        ErrorCodes.INVALID_API_KEY,
                        "脱敏配置格式错误",
                        details="options参数必须是有效的JSON字符串",
                        suggestion="请检查JSON格式",
                    ).to_dict(),
                ) from exc

        result = await masking_service.process_document(
            file_name=file.filename,
            file_bytes=file_content,
            masking_options=masking_options,
            request_logger=req_logger,
        )

        total_entities_masked = result.masking_result.masking_stats.get(
            "total_entities_masked", 0
        )
        req_logger.log_request_end("success", total_entities_masked=total_entities_masked)

        response_headers = {
            "X-Masking-File-Id": result.file_id,
            "X-Masking-Document-Type": result.document_type,
            "X-Masking-Entities-Masked": str(total_entities_masked),
        }

        return FileResponse(
            path=str(result.output_path),
            filename=result.output_filename,
            media_type=result.media_type,
            headers=response_headers,
        )

    except HTTPException as exc:
        req_logger.log_request_end("failed", error_message=str(exc.detail))
        raise
    except MaskingServiceError as exc:
        error_msg = str(exc)
        req_logger.log_error(
            ErrorCodes.UNEXPECTED_ERROR,
            error_msg,
            component="mask_document",
        )
        req_logger.log_request_end("failed", error_message=error_msg)

        raise HTTPException(
            status_code=500,
            detail=ErrorResponse.create_error(
                ErrorCodes.UNEXPECTED_ERROR,
                "文档处理失败",
                details=error_msg,
                suggestion="请重试或联系技术支持",
            ).to_dict(),
        ) from exc
    except Exception as exc:  # noqa: BLE001
        error_msg = str(exc)
        req_logger.log_error(
            ErrorCodes.UNEXPECTED_ERROR,
            error_msg,
            component="mask_document",
        )
        req_logger.log_request_end("failed", error_message=error_msg)

        raise HTTPException(
            status_code=500,
            detail=ErrorResponse.create_error(
                ErrorCodes.UNEXPECTED_ERROR,
                "文档处理失败",
                details=error_msg,
                suggestion="请重试或联系技术支持",
            ).to_dict(),
        ) from exc


@router.get("/health")
async def health_check(
    file_manager = Depends(get_file_manager),
    document_masker = Depends(get_document_masker),
    docling_parser = Depends(get_docling_parser),
):
    """
    健康检查接口

    Returns:
        Dict: 服务状态信息
    """
    status = {
        "service": "document-masking",
        "status": "healthy",
        "timestamp": time.time(),
        "components": {
            "file_manager": file_manager is not None,
            "document_masker": document_masker is not None,
            "docling_parser": docling_parser is not None
        }
    }

    if docling_parser:
        docling_available = docling_parser.validate_config()
        status["components"]["docling_api"] = docling_available

    if not all(status["components"].values()):
        status["status"] = "degraded"

    return status


@router.get("/stats")
async def get_statistics(
    api_key: str = Depends(required_auth),
    file_manager = Depends(get_file_manager),
    settings: AppSettings = Depends(get_app_settings),
):
    """
    获取服务统计信息

    Args:
        api_key: API密钥

    Returns:
        Dict: 统计信息
    """
    stats = {
        "timestamp": time.time(),
        "file_cleanup": file_manager.get_cleanup_statistics() if file_manager else {},
        "processing": {
            "supported_formats": list(SUPPORTED_EXTENSIONS),
            "max_file_size": settings.max_file_size
        }
    }

    return stats
