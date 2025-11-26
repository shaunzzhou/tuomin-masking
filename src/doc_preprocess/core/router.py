"""处理器智能路由选择器."""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF

from src.core.settings import AppSettings, get_settings
from src.utils.office_converter import (
    OfficeConversionError,
    convert_to_docx,
    convert_to_pptx,
)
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
        if file_type == "doc":
            return await self._process_doc_file(file_path)
        if file_type == "ppt":
            return await self._process_ppt_file(file_path)
        raise ValueError(f"不支持的文件格式: {file_type}")

    def _detect_file_type(self, file_path: Path) -> str:
        extension = file_path.suffix.lower()
        type_mapping = {
            '.pdf': 'pdf',
            '.docx': 'docx',
            '.doc': 'doc',
            '.pptx': 'pptx',
            '.ppt': 'ppt',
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
            layout_doc = await self._augment_with_image_ocr(layout_doc, file_path)
            if self._layout_doc_has_text(layout_doc) or self._layout_doc_has_image_text(layout_doc):
                logger.info("layout_pdf解析结果可用，直接返回")
                return layout_doc
            logger.info("layout_pdf解析缺少文本，尝试PaddleOCR处理")
        except Exception as exc:  # noqa: BLE001
            logger.warning("layout_pdf解析失败：%s", exc)

        # If preferred processor explicitly set to paddle or layout doc lacked text, try paddle.
        try:
            paddle_doc = await self._try_paddle_ocr(file_path)
            if paddle_doc:
                paddle_doc = await self._augment_with_image_ocr(paddle_doc, file_path)
                if self._layout_doc_has_text(paddle_doc) or self._layout_doc_has_image_text(paddle_doc):
                    return paddle_doc
        except Exception as exc:  # noqa: BLE001
            logger.warning("PaddleOCR 处理失败，尝试 Docling: %s", exc)

        # Finally attempt Docling.
        docling_doc = await self._try_docling(file_path)
        return await self._augment_with_image_ocr(docling_doc, file_path)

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

    async def _augment_with_image_ocr(
            self,
            parsed_document: ParsedDocument | None,
            file_path: str,
    ) -> ParsedDocument | None:
        if not parsed_document or not parsed_document.document_blocks:
            return parsed_document

        image_blocks = [
            block
            for block in parsed_document.document_blocks
            if block.processing_type == "image"
        ]
        if not image_blocks:
            return parsed_document

        try:
            pdf_doc = fitz.open(file_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("无法打开PDF以执行图像OCR: %s", exc)
            return parsed_document

        ocr_cache: Dict[int, Dict[str, Any]] = {}

        try:
            for block in image_blocks:
                metadata = block.metadata or {}
                xref = metadata.get("xref")
                if xref is None:
                    logger.debug("图像块缺少 xref，跳过OCR: %s", block.block_id)
                    continue

                payload = ocr_cache.get(xref)
                if payload is None:
                    materialised = self._materialise_pdf_image(pdf_doc, xref)
                    if not materialised:
                        ocr_cache[xref] = {}
                        continue

                    temp_path, image_info = materialised
                    try:
                        ocr_result = await self.paddle_ocr_image_parser.parse_image(temp_path)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("图像OCR失败(xref=%s): %s", xref, exc)
                        ocr_cache[xref] = {}
                        continue
                    finally:
                        if temp_path and os.path.exists(temp_path):
                            try:
                                os.unlink(temp_path)
                            except OSError:
                                logger.debug("临时OCR图像删除失败: %s", temp_path)

                    text_content, segments, avg_confidence = self._build_image_ocr_payload(ocr_result)
                    if not text_content.strip():
                        ocr_cache[xref] = {}
                        continue

                    payload = {
                        "text": text_content,
                        "segments": segments,
                        "confidence": avg_confidence,
                        "source": "paddle_ocr_image_api",
                        "image_info": {
                            "width": image_info.get("width"),
                            "height": image_info.get("height"),
                            "ext": image_info.get("ext"),
                        },
                    }
                    ocr_cache[xref] = payload
                elif not payload:
                    continue

                updated_metadata = dict(metadata)
                updated_metadata["ocr_text"] = payload["text"]
                updated_metadata["ocr_segments"] = payload["segments"]
                updated_metadata["ocr_source"] = payload["source"]
                updated_metadata["ocr_confidence"] = payload["confidence"]
                updated_metadata.setdefault("image_xref", xref)
                if payload.get("image_info"):
                    updated_metadata["ocr_image_size"] = payload["image_info"]

                if "page_index" not in updated_metadata and block.coordinates:
                    updated_metadata["page_index"] = block.coordinates.get("page")

                block.metadata = updated_metadata
                block.content = payload["text"]
                try:
                    block.confidence = max(float(block.confidence or 0.0), float(payload["confidence"]))
                except (TypeError, ValueError):
                    block.confidence = payload["confidence"]
        finally:
            pdf_doc.close()

        return parsed_document

    def _materialise_pdf_image(
            self,
            pdf_doc: fitz.Document,
            xref: int,
    ) -> Tuple[str, Dict[str, Any]] | None:
        try:
            image_info = pdf_doc.extract_image(xref)
        except Exception as exc:  # noqa: BLE001
            logger.debug("提取PDF图像失败 xref=%s: %s", xref, exc)
            return None

        image_bytes = image_info.get("image")
        if not image_bytes:
            logger.debug("PDF图像提取为空 xref=%s", xref)
            return None

        suffix = image_info.get("ext", "png")
        tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=f".{suffix}")
        try:
            tmp_file.write(image_bytes)
            tmp_file.flush()
        finally:
            tmp_file.close()

        return tmp_file.name, image_info

    def _build_image_ocr_payload(
            self,
            ocr_result: ParsedDocument | None,
    ) -> Tuple[str, List[Dict[str, Any]], float]:
        if not ocr_result or not ocr_result.document_blocks:
            return "", [], 0.0

        segments: List[Dict[str, Any]] = []
        text_parts: List[str] = []
        cursor = 0
        total_confidence = 0.0

        valid_blocks = [
            block
            for block in ocr_result.document_blocks
            if block.content and block.content.strip()
        ]
        if not valid_blocks:
            return "", [], 0.0

        for index, ocr_block in enumerate(valid_blocks):
            text = ocr_block.content.strip()
            start = cursor
            text_parts.append(text)
            cursor += len(text)

            bbox = ocr_block.coordinates or {}
            pixel_bbox = None
            if isinstance(bbox, dict):
                try:
                    x0 = float(bbox.get("x", 0.0))
                    y0 = float(bbox.get("y", 0.0))
                    width = float(bbox.get("width", 0.0))
                    height = float(bbox.get("height", 0.0))
                    pixel_bbox = [x0, y0, x0 + width, y0 + height]
                except (TypeError, ValueError):
                    pixel_bbox = None

            polygon = None
            metadata = ocr_block.metadata or {}
            if metadata.get("original_coordinates"):
                try:
                    polygon = [
                        [float(point[0]), float(point[1])]
                        for point in metadata["original_coordinates"]
                    ]
                except (TypeError, ValueError):
                    polygon = None
                if polygon and not pixel_bbox:
                    xs = [point[0] for point in polygon]
                    ys = [point[1] for point in polygon]
                    pixel_bbox = [min(xs), min(ys), max(xs), max(ys)]

            segments.append(
                {
                    "text": text,
                    "start": start,
                    "end": cursor,
                    "confidence": float(ocr_block.confidence or 0.0),
                    "pixel_bbox": pixel_bbox,
                    "polygon": polygon,
                    "block_id": ocr_block.block_id,
                }
            )

            total_confidence += float(ocr_block.confidence or 0.0)

            if index < len(valid_blocks) - 1:
                text_parts.append("\n")
                cursor += 1

        full_text = "".join(text_parts)
        average_confidence = total_confidence / len(valid_blocks) if valid_blocks else 0.0
        return full_text, segments, average_confidence

    async def _augment_docx_image_blocks(
            self,
            parsed_document: ParsedDocument,
            docx_images: Dict[str, Dict[str, Any]],
    ) -> ParsedDocument:
        if not parsed_document or not parsed_document.document_blocks:
            return parsed_document
        if not docx_images:
            return parsed_document
        if not self.paddle_ocr_image_parser.validate_config():
            logger.info("PaddleOCR未配置，跳过DOCX图像OCR")
            return parsed_document

        ocr_cache: Dict[str, Dict[str, Any]] = {}

        for block in parsed_document.document_blocks:
            if block.processing_type != "image":
                continue

            metadata = block.metadata or {}
            instance_id = metadata.get("image_instance_id")
            if not instance_id:
                continue

            image_payload = docx_images.get(instance_id)
            if not image_payload:
                logger.debug("找不到DOCX图像数据 instance_id=%s", instance_id)
                continue

            cache_key = image_payload.get("rel_id") or instance_id
            payload = ocr_cache.get(cache_key)
            if payload is None:
                payload = await self._run_docx_image_ocr(cache_key, image_payload)
                ocr_cache[cache_key] = payload or {}

            if not payload:
                continue

            updated_metadata = dict(metadata)
            updated_metadata["ocr_text"] = payload["text"]
            updated_metadata["ocr_segments"] = payload["segments"]
            updated_metadata["ocr_source"] = payload["source"]
            updated_metadata["ocr_confidence"] = payload["confidence"]
            updated_metadata.setdefault("image_instance_id", instance_id)
            updated_metadata.setdefault("image_rel_id", image_payload.get("rel_id"))
            if payload.get("image_size"):
                updated_metadata["ocr_image_size"] = payload["image_size"]

            block.metadata = updated_metadata
            block.content = payload["text"]
            try:
                block.confidence = max(float(block.confidence or 0.0), float(payload["confidence"]))
            except (TypeError, ValueError):
                block.confidence = payload["confidence"]

        return parsed_document

    async def _run_docx_image_ocr(
            self,
            cache_key: str,
            image_payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        blob = image_payload.get("blob")
        if not blob:
            logger.debug("DOCX图像OCR跳过：缺少图像数据 cache_key=%s", cache_key)
            return None

        suffix = self._guess_docx_image_suffix(image_payload)
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        try:
            temp_file.write(blob)
            temp_file.flush()
        finally:
            temp_file.close()

        try:
            ocr_result = await self.paddle_ocr_image_parser.parse_image(temp_file.name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("DOCX图像OCR失败 cache_key=%s: %s", cache_key, exc)
            return None
        finally:
            try:
                os.unlink(temp_file.name)
            except OSError:
                logger.debug("临时DOCX OCR图像删除失败: %s", temp_file.name)

        text_content, segments, avg_confidence = self._build_image_ocr_payload(ocr_result)
        if not text_content.strip():
            return None

        return {
            "text": text_content,
            "segments": segments,
            "confidence": avg_confidence,
            "source": "paddle_ocr_image_api",
        }

    def _guess_docx_image_suffix(self, image_payload: Dict[str, Any]) -> str:
        filename = image_payload.get("filename")
        if filename:
            suffix = Path(filename).suffix
            if suffix:
                return suffix if suffix.startswith(".") else f".{suffix}"

        content_type = (image_payload.get("content_type") or "").lower()
        mapping = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/gif": ".gif",
            "image/bmp": ".bmp",
            "image/tiff": ".tiff",
            "image/webp": ".webp",
        }
        return mapping.get(content_type, ".png")

    def _layout_doc_has_image_text(self, parsed_document: ParsedDocument | None) -> bool:
        if not parsed_document or not parsed_document.document_blocks:
            return False
        for block in parsed_document.document_blocks:
            metadata = block.metadata or {}
            if metadata.get("ocr_segments") and metadata.get("ocr_text"):
                return True
        return False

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
            run_metadata[idx] = {
                "run": run_slice.run,
                "container": run_slice.container,
                "metadata": run_slice.metadata,
            }

        for block_index, block_slice in enumerate(extraction.blocks):
            text = block_slice.text or ""
            if not text.strip():
                continue

            metadata = {
                "container": block_slice.container,
                **block_slice.metadata,
                "run_segments": [dict(segment) for segment in block_slice.run_segments],
                "block_index": block_index,
            }

            block = DocumentBlock(
                block_id=f"docx_block_{block_index}",
                block_type="paragraph",
                processing_type="text",
                content=text,
                level=0,
                confidence=1.0,
                metadata=metadata,
            )
            document_blocks.append(block)
            logger.debug(
                "docx.preprocess.block",
                extra={
                    "payload": {
                        "block_id": block.block_id,
                        "container": metadata.get("container"),
                        "run_indices": [
                            segment.get("run_index") for segment in metadata.get("run_segments", [])
                        ],
                        "text_preview": text[:80],
                        "text_length": len(text),
                    }
                },
            )

        document_info = {
            "file_type": "docx",
            "processing_method": "docx",
            "original_filename": Path(file_path).name,
            "docx_document": extraction.document,
            "docx_runs": run_metadata,
        }

        docx_images: Dict[str, Dict[str, Any]] = {}
        for image_index, image_info in enumerate(extraction.images):
            docx_images[image_info.instance_id] = {
                "rel_id": image_info.rel_id,
                "content_type": image_info.content_type,
                "blob": image_info.blob,
                "container": image_info.container,
                "metadata": image_info.metadata,
                "filename": image_info.filename,
            }

            image_metadata = {
                "container": image_info.container,
                **image_info.metadata,
                "image_rel_id": image_info.rel_id,
                "image_instance_id": image_info.instance_id,
                "source": "docx",
            }

            image_block = DocumentBlock(
                block_id=f"docx_image_{image_index}",
                block_type="image",
                processing_type="image",
                content="",
                level=0,
                confidence=1.0,
                metadata=image_metadata,
            )
            document_blocks.append(image_block)

        if docx_images:
            document_info["docx_images"] = docx_images

        processing_stats = {
            "total_blocks": len(document_blocks),
            "text_extraction_confidence": 1.0
        }

        parsed_document = ParsedDocument(
            success=True,
            document_blocks=document_blocks,
            document_info=document_info,
            processing_stats=processing_stats,
            warnings=[],
            file_type="docx"
        )

        if docx_images:
            parsed_document = await self._augment_docx_image_blocks(parsed_document, docx_images)

        return parsed_document

    async def _process_doc_file(self, file_path: str) -> ParsedDocument:
        """Convert legacy DOC files to DOCX before routing through the DOCX pipeline."""
        logger.info("处理DOC文件 - 通过LibreOffice转换为DOCX")
        with tempfile.TemporaryDirectory(prefix="doc_convert_") as temp_dir:
            try:
                converted_path, _ = convert_to_docx(Path(file_path), Path(temp_dir))
            except OfficeConversionError as exc:
                logger.error("DOC转换DOCX失败: %s", exc)
                raise RuntimeError(
                    "处理DOC文件失败。需要安装 LibreOffice (soffice) 并确保在系统 PATH 中可用。"
                ) from exc

            parsed_document = await self._process_docx_file(str(converted_path))

        original_name = Path(file_path).name
        parsed_document.document_info["file_type"] = "doc"
        parsed_document.document_info["original_filename"] = original_name
        parsed_document.document_info["source_extension"] = ".doc"
        parsed_document.document_info["converted_from"] = ".doc"
        return parsed_document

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
            run_metadata[idx] = {
                "run": run_slice.run,
                "container": run_slice.container,
                "metadata": run_slice.metadata,
            }

        for block_index, block_slice in enumerate(extraction.blocks):
            text_content = block_slice.text or ""
            if not text_content.strip():
                continue

            metadata = {
                "container": block_slice.container,
                **block_slice.metadata,
                "run_segments": [dict(segment) for segment in block_slice.run_segments],
                "block_index": block_index,
            }

            if block_slice.container == "notes":
                block_type = "notes"
            elif block_slice.container == "table_cell":
                block_type = "table"
            else:
                block_type = "paragraph"

            block = DocumentBlock(
                block_id=f"pptx_block_{block_index}",
                block_type=block_type,
                processing_type="text",
                content=text_content,
                level=0,
                confidence=1.0,
                metadata=metadata,
            )
            document_blocks.append(block)
            logger.debug(
                "pptx.preprocess.block",
                extra={
                    "payload": {
                        "block_id": block.block_id,
                        "container": metadata.get("container"),
                        "run_indices": [
                            segment.get("run_index") for segment in metadata.get("run_segments", [])
                        ],
                        "text_preview": text_content[:80],
                        "text_length": len(text_content),
                    }
                },
            )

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
            file_type="pptx"
        )

    async def _process_ppt_file(self, file_path: str) -> ParsedDocument:
        """Convert legacy PPT files to PPTX before routing through the PPTX pipeline."""
        logger.info("处理PPT文件 - 通过LibreOffice转换为PPTX")
        with tempfile.TemporaryDirectory(prefix="ppt_convert_") as temp_dir:
            try:
                converted_path, _ = convert_to_pptx(Path(file_path), Path(temp_dir))
            except OfficeConversionError as exc:
                logger.error("PPT转换PPTX失败: %s", exc)
                raise RuntimeError(
                    "处理PPT文件失败。需要安装 LibreOffice (soffice) 并确保在系统 PATH 中可用。"
                ) from exc

            parsed_document = await self._process_pptx_file(str(converted_path))

        original_name = Path(file_path).name
        parsed_document.document_info["file_type"] = "ppt"
        parsed_document.document_info["original_filename"] = original_name
        parsed_document.document_info["source_extension"] = ".ppt"
        parsed_document.document_info["converted_from"] = ".ppt"
        return parsed_document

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
