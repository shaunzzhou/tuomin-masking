"""
智能路由器模块
实现双轨处理策略的智能路由选择
"""

import os
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path

from ..pdf.docling import DoclingDocumentParser
from ..pdf.paddle_ocr import PaddleOCRDocumentParser
from ..image.ocr_parser import PaddleOCRImageParser
from ...core.schemas import ParsedDocument, DocumentBlock

try:
    from ..office.docx_masker import DocxMaskingEngine
except ImportError:  # pragma: no cover - optional dependency
    DocxMaskingEngine = None

logger = logging.getLogger(__name__)


class ProcessingRouter:
    """处理器智能路由选择器"""

    def __init__(self):
        """初始化路由器"""
        self.docling_parser = DoclingDocumentParser()
        self.paddle_ocr_parser = PaddleOCRDocumentParser()
        self.paddle_ocr_image_parser = PaddleOCRImageParser()
        if DocxMaskingEngine is not None:
            try:
                self.docx_masking_engine = DocxMaskingEngine()
            except Exception as exc:  # pragma: no cover - runtime safeguard
                logger.warning(f"DOCX脱敏引擎初始化失败: {exc}")
                self.docx_masking_engine = None
        else:
            self.docx_masking_engine = None
        self.confidence_threshold = float(os.getenv("CONFIDENCE_THRESHOLD", "0.8"))

        # 选择首选的处理器
        self.preferred_processor = os.getenv("PREFERRED_PDF_PROCESSOR", "paddle_ocr").lower()  # paddle_ocr, docling



    async def route_document(self, file_path: str) -> ParsedDocument:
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
            return await self._route_pdf_processing(file_path)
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



    async def _route_pdf_processing(self, file_path: str) -> ParsedDocument:
        """
        PDF文件智能路由处理

        Args:
            file_path: PDF文件路径
            output_dir: 输出目录

        Returns:
            ParsedDocument: 处理结果
        """

        # 根据首选处理器进行路由
        if self.preferred_processor == "paddle_ocr":
            return await self._try_paddle_ocr_with_fallback(file_path)
        elif self.preferred_processor == "docling":
            return await self._try_docling_with_fallback(file_path)



    async def _try_paddle_ocr_with_fallback(self, file_path: str) -> ParsedDocument:
        """
        尝试PaddleOCR处理, 失败时降级到其他方法
        """
        try:
            if self.paddle_ocr_parser.validate_config():
                logger.info("使用PaddleOCR API处理PDF文件")
                parsed_doc = await self.paddle_ocr_parser.parse_document(file_path)

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"PaddleOCR解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("PaddleOCR解析质量满足要求, 使用PaddleOCR结果")
                    return parsed_doc
                else:
                    logger.warning("PaddleOCR解析质量不满足要求,降级到Docling")

        except Exception as e:
            logger.warning(f"PaddleOCR API处理失败, 降级到Docling: {str(e)}")

        # 降级到Docling
        return await self._try_docling_with_fallback(file_path)



    async def _try_docling_with_fallback(self, file_path: str) -> ParsedDocument:
        """
        尝试Docling处理
        """
        try:
            if self.docling_parser.validate_config():
                logger.info("使用Docling API处理PDF文件")
                parsed_doc = await self.docling_parser.parse_document(file_path)

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"Docling解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("Docling解析质量满足要求, 使用Docling结果")
                    return parsed_doc
                else:
                    logger.warning("Docling解析质量不满足要求")

        except Exception as e:
            logger.warning(f"Docling API处理失败: {str(e)}")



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
                print(f"PaddleOCR图像解析完成, 识别到{len(parsed_doc.document_blocks)}个文本块")

                # 评估处理质量
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                logger.info(f"PaddleOCR图像解析质量评分: {quality_score:.2f}")
                print(f"图像解析质量评分: {quality_score:.2f}")

                if quality_score >= self.confidence_threshold:
                    logger.info("PaddleOCR图像解析质量满足要求，使用解析结果")
                    print("解析质量满足要求, 使用PaddleOCR图像解析结果")
                    return parsed_doc
                else:
                    logger.warning(f"PaddleOCR图像解析质量不满足要求(阈值: {self.confidence_threshold})，降级到通用处理")
                    print(f"解析质量不满足要求(阈值: {self.confidence_threshold})，降级处理")

        except Exception as e:
            logger.warning(f"PaddleOCR图像解析器处理失败, 降级到通用处理: {str(e)}")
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
                warnings=["图像文件需要OCR处理, 建议使用PaddleOCR"]
            )

        except Exception as e:
            logger.error(f"图像文件处理失败: {str(e)}")
            raise



    async def _process_office_file(self, file_path: str) -> ParsedDocument:
        """
        处理Office文件 (DOCX、PPTX等)

        Args:
            file_path: Office文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        if not self.docx_masking_engine:
            raise NotImplementedError("DOCX处理未启用，请安装python-docx后重试")

        logger.info("处理Office文件 - 使用DOCX脱敏引擎")

        try:
            masking_result = self.docx_masking_engine.mask_document(file_path)
        except Exception as exc:
            logger.error(f"DOCX解析或脱敏失败: {exc}")
            raise

        document_blocks: List[DocumentBlock] = []
        for idx, run_slice in enumerate(masking_result.extraction.runs):
            masked_text = run_slice.run.text or ""
            if not masked_text.strip():
                continue

            metadata = {
                "container": run_slice.container,
                **run_slice.metadata,
                "original_text": run_slice.text,
                "run_index": idx,
            }

            block = DocumentBlock(
                block_id=f"docx_run_{idx}",
                block_type="paragraph",
                processing_type="text",
                content=masked_text,
                level=0,
                confidence=1.0,
                metadata=metadata,
            )
            document_blocks.append(block)

        document_info = {
            "file_type": "docx",
            "processing_method": "docx",
            "original_filename": Path(file_path).name,
            "docx_entities": masking_result.masking_info,
            "docx_document": masking_result.extraction.document,
        }

        processing_stats = {
            "total_blocks": len(document_blocks),
            "text_extraction_confidence": 1.0,
            "total_entities": len(masking_result.masking_info),
        }

        return ParsedDocument(
            success=True,
            document_blocks=document_blocks,
            document_info=document_info,
            processing_stats=processing_stats,
            warnings=[],
        )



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
            strategy["recommended_processor"] = "paddle_ocr" if strategy["docling_available"] else "docling"
            strategy["fallback_processor"] = "docling"
        elif file_type == "image":
            strategy["recommended_processor"] = "paddle_ocr_image" if strategy["paddle_ocr_image_available"] else "paddle_ocr"
            strategy["fallback_processor"] = "paddle_ocr" if strategy["paddle_ocr_available"] else "image_fallback"
            strategy["processing_type"] = "image"
            strategy["ocr_engine"] = "paddle_ocr_image"
            strategy["supported_formats"] = self.paddle_ocr_image_parser.get_supported_formats()
        elif file_type in ["docx", "pptx"]:
            strategy["recommended_processor"] = "docx" if self.docx_masking_engine else "unsupported"
            strategy["docx_available"] = self.docx_masking_engine is not None
        else:
            strategy["recommended_processor"] = "unsupported"

        return strategy
