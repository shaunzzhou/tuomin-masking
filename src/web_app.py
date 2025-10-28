"""Web interface routes that delegate to the shared MaskingService."""

import logging
from pathlib import Path

from fastapi import APIRouter, File, UploadFile, HTTPException, Request, Depends
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from src.core.settings import AppSettings
from src.dependencies import (
    get_app_settings,
    get_document_masker,
    get_docling_parser,
    get_file_manager,
    get_masking_service,
)
from src.services.masking_service import MaskingService, MaskingServiceError

logger = logging.getLogger(__name__)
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

# 创建Web路由器
router = APIRouter(tags=["WebInterface"])

# 模板配置
templates = Jinja2Templates(directory="templates")


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """首页"""
    return templates.TemplateResponse("index.html", {"request": request})


@router.post("/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    masking_service: MaskingService = Depends(get_masking_service),
    settings: AppSettings = Depends(get_app_settings),
):
    """处理文件上传并执行脱敏流程"""
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="文件名不能为空")

        suffix = Path(file.filename).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型: {suffix}")

        file_content = await file.read()
        if len(file_content) > settings.max_file_size:
            raise HTTPException(
                status_code=413,
                detail=f'文件过大: {len(file_content)} bytes，最大允许 {settings.max_file_size} bytes'
            )

        result = await masking_service.process_document(
            file_name=file.filename,
            file_bytes=file_content,
        )

        payload = result.api_response.to_dict()
        payload["data"]["file_id"] = result.file_id
        payload["data"]["output_files"] = result.output_files

        logger.info(f"文件处理成功:{file.filename} -> {result.file_id}")
        return JSONResponse(payload)

    except MaskingServiceError as exc:
        logger.error(f"文件处理失败:{str(exc)}")
        raise HTTPException(status_code=500, detail=f"文档处理失败:{str(exc)}") from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("文件处理失败")
        raise HTTPException(status_code=500, detail=f"文件上传失败:{str(exc)}") from exc


@router.get("/download/{resource_path:path}")
async def download_file(resource_path: str):
    """下载处理结果文件"""
    output_dir = Path("data/outputs").resolve()
    file_path = (output_dir / resource_path).resolve()
    try:
        file_path.relative_to(output_dir)
    except ValueError:
        raise HTTPException(status_code=400, detail="非法文件路径")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")

    safe_name = file_path.name
    if file_path.is_dir():
        raise HTTPException(status_code=400, detail="非法文件路径")
    return FileResponse(file_path, filename=safe_name)


@router.get("/health")
async def health_check(
    file_manager = Depends(get_file_manager),
    document_masker = Depends(get_document_masker),
    docling_parser = Depends(get_docling_parser),
):
    """健康检查"""
    try:
        return {
            "status": "healthy",
            "components": {
                "document_masker": document_masker is not None,
                "file_manager": file_manager is not None,
                "docling_parser": docling_parser is not None
            }
        }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}
