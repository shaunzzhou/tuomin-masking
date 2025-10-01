"""
智能路由器模块
实现双轨处理策略的智能路由选择
"""

import os
import logging
from typing import Dict, Any, Optional
from pathlib import Path

from ..pdf.docling import DoclingDocumentParser
from ..pdf.paddle_ocr import PaddleOCRDocumentParser
from ..image.ocr_parser import PaddleOCRImageParser
from ..legacy.pdf2md import process_pdf_file
from ...core.schemas import ParsedDocument, DocumentBlock

logger = logging.getLogger(__name__)


class ProcessingRouter:
    """处理器智能路由选择器"""

    def __init__(self):
        """初始化路由器"""
        self.docling_parser = DoclingDocumentParser()
        self.paddle_ocr_parser = PaddleOCRDocumentParser()
        self.paddle_ocr_image_parser = PaddleOCRImageParser()
        self.confidence_threshold = float(os.getenv("CONFIDENCE_THRESHOLD", "0.8"))

        # 选择首选的处理器
        self.preferred_processor = os.getenv("PREFERRED_PDF_PROCESSOR", "paddle_ocr").lower()  # paddle_ocr, docling, magic_pdf

    async def route_document(self, file_path: str, output_dir: str) -> ParsedDocument:
        """
        智能路由文档处理

        Args:
            file_path: 文件路径
            output_dir: 输出目录

        Returns:
            ParsedDocument: 标准化处理结果
        """
        file_path_obj = Path(file_path)
        file_type = self._detect_file_type(file_path_obj)

        logger.info(f"文件类型检测: {file_path_obj.name} -> {file_type}")

        if file_type == "pdf":
            return await self._route_pdf_processing(file_path, output_dir)
        elif file_type == "image":
            return await self._process_image_file(file_path)
        elif file_type in ["docx", "pptx"]:
            return await self._process_office_file(file_path)
        else:
            raise ValueError(f"不支持的文件格式: {file_type}")

    def _detect_file_type(self, file_path: Path) -> str:
        """
        检测文件类型

        Args:
            file_path: 文件路径

        Returns:
            str: 文件类型
        """
        extension = file_path.suffix.lower()
        type_mapping = {
            '.pdf': 'pdf',
            '.docx': 'docx',
            '.pptx': 'pptx',
            '.jpg': 'image',
            '.jpeg': 'image',
            '.png': 'image',
            '.bmp': 'image',
            '.tiff': 'image'
        }
        return type_mapping.get(extension, 'unknown')

    async def _route_pdf_processing(self, file_path: str, output_dir: str) -> ParsedDocument:
        """
        PDF文件智能路由处理

        Args:
            file_path: PDF文件路径
            output_dir: 输出目录

        Returns:
            ParsedDocument: 处理结果
        """
        # 根据配置选择首选处理器
        force_magic_pdf = os.getenv("FORCE_MAGIC_PDF", "false").lower() == "true"

        if force_magic_pdf:
            logger.info("强制使用magic-pdf处理PDF文件")
            return await self._process_with_magic_pdf(file_path, output_dir)

        # 根据首选处理器进行路由
        if self.preferred_processor == "paddle_ocr":
            return await self._try_paddle_ocr_with_fallback(file_path, output_dir)
        elif self.preferred_processor == "docling":
            return await self._try_docling_with_fallback(file_path, output_dir)
        else:  # magic_pdf
            return await self._process_with_magic_pdf(file_path, output_dir)

    async def _try_paddle_ocr_with_fallback(self, file_path: str, output_dir: str) -> ParsedDocument:
        """
        尝试PaddleOCR处理，失败时降级到其他方法
        """
        try:
            if self.paddle_ocr_parser.validate_config():
                logger.info("使用PaddleOCR API处理PDF文件")
                parsed_doc = await self.paddle_ocr_parser.parse_document(file_path)

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"PaddleOCR解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("PaddleOCR解析质量满足要求，使用PaddleOCR结果")
                    return parsed_doc
                else:
                    logger.warning("PaddleOCR解析质量不满足要求，降级到Docling")

        except Exception as e:
            logger.warning(f"PaddleOCR API处理失败，降级到Docling: {str(e)}")

        # 降级到Docling
        return await self._try_docling_with_fallback(file_path, output_dir)

    async def _try_docling_with_fallback(self, file_path: str, output_dir: str) -> ParsedDocument:
        """
        尝试Docling处理，失败时降级到magic-pdf
        """
        try:
            if self.docling_parser.validate_config():
                logger.info("使用Docling API处理PDF文件")
                parsed_doc = await self.docling_parser.parse_document(file_path)

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"Docling解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("Docling解析质量满足要求，使用Docling结果")
                    return parsed_doc
                else:
                    logger.warning("Docling解析质量不满足要求，降级到magic-pdf")

        except Exception as e:
            logger.warning(f"Docling API处理失败，降级到magic-pdf: {str(e)}")

        # 最终降级到magic-pdf处理
        return await self._process_with_magic_pdf(file_path, output_dir)

    async def _process_with_magic_pdf(self, file_path: str, output_dir: str) -> ParsedDocument:
        """
        使用magic-pdf处理PDF

        Args:
            file_path: PDF文件路径
            output_dir: 输出目录

        Returns:
            ParsedDocument: 转换后的标准格式
        """
        logger.info("使用magic-pdf处理PDF文件")

        try:
            # 调用现有的magic-pdf处理函数
            pdf_result = process_pdf_file(file_path, output_dir)

            if not pdf_result['success']:
                raise Exception(f"magic-pdf处理失败: {pdf_result['message']}")

            # 转换为标准ParsedDocument格式
            return self._convert_magic_pdf_result(pdf_result, file_path)

        except Exception as e:
            logger.error(f"magic-pdf处理失败: {str(e)}")
            raise

    def _convert_magic_pdf_result(self, pdf_result: Dict[str, Any], file_path: str) -> ParsedDocument:
        """
        将magic-pdf结果转换为标准ParsedDocument格式

        Args:
            pdf_result: magic-pdf处理结果
            file_path: 原始文件路径

        Returns:
            ParsedDocument: 标准格式
        """
        try:
            # 获取content_list
            content_list = pdf_result.get('content_list_content', [])

            # 转换为DocumentBlock列表
            document_blocks = []
            for i, content_item in enumerate(content_list):
                if isinstance(content_item, dict):
                    block_type = content_item.get('type', 'paragraph')
                    content = content_item.get('content', '')
                    level = content_item.get('level', 0)
                elif isinstance(content_item, str):
                    # 如果是字符串，当作paragraph处理
                    block_type = 'paragraph'
                    content = content_item
                    level = 0
                else:
                    continue

                # 根据内容特征判断处理类型
                processing_type = self._determine_processing_type_from_content(
                    content, block_type
                )

                block = DocumentBlock(
                    block_id=f"block_{i+1}",
                    block_type=block_type,
                    processing_type=processing_type,
                    content=content,
                    level=level,
                    confidence=0.7,  # magic-pdf默认置信度
                    metadata={
                        "source": "magic-pdf",
                        "original_index": i
                    }
                )
                document_blocks.append(block)

            # 构建文档信息
            document_info = {
                "total_pages": pdf_result.get('total_pages', 1),
                "file_type": "pdf",
                "processing_method": "magic_pdf",
                "original_filename": os.path.basename(file_path)
            }

            # 构建处理统计
            processing_stats = {
                "total_blocks": len(document_blocks),
                "parse_duration": 0.0,  # magic-pdf不提供时间统计
                "text_extraction_confidence": 0.7  # 默认置信度
            }

            return ParsedDocument(
                success=True,
                document_blocks=document_blocks,
                document_info=document_info,
                processing_stats=processing_stats,
                warnings=[]
            )

        except Exception as e:
            logger.error(f"转换magic-pdf结果失败: {str(e)}")
            raise Exception(f"转换处理结果失败: {str(e)}")

    def _determine_processing_type_from_content(self, content: str, block_type: str) -> str:
        """
        根据内容特征判断处理类型

        Args:
            content: 文本内容
            block_type: 块类型

        Returns:
            str: "text"或"image"
        """
        # 如果是图像类型，使用图像处理
        if block_type in ["image", "figure", "chart"]:
            return "image"

        # 如果文本过短或包含特殊字符，可能是OCR错误，使用图像处理
        if len(content.strip()) < 10:
            return "image"

        # 如果包含大量特殊字符，可能是表格或图表，使用图像处理
        special_char_ratio = sum(1 for c in content if not c.isalnum() and not c.isspace()) / len(content)
        if special_char_ratio > 0.3:
            return "image"

        # 默认使用文本处理
        return "text"

    async def _process_image_file(self, file_path: str) -> ParsedDocument:
        """
        处理图像文件 - 使用专用的PaddleOCR图像解析器

        Args:
            file_path: 图像文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        logger.info("使用PaddleOCR图像解析器处理图像文件")
        print(f"开始处理图像文件: {os.path.basename(file_path)}")

        try:
            # 优先使用专用的PaddleOCR图像解析器
            if self.paddle_ocr_image_parser.validate_config():
                logger.info("使用PaddleOCR图像API处理图像文件")
                print("使用专用PaddleOCR图像解析器...")

                parsed_doc = await self.paddle_ocr_image_parser.parse_image(file_path)
                print(f"PaddleOCR图像解析完成，识别到{len(parsed_doc.document_blocks)}个文本块")

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"PaddleOCR图像解析质量评分: {quality_score:.2f}")
                print(f"图像解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("PaddleOCR图像解析质量满足要求，使用解析结果")
                    print("解析质量满足要求，使用PaddleOCR图像解析结果")
                    return parsed_doc
                else:
                    logger.warning(f"PaddleOCR图像解析质量不满足要求(阈值: {self.confidence_threshold})，降级到通用处理")
                    print(f"解析质量不满足要求(阈值: {self.confidence_threshold})，降级处理")

        except Exception as e:
            logger.warning(f"PaddleOCR图像解析器处理失败，降级到通用处理: {str(e)}")
            print(f"PaddleOCR图像解析器处理失败: {str(e)}")

        # 降级到通用PaddleOCR处理器
        try:
            if self.paddle_ocr_parser.validate_config():
                print("降级到通用PaddleOCR处理器")
                logger.info("降级到通用PaddleOCR处理器")
                return await self.paddle_ocr_parser.parse_document(file_path)
        except Exception as e:
            logger.warning(f"通用PaddleOCR处理失败: {str(e)}")
            print(f"通用PaddleOCR处理失败: {str(e)}")

        # 最终降级到简单图像处理（作为备用）
        print("使用简单图像处理作为最终备用方案")
        return await self._process_image_fallback(file_path)

    async def _process_image_fallback(self, file_path: str) -> ParsedDocument:
        """
        图像处理降级方案

        Args:
            file_path: 图像文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        logger.info("使用简单图像处理作为备用方案")

        try:
            # 创建单个图像块，标记为需要图像处理
            block = DocumentBlock(
                block_id="image_block_1",
                block_type="image",
                processing_type="image",
                content="",  # 图像文件没有直接文本内容
                coordinates={
                    "page": 1,
                    "x": 0.0,
                    "y": 0.0,
                    "width": 1.0,
                    "height": 1.0
                },
                confidence=1.0,
                metadata={
                    "source": "image_file_fallback",
                    "file_path": file_path,
                    "requires_ocr": True
                }
            )

            document_info = {
                "total_pages": 1,
                "file_type": "image",
                "processing_method": "image_fallback",
                "original_filename": os.path.basename(file_path)
            }

            processing_stats = {
                "total_blocks": 1,
                "parse_duration": 0.0,
                "text_extraction_confidence": 0.0
            }

            return ParsedDocument(
                success=True,
                document_blocks=[block],
                document_info=document_info,
                processing_stats=processing_stats,
                warnings=["图像文件需要OCR处理，建议使用PaddleOCR"]
            )

        except Exception as e:
            logger.error(f"图像文件处理失败: {str(e)}")
            raise

    async def _process_office_file(self, file_path: str) -> ParsedDocument:
        """
        处理Office文件（DOCX、PPTX等）

        Args:
            file_path: Office文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        logger.info("处理Office文件")

        try:
            # 尝试使用Docling API处理Office文件
            if self.docling_parser.validate_config():
                return await self.docling_parser.parse_document(file_path)
            else:
                raise Exception("Docling API未配置，无法处理Office文件")

        except Exception as e:
            logger.error(f"Office文件处理失败: {str(e)}")
            raise Exception(f"Office文件处理不支持: {str(e)}")

    def _evaluate_parsing_quality(self, parsed_doc: ParsedDocument) -> float:
        """
        评估解析质量

        Args:
            parsed_doc: 解析结果

        Returns:
            float: 质量评分(0.0-1.0)
        """
        if not parsed_doc.success:
            return 0.0

        # 基础置信度
        base_confidence = parsed_doc.processing_stats.get("text_extraction_confidence", 0.5)

        # 内容质量评分
        content_score = self._evaluate_content_quality(parsed_doc.document_blocks)

        # 结构完整性评分
        structure_score = self._evaluate_structure_completeness(parsed_doc.document_blocks)

        # 综合评分(权重分配)
        final_score = (
            base_confidence * 0.4 +
            content_score * 0.4 +
            structure_score * 0.2
        )

        return min(1.0, max(0.0, final_score))

    def _evaluate_content_quality(self, blocks: list) -> float:
        """评估内容质量"""
        if not blocks:
            return 0.0

        total_chars = 0
        valid_chars = 0

        for block in blocks:
            content = block.content
            total_chars += len(content)

            # 计算有效字符（字母、数字、中文字符）
            valid_chars += sum(1 for c in content if c.isalnum() or '\u4e00' <= c <= '\u9fff')

        # 有效字符比例
        if total_chars == 0:
            return 0.0

        return valid_chars / total_chars

    def _evaluate_structure_completeness(self, blocks: list) -> float:
        """评估结构完整性"""
        if not blocks:
            return 0.0

        # 检查是否有不同类型的块
        block_types = set(block.block_type for block in blocks)
        type_diversity = len(block_types) / 5  # 假设最多5种类型

        # 检查是否有层级结构
        has_hierarchy = any(block.level > 0 for block in blocks if hasattr(block, 'level'))

        # 综合评分
        structure_score = min(1.0, type_diversity + (0.2 if has_hierarchy else 0.0))

        return structure_score

    def get_routing_strategy(self, file_path: str) -> Dict[str, Any]:
        """
        获取文件的路由策略信息

        Args:
            file_path: 文件路径

        Returns:
            Dict: 路由策略信息
        """
        file_path_obj = Path(file_path)
        file_type = self._detect_file_type(file_path_obj)

        strategy = {
            "file_type": file_type,
            "confidence_threshold": self.confidence_threshold,
            "docling_available": self.docling_parser.validate_config(),
            "paddle_ocr_available": self.paddle_ocr_parser.validate_config(),
            "paddle_ocr_image_available": self.paddle_ocr_image_parser.validate_config()
        }

        if file_type == "pdf":
            strategy["recommended_processor"] = "docling" if strategy["docling_available"] else "magic_pdf"
            strategy["fallback_processor"] = "magic_pdf"
        elif file_type == "image":
            strategy["recommended_processor"] = "paddle_ocr_image" if strategy["paddle_ocr_image_available"] else "paddle_ocr"
            strategy["fallback_processor"] = "paddle_ocr" if strategy["paddle_ocr_available"] else "image_fallback"
            strategy["processing_type"] = "image"
            strategy["ocr_engine"] = "paddle_ocr_image"
            strategy["supported_formats"] = self.paddle_ocr_image_parser.get_supported_formats()
        elif file_type in ["docx", "pptx"]:
            strategy["recommended_processor"] = "docling" if strategy["docling_available"] else "unsupported"
        else:
            strategy["recommended_processor"] = "unsupported"

        return strategy