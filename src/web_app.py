"""
Web界面路由 - 只负责Web界面相关的路由
使用app.py中的统一组件
"""

import os
import json
import logging
from typing import Dict, Any, Optional
from pathlib import Path

from fastapi import APIRouter, File, UploadFile, HTTPException, Form, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.templating import Jinja2Templates

logger = logging.getLogger(__name__)

# 创建Web路由器
router = APIRouter(tags=["WebInterface"])

# 模板配置
templates = Jinja2Templates(directory="templates")


def get_app_components():
    """获取应用组件 - 从app.py导入"""
    try:
        import app
        return app.get_app_components()
    except ImportError:
        raise RuntimeError("无法获取应用组件，请确保应用已正确初始化")


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """首页"""
    return templates.TemplateResponse("index.html", {"request": request})


@router.post("/upload")
async def upload_file(request: Request, file: UploadFile = File(...)):
    """处理文件上传"""
    try:
        # 获取应用组件
        components = get_app_components()
        document_masker = components.document_masker

        if not file.filename.endswith('.pdf'):
            raise HTTPException(status_code=400, detail="仅支持PDF文件")

        # 保存上传的文件
        upload_dir = Path("data/uploads")
        upload_dir.mkdir(exist_ok=True)

        file_path = upload_dir / file.filename
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        logger.info(f"文件上传成功:{file.filename}")

        return JSONResponse({
            "success": True,
            "message": "??????",
            "data": {
                "filename": file.filename
            }
        })

    except Exception as e:
        logger.error(f"文件上传失败:{str(e)}")
        raise HTTPException(status_code=500, detail=f"文件上传失败:{str(e)}")


@router.post("/process")
async def process_document(
    request: Request,
    filename: str = Form(...),
    action: str = Form(...)
):
    """处理文档（脱敏或恢复）"""
    try:
        # 获取应用组件
        components = get_app_components()
        document_masker = components.document_masker
        
        # 获取上传的文件路径
        upload_dir = Path("data/uploads")
        file_path = upload_dir / filename
        
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="文件不存在")
        
        # 创建输出目录
        output_dir = Path("data/outputs")
        output_dir.mkdir(exist_ok=True)
        
        if action == "mask":
            # 脱敏处理
            logger.info(f"开始脱敏处理: {filename}")
            
            # 1. 使用处理路由器解析文档
            from src.doc_preprocess.core.router import ProcessingRouter
            processing_router = ProcessingRouter()
            
            parsed_document = await processing_router.route_document(
                str(file_path), str(output_dir)
            )
            
            if not parsed_document.success:
                raise Exception("文档解析失败")
            
            # 2. 准备content_list格式
            content_list = []
            for block in parsed_document.document_blocks:
                content_item = {
                    "type": block.block_type,
                    "content": block.content,
                    "level": block.level,
                    "processing_type": block.processing_type,
                    "block_id": block.block_id
                }
                if block.coordinates:
                    content_item["coordinates"] = block.coordinates
                content_list.append(content_item)
            
            # 3. 执行脱敏
            mask_result = document_masker.mask_document(content_list)
            
            if not mask_result['success']:
                raise Exception(f"脱敏处理失败: {mask_result.get('message', '未知错误')}")
            
            # 4. 生成输出文件
            from src.doc_postprocess.core.output_manager import OutputManager
            output_manager = OutputManager(output_dir)
            
            # 构建MaskingResult对象
            from src.core.schemas import MaskingResult, MaskedBlock, MaskingRecord
            
            masked_blocks = []
            for i, content_item in enumerate(mask_result["masked_content_list"]):
                original_block = parsed_document.document_blocks[i]
                masked_block = MaskedBlock(
                    block_id=original_block.block_id,
                    block_type=original_block.block_type,
                    processing_type=original_block.processing_type,
                    coordinates=original_block.coordinates,
                    confidence=original_block.confidence,
                    metadata=original_block.metadata,
                    masked_content=content_item.get("content", ""),
                    has_sensitive_data=len(content_item.get("entities", [])) > 0,
                    entities_in_block=[],
                    original_content=original_block.content
                )
                masked_blocks.append(masked_block)
            
            masking_records = []
            for entity_id, entity_info in mask_result["masking_info"].items():
                record = MaskingRecord(
                    entity_id=entity_id,
                    entity_type=entity_info.get("entity_type", ""),
                    block_id=entity_info.get("block_id", ""),
                    original_text=entity_info.get("original_text", ""),
                    masked_text=entity_info.get("masked_text", ""),
                    confidence=entity_info.get("confidence", 1.0)
                )
                masking_records.append(record)
            
            masking_result = MaskingResult(
                success=True,
                masked_blocks=masked_blocks,
                masking_records=masking_records,
                masking_stats={
                    "total_entities_found": mask_result["total_entities"],
                    "total_entities_masked": mask_result["total_entities"],
                    "entities_by_type": {},
                    "blocks_processed": len(content_list),
                    "blocks_modified": sum(1 for block in masked_blocks if block.has_sensitive_data),
                },
                document_info=parsed_document.document_info
            )
            
            # 生成输出文件
            base_name = Path(filename).stem
            output_files = output_manager.generate_outputs(
                masking_result, base_name, filename
            )
            
            logger.info(f"脱敏处理完成: {filename}")
            
            return JSONResponse({
                "success": True,
                "message": "文档脱敏成功",
                "data": {
                    "masked_md_file": output_files.get("masked_document", ""),
                    "masking_info_file": output_files.get("masking_info", ""),
                    "report_file": output_files.get("report", ""),
                    "total_entities": mask_result["total_entities"]
                }
            })
            
        elif action == "unmask":
            # 恢复处理
            logger.info(f"开始恢复处理: {filename}")
            
            base_name = Path(filename).stem
            masking_info_file = output_dir / f"{base_name}_masking_info.json"
            
            if not masking_info_file.exists():
                raise Exception("未找到脱敏信息文件")
            
            masked_md_file = output_dir / f"{base_name}_masked.md"
            if not masked_md_file.exists():
                raise Exception("未找到脱敏后的文档")
            
            # 读取脱敏后的文档
            with open(masked_md_file, 'r', encoding='utf-8') as f:
                masked_content = f.read()
            
            # 恢复文档
            unmasked_content = document_masker.data_masker.unmask_text(masked_content)
            
            # 保存恢复后的文档
            unmasked_md_file = output_dir / f"{base_name}_unmasked.md"
            with open(unmasked_md_file, 'w', encoding='utf-8') as f:
                f.write(unmasked_content)
            
            logger.info(f"恢复处理完成: {filename}")
            
            return JSONResponse({
                "success": True,
                "message": "文档恢复成功",
                "data": {
                    "unmasked_md_file": str(unmasked_md_file)
                }
            })
        else:
            raise Exception(f"无效的操作类型: {action}")
            
    except Exception as e:
        logger.error(f"文档处理失败: {str(e)}")
        return JSONResponse({
            "success": False,
            "message": f"文档处理失败: {str(e)}"
        }, status_code=500)


@router.get("/download/{filename}")
async def download_file(filename: str):
    """下载处理结果文件"""
    try:
        # 检查输出目录中的文件
        output_dir = Path("data/outputs")
        file_path = output_dir / filename
        
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="文件不存在")
        
        return FileResponse(
            path=str(file_path),
            filename=filename,
            media_type='application/octet-stream'
        )
    except Exception as e:
        logger.error(f"文件下载失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"文件下载失败: {str(e)}")


# Note: /health endpoint is defined in app.py to avoid duplication
