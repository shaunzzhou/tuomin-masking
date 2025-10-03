"""
API端点 - 只负责路由定义和处理逻辑
使用app.py中的统一组件
"""

import os
import json
import time
import logging
from typing import Dict, Optional
from pathlib import Path

from fastapi import APIRouter, File, UploadFile, Form, HTTPException, Depends, Request
from fastapi.responses import JSONResponse

from ..core.auth import required_auth
from ..doc_postprocess.core.output_manager import OutputManager
from ..core.file_manager import FileManager
from ..core.logging import create_request_logger, security_logger
from ..core.schemas import (
    ApiResponse,
    ErrorResponse,
    ErrorCodes,
    MaskedBlock,
    MaskingRecord,
    MaskingResult,
)
from ..doc_preprocess.core.router import ProcessingRouter

logger = logging.getLogger(__name__)

# 创建API路由器
router = APIRouter(prefix="/api/v1", tags=["Document Masking API"])

# 配置参数
MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", 50 * 1024 * 1024))  # 50MB
SUPPORTED_EXTENSIONS = {'.pdf', '.docx', '.pptx', '.jpg', '.jpeg', '.png', '.bmp', '.tiff'}



def get_app_components():
    """获取应用组件 - 从app.py导入"""
    try:
        # 动态导入避免循环依赖
        import app
        return app.get_app_components()
    except ImportError:
        raise RuntimeError("无法获取应用组件，请确保应用已正确初始化")



def validate_file(file: UploadFile) -> None:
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



async def validate_file_size(file: UploadFile) -> bytes:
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

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=ErrorResponse.create_error(
                ErrorCodes.FILE_TOO_LARGE,
                f"文件过大: {len(content)} bytes",
                details=f"最大允许大小: {MAX_FILE_SIZE} bytes",
                suggestion="请上传较小的文件或联系管理员调整限制"
            ).to_dict()
        )

    return content



@router.post("/mask")
async def mask_document(
    request: Request,
    file: UploadFile = File(...),
    options: Optional[str] = Form(None),
    api_key: str = Depends(required_auth)
):
    """
    文档脱敏API接口

    Args:
        request: FastAPI请求对象
        file: 上传的文档文件
        options: 脱敏配置 (JSON字符串, 可选)
        api_key: API密钥 (通过认证中间件验证)

    Returns:
        ApiResponse: 标准化API响应

    Raises:
        HTTPException: 处理失败时抛出相应错误
    """
    # 确保组件初始化
    # 获取应用组件
    components = get_app_components()
    file_manager = components.file_manager

    # 创建处理路由器（应该从app组件获取，但目前先直接创建）
    processing_router = ProcessingRouter()

    # 创建请求日志记录器
    req_logger = create_request_logger()
    client_ip = request.client.host

    try:
        # 1. 验证文件
        validate_file(file)
        file_content = await validate_file_size(file)

        # 记录认证成功和请求开始
        security_logger.log_auth_success(client_ip, api_key[:8] + "...")
        req_logger.log_request_start(
            client_ip=client_ip,
            file_name=file.filename,
            file_size=len(file_content),
            api_key_prefix=api_key[:8] + "..."
        )

        # 2. 解析脱敏选项
        masking_options = {}
        if options:
            try:
                masking_options = json.loads(options)
            except json.JSONDecodeError:
                raise HTTPException(
                    status_code=400,
                    detail=ErrorResponse.create_error(
                        ErrorCodes.INVALID_API_KEY,
                        "脱敏配置格式错误",
                        details="options参数必须是有效的JSON字符串",
                        suggestion="请检查JSON格式"
                    ).to_dict()
                )

        # 3. 保存文件
        project_root = Path(__file__).parent.parent.parent
        upload_dir = project_root / "data" / "uploads"
        file_id, file_path = await file_manager.save_file_with_ttl(
            file_content, file.filename, upload_dir
        )

        try:
            # 4. 文档解析
            req_logger.log_stage("docling_parsing", "start")
            start_time = time.time()

            # output_dir = project_root / "data" / "outputs"
            parsed_document = await processing_router.route_document(
                str(file_path)
            )

            if not parsed_document.success:
                raise Exception("文档解析失败")

            req_logger.log_docling_parsing(
                "end",
                duration=time.time() - start_time,
                document_blocks=len(parsed_document.document_blocks),
                processing_method=parsed_document.document_info.get("processing_method"),
                text_extraction_confidence=parsed_document.processing_stats.get("text_extraction_confidence")
            )

            # 5. AI脱敏处理
            req_logger.log_ai_masking("start")
            start_time = time.time()

            masking_result = await process_masking_with_options(
                parsed_document)

            req_logger.log_ai_masking(
                "end",
                duration=time.time() - start_time,
                entities_found=masking_result.masking_stats.get("total_entities_found"),
                entities_masked=masking_result.masking_stats.get("total_entities_masked"),
                entities_by_type=masking_result.masking_stats.get("entities_by_type", {})
            )

            # 6. 生成输出结果
            req_logger.log_result_generation("start")
            start_time = time.time()

            api_response = await generate_api_response(
                masking_result, file_id, file_manager
            )

            req_logger.log_result_generation(
                "end",
                duration=time.time() - start_time,
                output_formats=["markdown", "json", "report"]
            )

            # 7. 更新文件状态
            await file_manager.update_file_status(file_id, "completed")

            # 8. 记录请求成功完成
            req_logger.log_request_end(
                "success",
                total_entities_masked=masking_result.masking_stats.get("total_entities_masked")
            )

            return JSONResponse(content=api_response.to_dict())

        except Exception as e:
            # 处理失败，立即清理文件
            await file_manager.immediate_cleanup(file_id)
            raise e

    except HTTPException:
        # 重新抛出HTTP异常
        raise
    except Exception as e:
        # 捕获所有其他异常
        error_msg = str(e)
        req_logger.log_error(
            ErrorCodes.UNEXPECTED_ERROR,
            error_msg,
            component="mask_document"
        )

        req_logger.log_request_end("failed", error_message=error_msg)

        raise HTTPException(
            status_code=500,
            detail=ErrorResponse.create_error(
                ErrorCodes.UNEXPECTED_ERROR,
                "文档处理失败",
                details=error_msg,
                suggestion="请重试或联系技术支持"
            ).to_dict()
        )



@router.get("/health")
async def health_check():
    """
    健康检查接口

    Returns:
        Dict: 服务状态信息
    """
    # 获取应用组件
    components = get_app_components()
    file_manager = components.file_manager
    document_masker = components.document_masker
    docling_parser = components.docling_parser

    # 检查各组件状态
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

    # 检查Docling API可用性
    if docling_parser:
        docling_available = docling_parser.validate_config()
        status["components"]["docling_api"] = docling_available

    # 如果有组件不可用，标记为degraded
    if not all(status["components"].values()):
        status["status"] = "degraded"

    return status



@router.get("/stats")
async def get_statistics():
    """
    获取服务统计信息

    Args:
        api_key: API密钥

    Returns:
        Dict: 统计信息
    """
    # 获取应用组件
    components = get_app_components()
    file_manager = components.file_manager

    stats = {
        "timestamp": time.time(),
        "file_cleanup": file_manager.get_cleanup_statistics() if file_manager else {},
        "processing": {
            "supported_formats": list(SUPPORTED_EXTENSIONS),
            "max_file_size": MAX_FILE_SIZE
        }
    }

    return stats



async def process_masking_with_options(parsed_document):
    """
    根据选项进行脱敏处理

    Args:
        parsed_document: 解析后的文档

    Returns:
        MaskingResult: 脱敏结果
    """
    processing_method = parsed_document.document_info.get("processing_method")

    if processing_method == "docx":
        return build_docx_masking_result(parsed_document)

    # 准备content_list格式（兼容现有DocumentMasker）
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

    # 调试输出：显示进入AI脱敏的文本内容
    print("🔍 === AI脱敏输入内容调试 ===")
    print(f"🔍 共 {len(content_list)} 个文档块: ")
    logger.info("🔍 === AI脱敏输入内容调试 ===")
    logger.info(f"🔍 共 {len(content_list)} 个文档块: ")
    for i, item in enumerate(content_list):
        content = item.get('content', '')
        debug_msg = f"🔍 块 {i+1} ({item.get('type', 'unknown')}): {content[:200]}{'...' if len(content) > 200 else ''}"
        print(debug_msg)
        logger.info(debug_msg)
    print("🔍 " + "=" * 50)
    logger.info("🔍 " + "=" * 50)

    # 调用现有的DocumentMasker
    components = get_app_components()
    document_masker = components.document_masker
    mask_result = document_masker.mask_document(content_list)

    if not mask_result["success"]:
        raise Exception(f"脱敏处理失败: {mask_result.get('message', '未知错误')}")

    # 构建脱敏后的块
    masked_blocks = []
    masking_records = []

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
            entities_in_block=[],  # 需要从masking_info中提取
            original_content=original_block.content
        )
        masked_blocks.append(masked_block)

    # 构建脱敏记录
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

    # 构建脱敏统计
    masking_stats = {
        "total_entities_found": mask_result["total_entities"],
        "total_entities_masked": mask_result["total_entities"],
        "entities_by_type": {},  # 需要统计
        "blocks_processed": len(content_list),
        "blocks_modified": sum(1 for block in masked_blocks if block.has_sensitive_data),
        "masking_duration": 0.0  # 从日志中获取
    }

    # 统计实体类型
    for record in masking_records:
        entity_type = record.entity_type
        masking_stats["entities_by_type"][entity_type] = \
            masking_stats["entities_by_type"].get(entity_type, 0) + 1

    return MaskingResult(
        success=True,
        masked_blocks=masked_blocks,
        masking_records=masking_records,
        masking_stats=masking_stats,
        document_info=parsed_document.document_info
    )



def build_docx_masking_result(parsed_document) -> MaskingResult:
    """为DOCX原地脱敏构建MaskingResult"""
    doc_info = dict(parsed_document.document_info)
    entities = doc_info.get("docx_entities", []) or []

    masked_blocks = []
    run_index_to_block_id = {}

    for block in parsed_document.document_blocks:
        run_index = block.metadata.get("run_index")
        block_entities = [e for e in entities if e.get("run_index") == run_index]
        entity_ids = [e.get("entity_id") for e in block_entities if e.get("entity_id")]

        masked_block = MaskedBlock(
            block_id=block.block_id,
            block_type=block.block_type,
            processing_type=block.processing_type,
            masked_content=block.content,
            original_content=block.metadata.get("original_text", ""),
            has_sensitive_data=bool(block_entities),
            entities_in_block=entity_ids,
            metadata=block.metadata,
            confidence=block.confidence,
        )
        masked_blocks.append(masked_block)
        if run_index is not None:
            run_index_to_block_id[run_index] = block.block_id

    masking_records = []
    entities_by_type: Dict[str, int] = {}

    for entity in entities:
        entity_type = entity.get("entity_type", "")
        entities_by_type[entity_type] = entities_by_type.get(entity_type, 0) + 1

        run_index = entity.get("run_index")
        block_id = run_index_to_block_id.get(run_index, "")
        start, end = entity.get("position", (0, 0))

        record = MaskingRecord(
            entity_id=entity.get("entity_id", ""),
            entity_type=entity_type,
            block_id=block_id,
            original_text=entity.get("original_text", ""),
            masked_text=entity.get("masking_token", ""),
            text_position={"start": start, "end": end},
            confidence=entity.get("confidence", 1.0),
        )
        masking_records.append(record)

    masking_stats = {
        "total_entities_found": len(entities),
        "total_entities_masked": len(entities),
        "entities_by_type": entities_by_type,
        "blocks_processed": len(parsed_document.document_blocks),
        "blocks_modified": sum(1 for block in masked_blocks if block.has_sensitive_data),
        "masking_duration": 0.0,
    }

    return MaskingResult(
        success=True,
        masked_blocks=masked_blocks,
        masking_records=masking_records,
        masking_stats=masking_stats,
        document_info=doc_info,
    )


async def generate_api_response(masking_result, file_id: str, file_manager: FileManager) -> ApiResponse:
    """
    生成API响应

    Args:
        masking_result: 脱敏结果
        file_id: 文件ID
        file_manager: 文件管理器

    Returns:
        ApiResponse: 标准化响应
    """
    # 使用输出管理器生成所有输出格式
    from pathlib import Path
    output_base_dir = Path("data/outputs")
    output_manager = OutputManager(output_base_dir)

    # 获取原始文件信息
    file_info = await file_manager.get_file_info(file_id)
    original_filename = file_info.get("original_filename") if file_info else None

    print(f"📝 准备生成输出文件，file_id: {file_id}")
    print(f"📝 原始文件名: {original_filename}")
    print(f"📝 脱敏块数量: {len(masking_result.masked_blocks)}")
    logger.info(f"📝 准备生成输出文件，file_id: {file_id}")

    # 生成所有输出文件
    output_manager = OutputManager(output_base_dir)
    output_files = output_manager.generate_outputs(
        masking_result, file_id, original_filename
    )

    print(f"📝 生成的输出文件: {output_files}")
    logger.info(f"📝 生成的输出文件: {output_files}")

    # 读取生成的脱敏文档内容用于API响应
    masked_content = ""
    document_type = output_files.get("document_type", "markdown")

    print(f"📝 文档类型: {document_type}")
    logger.info(f"📝 文档类型: {document_type}")

    if "masked_document" in output_files:
        try:
            if document_type == "image":
                # 图像类型：返回文件路径或base64编码
                masked_content = f"图像文件路径: {output_files.get('output_path', output_files['masked_document'])}"
                # 如果需要返回base64编码的图像，可以在这里处理
            elif document_type == "pdf":
                # PDF类型：返回文件路径，不尝试读取二进制内容
                file_path = output_files.get('output_path', output_files['masked_document'])
                masked_content = f"PDF文件已生成: {file_path}"
                print(f"📝 PDF文件路径: {file_path}")
                logger.info(f"📝 PDF文件路径: {file_path}")
            elif document_type == "word":
                # Word类型：返回生成文件路径供下载
                file_path = output_files.get('output_path', output_files['masked_document'])
                masked_content = f"Word文件已生成: {file_path}"
                print(f"📝 Word文件路径: {file_path}")
                logger.info(f"📝 Word文件路径: {file_path}")
            else:
                # 文本类型：返回markdown内容
                file_path = output_files.get('output_path', output_files['masked_document'])
                with open(file_path, 'r', encoding='utf-8') as f:
                    masked_content = f.read()
        except Exception as e:
            print(f"❌ 读取脱敏文档失败: {str(e)}")
            logger.warning(f"读取脱敏文档失败: {str(e)}")
    else:
        print("⚠️ 输出文件中没有 masked_document 字段")
        logger.warning("输出文件中没有 masked_document 字段")

    print(f"📝 最终脱敏内容长度: {len(masked_content)}")
    logger.info(f"📝 最终脱敏内容长度: {len(masked_content)}")

    # 构建响应数据
    response_data = {
        "masked_document": masked_content,
        "document_type": document_type,  # 添加文档类型信息
        "masking_info": {record.entity_id: record.to_dict()
                        for record in masking_result.masking_records},
        "processing_report": f"成功处理 {len(masking_result.masked_blocks)} 个文档块，"
                           f"发现并脱敏 {len(masking_result.masking_records)} 个敏感实体 "
                           f"(处理类型: {document_type})",

        "statistics": {
            "total_entities_masked": masking_result.masking_stats["total_entities_masked"],
            "processing_time": masking_result.masking_stats.get("masking_duration", 0.0),
            "document_pages": masking_result.document_info.get("total_pages", 1),
            "entities_by_type": masking_result.masking_stats["entities_by_type"],
            "processing_method": masking_result.document_info.get("processing_method", "unknown")
        },

        "file_info": {
            "expires_at": file_info["expires_at"] if file_info else "",
            "expires_in_minutes": file_info["expires_in_seconds"] // 60 if file_info else 0,
            "output_files": output_files,  # 添加生成的文件路径
            "download_urls": {
                "masked_document": f"/api/v1/download/{file_id}/masked.md",
                "masking_info": f"/api/v1/download/{file_id}/info.json",
                "report": f"/api/v1/download/{file_id}/report.txt",
                "statistics": f"/api/v1/download/{file_id}/statistics.json"
            }
        }
    }

    return ApiResponse(
        success=True,
        message="文档脱敏成功",
        data=response_data,
        warnings=masking_result.warnings
    )
