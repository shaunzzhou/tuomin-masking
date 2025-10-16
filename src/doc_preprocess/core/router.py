"""处理器智能路由选择器."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List

from src.core.settings import AppSettings, get_settings
from ..pdf.docling import DoclingDocumentParser
from ..pdf.layout_pdf import LayoutPDFParser
from ..pdf.paddle_ocr import PaddleOCRDocumentParser
from ..image.ocr_parser import PaddleOCRImageParser
from ...core.schemas import ParsedDocument, DocumentBlock

try:
    from ..docx.docx_structure import DocxStructureExtractor
except ImportError:  # pragma: no cover - optional dependency
    DocxStructureExtractor = None

try:
    from ..pptx.pptx_structure import PptxStructureExtractor
except ImportError:  # pragma: no cover - optional dependency
    PptxStructureExtractor = None

logger = logging.getLogger(__name__)


class ProcessingRouter:
    """根据文件类型自动选择解析器."""

    def __init__(self, settings: AppSettings | None = None):
        self.settings = settings or get_settings()
        self.docling_parser = DoclingDocumentParser(self.settings)
        self.paddle_ocr_parser = PaddleOCRDocumentParser(self.settings)
        self.paddle_ocr_image_parser = PaddleOCRImageParser(self.settings)
        self.layout_pdf_parser = LayoutPDFParser()
        if DocxStructureExtractor is None:
            logger.warning("未安装python-docx，DOCX解析将不可用")
            self.docx_extractor = None
        else:
            try:
                self.docx_extractor = DocxStructureExtractor()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("DOCX解析器初始化失败: %s", exc)
                self.docx_extractor = None

        if PptxStructureExtractor is None:
            logger.warning("未安装python-pptx，PPTX解析将不可用")
            self.pptx_extractor = None
        else:
            try:
                self.pptx_extractor = PptxStructureExtractor()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("PPTX解析器初始化失败: %s", exc)
                self.pptx_extractor = None

        self.confidence_threshold = self.settings.confidence_threshold
        self.preferred_processor = self.settings.preferred_pdf_processor

    async def route_document(self, file_path: str) -> ParsedDocument:
        file_path_obj = Path(file_path)
        file_type = self._detect_file_type(file_path_obj)
        logger.info("文件类型检测: %s -> %s", file_path_obj.name, file_type)

        if file_type == "pdf":
            return await self._route_pdf_processing(file_path)
        if file_type == "image":
            return await self._process_image_file(file_path)
        if file_type == "docx":
            return await self._process_docx_file(file_path)
        if file_type == "pptx":
            return await self._process_pptx_file(file_path)
        raise ValueError(f"不支持的文件格式: {file_type}")

    def _detect_file_type(self, file_path: Path) -> str:
        extension = file_path.suffix.lower()
        type_mapping = {
            '.pdf': 'pdf',
            '.docx': 'docx',
            '.pptx': 'pptx',
            '.jpg': 'image',
            '.jpeg': 'image',
            '.png': 'image',
            '.bmp': 'image',
            '.tiff': 'image',
        }
        return type_mapping.get(extension, 'unknown')

    async def _route_pdf_processing(self, file_path: str) -> ParsedDocument:
        # Always attempt layout/PyMuPDF first unless explicitly forced otherwise.
        layout_doc: ParsedDocument | None = None
        try:
            layout_doc = await self._process_with_layout_pdf(file_path)
            if self._layout_doc_has_text(layout_doc):
                logger.info("layout_pdf解析结果可用，直接返回")
                return layout_doc
            logger.info("layout_pdf解析缺少文本，尝试PaddleOCR处理")
        except Exception as exc:  # noqa: BLE001
            logger.warning("layout_pdf解析失败：%s", exc)

        # If preferred processor explicitly set to paddle or layout doc lacked text, try paddle.
        try:
            paddle_doc = await self._try_paddle_ocr(file_path)
            if paddle_doc:
                return paddle_doc
        except Exception as exc:  # noqa: BLE001
            logger.warning("PaddleOCR 处理失败，尝试 Docling: %s", exc)

        # Finally attempt Docling.
        return await self._try_docling(file_path)

    async def _try_paddle_ocr(self, file_path: str) -> ParsedDocument | None:
        if not self.paddle_ocr_parser.validate_config():
            logger.info("PaddleOCR配置无效，跳过该解析器")
            return None

        logger.info("尝试使用PaddleOCR处理PDF文件")
        parsed_doc = await self.paddle_ocr_parser.parse_document(file_path)
        quality_score = self._evaluate_parsing_quality(parsed_doc)
        logger.info("PaddleOCR解析质量评分: %.2f", quality_score)
        if quality_score >= self.confidence_threshold:
            logger.info("PaddleOCR解析质量满足要求，使用PaddleOCR结果")
            return parsed_doc
        logger.warning("PaddleOCR解析质量不足，尝试Docling")
        return None

    async def _try_docling(self, file_path: str) -> ParsedDocument:
        if not self.docling_parser.validate_config():
            raise Exception("Docling API配置不完整，无法降级")

        logger.info("使用Docling API处理PDF文件")
        parsed_doc = await self.docling_parser.parse_document(file_path)
        quality_score = self._evaluate_parsing_quality(parsed_doc)
        logger.info("Docling解析质量评分: %.2f", quality_score)
        if quality_score >= self.confidence_threshold:
            logger.info("Docling解析质量满足要求，使用Docling结果")
            return parsed_doc
        logger.warning("Docling解析质量不足，返回解析结果供后续处理")
        return parsed_doc

    async def _process_with_layout_pdf(self, file_path: str) -> ParsedDocument:
        logger.info("使用layout_pdf解析器处理PDF文件")
        parsed = self.layout_pdf_parser.parse_document(file_path)
        return parsed

    def _layout_doc_has_text(self, parsed_document: ParsedDocument | None) -> bool:
        if not parsed_document or not parsed_document.success:
            return False
        stats = parsed_document.processing_stats or {}
        if stats.get("text_blocks"):
            return True
        for block in parsed_document.document_blocks:
            if block.processing_type == "text" and block.content and block.content.strip():
                return True
        return False

    async def _process_image_file(self, file_path: str) -> ParsedDocument:
        logger.info("使用PaddleOCR图像解析器处理图像文件")
        if self.paddle_ocr_image_parser.validate_config():
            try:
                parsed_doc = await self.paddle_ocr_image_parser.parse_image(file_path)
                quality_score = self._evaluate_parsing_quality(parsed_doc)
                if quality_score >= self.confidence_threshold:
                    return parsed_doc
                logger.warning("PaddleOCR图像解析质量不满足要求，降级到通用处理")
            except Exception as exc:  # noqa: BLE001
                logger.warning("图像OCR处理失败，降级到通用处理: %s", exc)

        if self.paddle_ocr_parser.validate_config():
            try:
                return await self.paddle_ocr_parser.parse_document(file_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning("通用PaddleOCR处理失败: %s", exc)

        return await self._process_image_fallback(file_path)

    async def _process_image_fallback(self, file_path: str) -> ParsedDocument:
        block = DocumentBlock(
            block_id="image_block_1",
            block_type="image",
            processing_type="image",
            content="",
            coordinates={"page": 1, "x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
            confidence=1.0,
            metadata={
                "source": "image_file_fallback",
                "file_path": file_path,
                "requires_ocr": True,
            },
        )

        return ParsedDocument(
            success=True,
            document_blocks=[block],
            document_info={
                "total_pages": 1,
                "file_type": "image",
                "processing_method": "image_fallback",
                "original_filename": Path(file_path).name,
            },
            processing_stats={
                "total_blocks": 1,
                "parse_duration": 0.0,
                "text_extraction_confidence": 0.0,
            },
            warnings=["图像文件需要OCR处理，建议使用PaddleOCR"],
        )

    async def _process_docx_file(self, file_path: str) -> ParsedDocument:
        """
        处理DOCX文件 (Word)

        Args:
            file_path: DOCX文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        if not self.docx_extractor:
            raise NotImplementedError("DOCX处理未启用，请安装python-docx后重试")

        logger.info("处理DOCX文件 - 使用DOCX结构提取器")

        try:
            extraction = self.docx_extractor.extract(file_path)
        except Exception as exc:
            logger.error("DOCX解析失败: %s", exc)
            raise

        document_blocks: List[DocumentBlock] = []
        run_metadata: Dict[int, Dict[str, Any]] = {}
        for idx, run_slice in enumerate(extraction.runs):
            text = run_slice.text or ""
            if not text.strip():
                continue

            metadata = {
                "container": run_slice.container,
                **run_slice.metadata,
                "run_index": idx,
            }

            run_metadata[idx] = {
                "run": run_slice.run,
                "container": run_slice.container,
                "metadata": run_slice.metadata,
            }

            block = DocumentBlock(
                block_id=f"docx_run_{idx}",
                block_type="paragraph",
                processing_type="text",
                content=text,
                level=0,
                confidence=1.0,
                metadata=metadata,
            )
            document_blocks.append(block)

        document_info = {
            "file_type": "docx",
            "processing_method": "docx",
            "original_filename": Path(file_path).name,
            "docx_document": extraction.document,
            "docx_runs": run_metadata,
        }

        processing_stats = {
            "total_blocks": len(document_blocks),
            "text_extraction_confidence": 1.0
        }

        return ParsedDocument(
            success=True,
            document_blocks=document_blocks,
            document_info=document_info,
            processing_stats=processing_stats,
            warnings=[],
        )

    async def _process_pptx_file(self, file_path: str) -> ParsedDocument:
        """
        处理PPTX文件 (PowerPoint)

        Args:
            file_path: PPTX文件路径

        Returns:
            ParsedDocument: 处理结果
        """
        if not self.pptx_extractor:
            raise NotImplementedError("PPTX处理未启用，请安装python-pptx后重试")

        logger.info("处理PPTX文件 - 使用PPTX结构提取器")

        try:
            extraction = self.pptx_extractor.extract(file_path)
        except Exception as exc:
            logger.error("PPTX解析失败: %s", exc)
            raise

        document_blocks: List[DocumentBlock] = []
        run_metadata: Dict[int, Dict[str, Any]] = {}
        for idx, run_slice in enumerate(extraction.runs):
            text_content = run_slice.text or ""
            if not text_content.strip():
                continue

            metadata = {
                "container": run_slice.container,
                **run_slice.metadata,
                "run_index": idx,
            }

            run_metadata[idx] = {
                "run": run_slice.run,
                "container": run_slice.container,
                "metadata": run_slice.metadata,
            }

            block_type = "notes" if run_slice.container == "notes" else "paragraph"
            block = DocumentBlock(
                block_id=f"pptx_run_{idx}",
                block_type=block_type,
                processing_type="text",
                content=text_content,
                level=0,
                confidence=1.0,
                metadata=metadata,
            )
            document_blocks.append(block)

        document_info = {
            "file_type": "pptx",
            "processing_method": "pptx",
            "original_filename": Path(file_path).name,
            "pptx_presentation": extraction.presentation,
            "pptx_runs": run_metadata,
        }

        processing_stats = {
            "total_blocks": len(document_blocks),
            "total_slides": len(extraction.presentation.slides),
            "text_extraction_confidence": 1.0,
        }

        return ParsedDocument(
            success=True,
            document_blocks=document_blocks,
            document_info=document_info,
            processing_stats=processing_stats,
            warnings=[],
        )

    def _evaluate_parsing_quality(self, parsed_doc: ParsedDocument) -> float:
        if not parsed_doc.success:
            return 0.0
        base_confidence = parsed_doc.processing_stats.get("text_extraction_confidence", 0.5)
        content_score = self._evaluate_content_quality(parsed_doc.document_blocks)
        structure_score = self._evaluate_structure_completeness(parsed_doc.document_blocks)
        final_score = base_confidence * 0.4 + content_score * 0.4 + structure_score * 0.2
        return min(1.0, max(0.0, final_score))

    def _evaluate_content_quality(self, blocks: list) -> float:
        if not blocks:
            return 0.0
        total_chars = sum(len(block.content) for block in blocks)
        valid_chars = sum(
            1
            for block in blocks
            for c in block.content
            if c.isalnum() or '\u4e00' <= c <= '\u9fff'
        )
        return valid_chars / total_chars if total_chars else 0.0

    def _evaluate_structure_completeness(self, blocks: list) -> float:
        if not blocks:
            return 0.0
        block_types = {block.block_type for block in blocks}
        return min(1.0, len(block_types) / 5)

