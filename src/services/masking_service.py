"""MaskingService coordinates parsing, masking, and output generation."""

from __future__ import annotations

import logging
import mimetypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from src.core.file_manager import FileManager
from src.core.logging import RequestLogger
from src.core.metrics import record_mask_request
from src.core.schemas import MaskedBlock, MaskingRecord, MaskingResult, ParsedDocument
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.core.output_manager import OutputManager
from src.doc_postprocess.pdf.mask_mapper import apply_mask_regions
from src.doc_postprocess.docx.mask_mapper import build_docx_image_masks
from src.doc_preprocess.core.router import ProcessingRouter
from src.utils.block_extractor import save_blocks_to_file, get_block_summary

logger = logging.getLogger(__name__)


class MaskingServiceError(Exception):
    """Raised when masking pipeline fails."""


@dataclass
class GeneratedOutput:
    """Primary artefact information produced by the masking pipeline."""

    path: Path
    document_type: str
    filename: str
    media_type: str
    raw: Dict[str, Any]


@dataclass
class MaskingServiceResult:
    """Result returned after a successful masking pipeline run."""

    masking_result: MaskingResult
    parsed_document: ParsedDocument
    file_id: str
    output: GeneratedOutput

    @property
    def output_path(self) -> Path:
        return self.output.path

    @property
    def document_type(self) -> str:
        return self.output.document_type

    @property
    def output_filename(self) -> str:
        return self.output.filename

    @property
    def media_type(self) -> str:
        return self.output.media_type

    @property
    def output_files(self) -> Dict[str, Any]:
        return self.output.raw


class MaskingService:
    """High-level service that processes a document through the masking pipeline."""

    def __init__(
        self,
        *,
        file_manager: FileManager,
        document_masker: DocumentMasker,
        processing_router: ProcessingRouter,
        output_manager: OutputManager,
        upload_dir: Path,
        output_dir: Path,
    ) -> None:
        self.file_manager = file_manager
        self.document_masker = document_masker
        self.processing_router = processing_router
        self.output_manager = output_manager
        self.upload_dir = Path(upload_dir)
        self.output_dir = Path(output_dir)

        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def process_document(
        self,
        *,
        file_name: str,
        file_bytes: bytes,
        masking_options: Optional[Dict[str, Any]] = None,
        request_logger: Optional[RequestLogger] = None,
    ) -> MaskingServiceResult:
        """Run the full masking workflow and return the generated artefacts."""

        masking_options = masking_options or {}
        file_id: Optional[str] = None
        overall_started = time.perf_counter()

        try:
            file_id, file_path = await self.file_manager.save_file_with_ttl(
                file_bytes, file_name, self.upload_dir
            )

            if request_logger:
                request_logger.log_parsing("start")

            parse_started = time.perf_counter()
            parsed_document = await self.processing_router.route_document(str(file_path))
            parse_duration = time.perf_counter() - parse_started

            if not parsed_document.success:
                raise MaskingServiceError("文档解析失败")

            if request_logger:
                request_logger.log_parsing(
                    "end",
                    duration=round(parse_duration, 3),
                    document_blocks=len(parsed_document.document_blocks),
                    processing_method=parsed_document.document_info.get("processing_method"),
                    text_extraction_confidence=parsed_document.processing_stats.get(
                        "text_extraction_confidence"
                    ),
                )

            # Extract and save parser blocks if requested
            self._extract_parser_blocks_if_requested(parsed_document, file_id, masking_options)

            if request_logger:
                request_logger.log_ai_masking("start")

            mask_started = time.perf_counter()
            masking_result = self._apply_masking(parsed_document, masking_options)
            mask_duration = time.perf_counter() - mask_started
            masking_result.masking_stats["masking_duration"] = round(mask_duration, 3)

            if request_logger:
                request_logger.log_ai_masking(
                    "end",
                    duration=round(mask_duration, 3),
                    entities_found=masking_result.masking_stats.get("total_entities_found"),
                    entities_masked=masking_result.masking_stats.get("total_entities_masked"),
                    entities_by_type=masking_result.masking_stats.get("entities_by_type", {}),
                )

            if request_logger:
                request_logger.log_result_generation("start")

            output_started = time.perf_counter()
            generated_output = await self._build_output_details(
                masking_result=masking_result,
                file_id=file_id,
                original_filename=file_name,
            )
            output_duration = time.perf_counter() - output_started

            if request_logger:
                request_logger.log_result_generation(
                    "end",
                    duration=round(output_duration, 3),
                    output_formats=[generated_output.document_type],
                )

            await self.file_manager.update_file_status(file_id, "completed")

            record_mask_request("success", time.perf_counter() - overall_started)

            return MaskingServiceResult(
                masking_result=masking_result,
                parsed_document=parsed_document,
                file_id=file_id,
                output=generated_output,
            )

        except MaskingServiceError:
            # Already a service error; make sure uploaded artefacts are cleaned.
            if file_id:
                await self.file_manager.immediate_cleanup(file_id)
            record_mask_request("failed", time.perf_counter() - overall_started)
            raise
        except Exception as exc:  # noqa: BLE001
            if file_id:
                await self.file_manager.immediate_cleanup(file_id)
            logger.exception("Masking pipeline failed")
            record_mask_request("failed", time.perf_counter() - overall_started)
            raise MaskingServiceError(str(exc)) from exc

    def _apply_masking(
        self, parsed_document: ParsedDocument, masking_options: Dict[str, Any]
    ) -> MaskingResult:
        """Convert parsed blocks to masking schema and run the masker."""

        # Get processing method once
        processing_method = parsed_document.document_info.get("processing_method", "unknown")

        content_list = []
        for block in parsed_document.document_blocks:
            item = {
                "content": block.content,  # 只需要内容来识别实体
                "block_id": block.block_id,  # 需要ID来标识block
                "processing_type": block.processing_type,  # 需要区分text/image处理
                "block_type": block.block_type,
                # 为postprocess准备的格式特定数据
                "postprocess_data": self._prepare_postprocess_data(block, processing_method)
            }
            content_list.append(item)

        _ = masking_options  # reserved for future use
        entity_detection_result = self.document_masker.mask_document(content_list)

        if not entity_detection_result.get("success", False):
            raise MaskingServiceError(entity_detection_result.get("message", "实体检测失败"))

        # 记录检测到的实体
        content_with_entities = entity_detection_result.get("content_with_entities", [])
        total_entities = entity_detection_result.get("total_entities", 0)
        
        for item in content_with_entities:
            block_id = item.get("block_id")
            entities = item.get("detected_entities", [])
            for entity in entities:
                logger.info(
                "entity.detected",
                extra={"payload": {
                        "block_id": block_id,
                        "entity_type": entity.get("label"),
                        "text": entity.get("text"),
                        "start": entity.get("start"),
                        "end": entity.get("end"),
                        "confidence": entity.get("confidence"),
                        "detected_by": entity.get("detected_by"),
                    }},
                )
        
        logger.info(f"实体检测完成，总共检测到 {total_entities} 个实体")

        # DOCX和PPTX需要准备遮挡后的文本内容
        processing_method = parsed_document.document_info.get("processing_method")
        if processing_method == "docx":
            self._prepare_docx_native_update(parsed_document, entity_detection_result)
        elif processing_method == "pptx":
            self._prepare_pptx_native_update(parsed_document, entity_detection_result)

        # 构建新的返回结构：原始内容 + 检测到的实体
        masked_blocks = []
        masking_records = []

        # 将content_with_entities转换为MaskedBlock格式
        for item in content_with_entities:
            block_id = item.get("block_id")
            content = item.get("content")
            processing_type = item.get("processing_type")
            postprocess_data = item.get("postprocess_data", {})
            detected_entities = item.get("detected_entities", [])
            
            # 找到对应的原始block
            original_block = None
            for block in parsed_document.document_blocks:
                if block.block_id == block_id:
                    original_block = block
                    break
            
            if original_block is None:
                continue
                
            # 生成 mask_regions（从检测到的实体）
            mask_regions = self._generate_mask_regions(
                detected_entities=detected_entities,
                original_block=original_block,
                content=content,
                processing_type=processing_type
            )
            
            # 创建MaskedBlock（保持原始内容，实体信息存储在recovery_data中）
            masked_block = MaskedBlock(
                block_id=block_id,
                block_type=original_block.block_type,
                processing_type=processing_type,
                coordinates=original_block.coordinates,
                confidence=original_block.confidence,
                metadata=original_block.metadata,
                masked_content=content,  # 保持原始内容
                mask_regions=mask_regions,  # 从实体生成的坐标
                has_sensitive_data=len(detected_entities) > 0,
                entities_in_block=[f"entity_{block_id}_{i}" for i in range(len(detected_entities))],
                original_content=content,
                recovery_data={"postprocess_data": postprocess_data, "detected_entities": detected_entities},
            )
            masked_blocks.append(masked_block)

            # 创建MaskingRecord
            for i, entity in enumerate(detected_entities):
                entity_id = f"entity_{block_id}_{i}"
                masking_record = MaskingRecord(
                entity_id=entity_id,
                    entity_type=entity.get("label", "unknown"),
                    block_id=block_id,
                    original_text=entity.get("text", ""),
                    masked_text="***",  # 临时占位符，postprocess阶段会生成实际的mask
                    text_position={"start": entity.get("start", 0), "end": entity.get("end", 0)},
                    confidence=entity.get("confidence", 1.0),
                    masking_rule=entity.get("detected_by", "unknown"),
                )
                masking_records.append(masking_record)

        # 构建统计信息
        entities_by_type = {}
        for record in masking_records:
            entity_type = record.entity_type or "unknown"
            entities_by_type[entity_type] = entities_by_type.get(entity_type, 0) + 1

        return MaskingResult(
            success=True,
            masked_blocks=masked_blocks,
            masking_records=masking_records,
            document_info=parsed_document.document_info,
            masking_stats={
                "total_blocks": len(masked_blocks),
                "total_entities": len(masking_records),
                "blocks_with_sensitive_data": sum(1 for block in masked_blocks if block.has_sensitive_data),
                "entities_by_type": entities_by_type,
            },
        )

    def _generate_mask_regions(
        self,
        detected_entities: list[Dict[str, Any]],
        original_block: Any,  # DocumentBlock
        content: str,
        processing_type: str
    ) -> list[Dict[str, Any]]:
        """
        根据检测到的实体生成 mask_regions（坐标信息）
        
        Args:
            detected_entities: 检测到的实体列表
            original_block: 原始的 DocumentBlock
            content: 文本内容
            processing_type: 处理类型 (text/image)
            
        Returns:
            mask_regions 列表
        """
        if not detected_entities:
            return []
        
        metadata = original_block.metadata or {}
        
        # 获取页码
        page_index = None
        if original_block.coordinates:
            page_index = original_block.coordinates.get("page")
        if page_index is None:
            page_index = metadata.get("page_index")
        if page_index is None:
            # DOCX/PPTX 不需要页码信息（它们直接修改文本内容，不生成 mask_regions）
            # 只对 PDF/Image 格式打印调试信息
            if processing_type in ["text", "image"]:
                logger.debug(f"Block {original_block.block_id} (processing_type={processing_type}) 没有页码信息，无法生成 mask_regions")
            return []
        
        # 根据 processing_type 选择不同的处理方式
        if processing_type == "text":
            # PDF 文本块：使用 spans/char_spans
            return self._generate_mask_regions_for_text(
                detected_entities, original_block, content, page_index, metadata
            )
        elif processing_type == "image":
            # OCR 图片块：使用 ocr_segments
            return self._generate_mask_regions_for_ocr(
                detected_entities, original_block, content, page_index, metadata
            )
        else:
            logger.debug(f"Block {original_block.block_id} 的 processing_type '{processing_type}' 不支持生成 mask_regions")
            return []
    
    def _generate_mask_regions_for_text(
        self,
        detected_entities: list[Dict[str, Any]],
        original_block: Any,
        content: str,
        page_index: int,
        metadata: Dict[str, Any]
    ) -> list[Dict[str, Any]]:
        """为 PDF 文本块生成 mask_regions"""
        spans = metadata.get("spans", [])
        char_spans = metadata.get("char_spans")
        
        if not spans:
            logger.debug(f"Block {original_block.block_id} 没有 spans 信息，无法生成 mask_regions")
            return []
        
        mask_regions = []
        
        for entity in detected_entities:
            start = entity.get("start", 0)
            end = entity.get("end", 0)
            original_text = entity.get("text", "")
            
            if not original_text or start >= end:
                continue
            
            # 收集这个实体的 bboxes、字符级信息与逐行元数据
            bboxes, char_meta, line_segments = self._collect_bboxes_for_range(
                spans, start, end, char_spans
            )

            if not bboxes:
                logger.debug(f"实体 '{original_text}' (pos {start}-{end}) 无法找到对应的 bbox")
                continue

            # 获取字体信息
            font_name, font_size = self._pick_span_font(spans, start, end)
            if not font_size and bboxes:
                height = bboxes[0][3] - bboxes[0][1]
                font_size = max(height * 0.6, 6.0)

            # 生成替换文本（保留空白符位置）
            replacement = self._build_replacement_text(
                entity_text=original_text,
                char_meta=char_meta,
            )

            region_payload = {
                "type": "text",
                "page": page_index,
                "bboxes": bboxes,
                "original": original_text,
                "replacement": replacement,
                "font_name": font_name,
                "font_size": font_size,
            }
            if char_meta:
                region_payload["char_meta"] = char_meta
            if line_segments:
                region_payload["line_segments"] = line_segments

            mask_regions.append(region_payload)

        logger.info(f"Block {original_block.block_id} 生成了 {len(mask_regions)} 个 mask_regions")
        return mask_regions
    
    def _generate_mask_regions_for_ocr(
        self,
        detected_entities: list[Dict[str, Any]],
        original_block: Any,
        content: str,
        page_index: int,
        metadata: Dict[str, Any]
    ) -> list[Dict[str, Any]]:
        """为 OCR 图片块生成 mask_regions"""
        ocr_segments = metadata.get("ocr_segments", [])
        image_xref = metadata.get("image_xref")
        
        if not ocr_segments:
            logger.debug(f"Block {original_block.block_id} 没有 ocr_segments 信息，无法生成 mask_regions")
            return []
        
        # 检查是否有 image_xref（PDF 内嵌图片）
        # 如果有，使用图片遮挡；如果没有，使用文本遮挡
        use_image_masking = image_xref is not None
        
        mask_regions = []
        
        for entity in detected_entities:
            start = entity.get("start", 0)
            end = entity.get("end", 0)
            original_text = entity.get("text", "")
            
            if not original_text or start >= end:
                continue
            
            # 找到与这个实体位置重叠的 OCR segments，并裁剪 bbox 只覆盖实体部分
            pixel_bboxes = []
            for segment in ocr_segments:
                seg_start = segment.get("start", 0)
                seg_end = segment.get("end", 0)
                seg_text = segment.get("text", "")
                
                # 检查是否有重叠
                if seg_start < end and seg_end > start:
                    pixel_bbox = segment.get("pixel_bbox")
                    if not pixel_bbox or len(pixel_bbox) != 4:
                        continue
                    
                    # 计算实体在这个 segment 中的相对位置（基于字符宽度加权）
                    overlap_start = max(start, seg_start)
                    overlap_end = min(end, seg_end)
                    
                    # 如果 segment 长度为 0，跳过
                    if seg_start >= seg_end:
                        continue
                    
                    # 计算加权位置比例
                    start_ratio = self._calculate_text_position_ratio(seg_text, overlap_start - seg_start)
                    end_ratio = self._calculate_text_position_ratio(seg_text, overlap_end - seg_start)
                    
                    # 裁剪 bbox（假设文本是从左到右排列）
                    x0, y0, x1, y1 = pixel_bbox
                    bbox_width = x1 - x0
                    
                    cropped_x0 = x0 + bbox_width * start_ratio
                    cropped_x1 = x0 + bbox_width * end_ratio
                    
                    cropped_bbox = [cropped_x0, y0, cropped_x1, y1]
                    pixel_bboxes.append(cropped_bbox)
            
            if not pixel_bboxes:
                logger.debug(f"OCR实体 '{original_text}' (pos {start}-{end}) 无法找到对应的 bbox")
                continue
            
            if use_image_masking:
                # PDF 内嵌图片：使用图片遮挡（马赛克）
                mask_regions.append({
                    "type": "image",
                    "page": page_index,
                    "pixel_bboxes": pixel_bboxes,  # 注意是复数形式
                    "image_xref": image_xref,
                    "original": original_text,
                })
            else:
                # 纯图片文件：使用文本遮挡（在图片坐标上绘制星号）
                # 估算字体大小（从 bbox 高度）
                font_size = None
                if pixel_bboxes:
                    height = pixel_bboxes[0][3] - pixel_bboxes[0][1]
                    font_size = max(height * 0.6, 6.0)
                
                # 生成替换文本（星号）
                replacement = "*" * len(original_text)
                
                mask_regions.append({
                    "type": "text",
                    "page": page_index,
                    "bboxes": pixel_bboxes,  # PDF 坐标系统
                    "original": original_text,
                    "replacement": replacement,
                    "font_name": None,  # OCR 没有字体信息
                    "font_size": font_size,
                })
        
        if use_image_masking:
            logger.info(f"OCR Block {original_block.block_id} 生成了 {len(mask_regions)} 个图片 mask_regions (xref={image_xref})")
        else:
            logger.info(f"OCR Block {original_block.block_id} 生成了 {len(mask_regions)} 个文本 mask_regions")
        
        return mask_regions
    
    def _estimate_char_width(self, ch: str) -> float:
        """估算字符的相对宽度"""
        if '\u4e00' <= ch <= '\u9fff':  # 中文字符
            return 1.0
        elif ch.isalpha():  # 英文字母
            if ch.isupper():
                return 0.7
            else:
                return 0.6
        elif ch.isdigit():  # 数字
            return 0.6
        elif ch in '@._-':  # 邮箱/网址常用符号
            return 0.5
        elif ch in ':：':  # 冒号
            return 0.4
        else:
            return 0.5
    
    def _calculate_text_position_ratio(self, text: str, char_position: int) -> float:
        """
        基于字符宽度加权计算文本位置比例
        
        Args:
            text: 完整文本
            char_position: 字符位置（从 0 开始）
        
        Returns:
            位置比例 (0.0 到 1.0)
        """
        if not text or char_position <= 0:
            return 0.0
        
        if char_position >= len(text):
            return 1.0
        
        # 计算总宽度和目标位置的宽度
        total_width = sum(self._estimate_char_width(ch) for ch in text)
        position_width = sum(self._estimate_char_width(ch) for ch in text[:char_position])
        
        if total_width <= 0:
            return 0.0
        
        return position_width / total_width

    def _build_replacement_text(
        self,
        *,
        entity_text: str,
        char_meta: Optional[list[Dict[str, Any]]],
    ) -> str:
        """
        根据字符级元数据生成替换文本，尽量保持原有空白符结构。
        当无法获取字符元数据时，回退到通用的星号生成逻辑。
        """
        if char_meta:
            replacement_chars: list[str] = []
            for meta in char_meta:
                char = str(meta.get("char", ""))[:1]
                if not char or char.isspace():
                    # 空白符保持原状（包括空格），避免破坏布局
                    replacement_chars.append(char or " ")
                else:
                    replacement_chars.append("*")
            return "".join(replacement_chars)

        # 回退：与 DataMasker 行为保持一致，保留空白字符
        text = entity_text or ""
        if not text:
            return "***"
        masked_chars = ["*" if not ch.isspace() else ch for ch in text]
        return "".join(masked_chars)

    def _collect_bboxes_for_range(
        self,
        spans: list[Dict[str, Any]],
        start: int,
        end: int,
        char_spans: Optional[list[Dict[str, Any]]] = None
    ) -> tuple[list[list[float]], list[Dict[str, Any]], list[Dict[str, Any]]]:
        """收集指定文本范围的 bounding boxes、字符级元数据及逐行信息"""
        bboxes: list[list[float]] = []
        char_meta: list[Dict[str, Any]] = []
        line_map: dict[int, list[Dict[str, Any]]] = {}

        if char_spans:
            # 如果有字符级别的 spans，使用它们
            for char_span in char_spans:
                char_start = char_span.get("start", 0)
                char_end = char_span.get("end", 0)

                # 检查是否有重叠
                if char_start < end and char_end > start:
                    bbox = char_span.get("bbox")
                    if bbox and len(bbox) == 4:
                        coords = [float(coord) for coord in bbox]
                        bboxes.append(coords)
                        entry = {
                            "bbox": coords,
                            "char": str(char_span.get("char", "")),
                            "line_index": int(char_span.get("line_index", 0)),
                        }
                        char_meta.append(entry)
                        line_map.setdefault(entry["line_index"], []).append(entry)
        else:
            # 否则使用普通的 spans
            for span in spans:
                span_start = span.get("start", 0)
                span_end = span.get("end", 0)

                # 检查是否有重叠
                if span_start < end and span_end > start:
                    bbox = span.get("bbox")
                    if bbox and len(bbox) == 4:
                        coords = [float(coord) for coord in bbox]
                        bboxes.append(coords)

        line_segments: list[Dict[str, Any]] = []
        if line_map:
            for line_index in sorted(line_map.keys()):
                entries = line_map[line_index]
                entries.sort(key=lambda item: item["bbox"][0])
                x0 = min(entry["bbox"][0] for entry in entries)
                y0 = min(entry["bbox"][1] for entry in entries)
                x1 = max(entry["bbox"][2] for entry in entries)
                y1 = max(entry["bbox"][3] for entry in entries)
                replacement_chars: list[str] = []
                char_boxes: list[list[float]] = []
                for entry in entries:
                    raw_char = entry.get("char", "")
                    char = str(raw_char)[:1] if raw_char is not None else ""
                    char_boxes.append(entry["bbox"])
                    if not char:
                        replacement_chars.append("*")
                    elif char.isspace():
                        replacement_chars.append(char)
                    else:
                        replacement_chars.append("*")
                replacement_line = "".join(replacement_chars)
                line_segments.append(
                    {
                        "line_index": line_index,
                        "bbox": [x0, y0, x1, y1],
                        "replacement": replacement_line,
                        "char_boxes": char_boxes,
                    }
                )

        return bboxes, char_meta, line_segments

    def _pick_span_font(
        self,
        spans: list[Dict[str, Any]],
        start: int,
        end: int
    ) -> tuple[Optional[str], Optional[float]]:
        """选择合适的字体信息"""
        for span in spans:
            span_start = span.get("start", 0)
            span_end = span.get("end", 0)
            
            # 找到第一个重叠的 span
            if span_start < end and span_end > start:
                font_name = span.get("font")
                font_size = span.get("size")
                return font_name, font_size
        
        return None, None

    def _apply_text_masking(self, text: str, entities: list[Dict[str, Any]]) -> str:
        """
        对文本应用遮挡（替换实体为星号）
        
        Args:
            text: 原始文本
            entities: 检测到的实体列表
        
        Returns:
            遮挡后的文本
        """
        if not entities:
            return text
        
        # 按位置倒序排序，避免替换时位置偏移
        sorted_entities = sorted(entities, key=lambda e: e.get("start", 0), reverse=True)
        
        masked_text = text
        for entity in sorted_entities:
            start = entity.get("start", 0)
            end = entity.get("end", 0)
            original = entity.get("text", "")
            
            if start < 0 or end > len(masked_text) or start >= end:
                continue
            
            replacement = "*" * len(original)
            masked_text = masked_text[:start] + replacement + masked_text[end:]
        
        return masked_text
    
    def _prepare_docx_native_update(
        self,
        parsed_document: ParsedDocument,
        content_with_entities: Dict[str, Any],
    ) -> None:
        """Collect masked text for DOCX runs so the native writer can update the original docx file."""

        run_metadata = parsed_document.document_info.get("docx_runs", [])
        content_list = content_with_entities.get("content_with_entities", [])

        docx_updates: list[Dict[str, Any]] = []
        docx_image_masks: list[Dict[str, Any]] = []

        # 建立 block_id -> item 的映射
        items_by_block: Dict[str, Dict[str, Any]] = {
            item.get("block_id", ""): item
            for item in content_list
            if item.get("block_id")
        }

        for block in parsed_document.document_blocks:
            block_metadata = block.metadata or {}
            run_segments: list[Dict[str, int]] = block_metadata.get("run_segments") or []
            if not run_segments:
                continue

            item = items_by_block.get(block.block_id)
            if not item:
                continue

            # 获取原始内容和检测到的实体
            original_content = item.get("content", "")
            detected_entities = item.get("detected_entities", [])
            
            # 如果没有检测到实体，跳过
            if not detected_entities:
                continue

            # 应用文本遮挡（替换实体为星号）
            masked_content = self._apply_text_masking(original_content, detected_entities)

            for segment in run_segments:
                run_index = segment.get("run_index")
                if run_index is None:
                    continue

                start = segment.get("start", 0)
                end = segment.get("end", start)
                if start < 0 or end > len(masked_content) or start >= end:
                    continue

                if isinstance(run_metadata, dict):
                    run_info = run_metadata.get(run_index)
                elif isinstance(run_metadata, list):
                    run_info = run_metadata[run_index] if run_index < len(run_metadata) else None
                else:
                    run_info = None

                if not run_info:
                    continue

                new_text = masked_content[start:end]
                run_obj = run_info.get("run")
                original_run_text = run_obj.text if getattr(run_obj, "text", None) else ""

                if new_text == original_run_text:
                    continue

                docx_updates.append(
                    {
                        "run_index": run_index,
                        "content": new_text,
                    }
                )

        for block in parsed_document.document_blocks:
            if block.processing_type != "image":
                continue
            metadata = block.metadata or {}
            item = items_by_block.get(block.block_id)
            if not item:
                continue
            detected_entities = item.get("detected_entities", [])
            if not detected_entities:
                continue
            ocr_segments = metadata.get("ocr_segments") or []
            if not ocr_segments:
                continue
            rel_id = metadata.get("image_rel_id") or metadata.get("image_instance_id")
            if not rel_id:
                continue

            image_masks = build_docx_image_masks(
                detected_entities,
                ocr_segments,
                self._calculate_text_position_ratio,
            )
            if not image_masks:
                continue

            docx_image_masks.append(
                {
                    "rel_id": metadata.get("image_rel_id"),
                    "instance_id": metadata.get("image_instance_id"),
                    "container": metadata.get("container"),
                    "metadata": metadata,
                    "pixel_bboxes": image_masks,
                    "entities": detected_entities,
                }
            )

        parsed_document.document_info["docx_masked_content"] = docx_updates
        logger.info(f"为 DOCX 准备了 {len(docx_updates)} 个文本更新")
        if docx_image_masks:
            parsed_document.document_info["docx_image_masks"] = docx_image_masks
            logger.info(f"为 DOCX 准备了 {len(docx_image_masks)} 个图像遮挡指令")

    def _prepare_pptx_native_update(
        self,
        parsed_document: ParsedDocument,
        content_with_entities: Dict[str, Any],
    ) -> None:
        """Collect masked text for PPTX runs so the native writer can update the original pptx file."""

        run_metadata = parsed_document.document_info.get("pptx_runs", {})
        content_list = content_with_entities.get("content_with_entities", [])

        pptx_updates: list[Dict[str, Any]] = []

        # 建立 block_id -> item 的映射
        items_by_block: Dict[str, Dict[str, Any]] = {
            item.get("block_id", ""): item
            for item in content_list
            if item.get("block_id")
        }

        for block in parsed_document.document_blocks:
            block_metadata = block.metadata or {}
            run_segments: list[Dict[str, int]] = block_metadata.get("run_segments") or []
            if not run_segments:
                continue

            item = items_by_block.get(block.block_id)
            if not item:
                continue

            # 获取原始内容和检测到的实体
            original_content = item.get("content", "")
            detected_entities = item.get("detected_entities", [])
            
            # 如果没有检测到实体，跳过
            if not detected_entities:
                continue

            # 应用文本遮挡（替换实体为星号）
            masked_content = self._apply_text_masking(original_content, detected_entities)

            for segment in run_segments:
                run_index = segment.get("run_index")
                if run_index is None:
                    continue

                start = segment.get("start", 0)
                end = segment.get("end", start)
                if start < 0 or end > len(masked_content) or start >= end:
                    continue

                if isinstance(run_metadata, dict):
                    run_info = run_metadata.get(run_index)
                elif isinstance(run_metadata, list):
                    run_info = run_metadata[run_index] if run_index < len(run_metadata) else None
                else:
                    run_info = None

                if not run_info:
                    continue

                new_text = masked_content[start:end]
                run_obj = run_info.get("run")
                original_run_text = run_obj.text if getattr(run_obj, "text", None) else ""

                if new_text == original_run_text:
                    continue

                pptx_updates.append({
                    "run_index": run_index,
                    "content": new_text,
                })

        parsed_document.document_info["pptx_masked_content"] = pptx_updates
        logger.info(f"为 PPTX 准备了 {len(pptx_updates)} 个文本更新")

    async def _build_output_details(
        self,
        *,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str,
    ) -> GeneratedOutput:
        """Produce the primary artefact details as response to api/v1/mask."""

        output_files = self.output_manager.generate_outputs(
            masking_result, file_id, original_filename
        )

        primary_path = self._resolve_primary_path(output_files)
        document_type = (output_files.get("document_type") or primary_path.suffix.lstrip(".")).lower()
        media_type = self._guess_media_type(document_type, primary_path)

        return GeneratedOutput(
            path=primary_path,
            document_type=document_type,
            filename=primary_path.name,
            media_type=media_type,
            raw=output_files,
        )

    def _resolve_primary_path(self, output_files: Dict[str, Any]) -> Path:
        """Locate the main artefact path within the generator metadata."""

        candidate_keys = (
            "output_path",
            "masked_document_path",
            "markdown_document_path",
            "masked_document",
        )

        tried_paths: set[str] = set()

        for key in candidate_keys:
            candidate = output_files.get(key)
            if not candidate:
                continue

            raw_path = Path(candidate)
            candidate_paths = [raw_path]

            if not raw_path.is_absolute():
                candidate_paths.append(self.output_dir / raw_path)

            for candidate_path in candidate_paths:
                resolved_path = candidate_path.resolve()
                resolved_key = str(resolved_path)
                if resolved_key in tried_paths:
                    continue
                tried_paths.add(resolved_key)

                if resolved_path.exists():
                    return resolved_path

        raise MaskingServiceError("未生成有效的输出文件")

    @staticmethod
    def _guess_media_type(document_type: str, output_path: Path) -> str:
        """Select an appropriate media type for the generated artefact."""

        explicit_types = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "word": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "doc": "application/msword",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "ppt": "application/vnd.ms-powerpoint",
            "markdown": "text/markdown; charset=utf-8",
        }

        if document_type in explicit_types:
            return explicit_types[document_type]

        if document_type == "image":
            mime_type, _ = mimetypes.guess_type(str(output_path))
            return mime_type or "application/octet-stream"

        mime_type, _ = mimetypes.guess_type(str(output_path))
        return mime_type or "application/octet-stream"

    def _extract_parser_blocks_if_requested(
        self, 
        parsed_document: ParsedDocument, 
        file_id: str, 
        masking_options: Dict[str, Any]
    ) -> None:
        """
        Extract and save parser blocks information if requested in masking options
        
        Args:
            parsed_document: The parsed document containing blocks
            file_id: Unique identifier for the file
            masking_options: Options that may include block extraction settings
        """
        try:
            # Check if block extraction is requested
            extract_blocks = masking_options.get("extract_parser_blocks", False)
            if not extract_blocks:
                return
            
            # Get extraction options
            include_coordinates = masking_options.get("include_coordinates", True)
            output_format = masking_options.get("blocks_format", "json")  # "json" or "txt"
            max_content_length = masking_options.get("max_content_length")  # None = no limit
            
            # Use debug output directory for block files
            blocks_output_dir = Path("data/debug/parser_blocks")
            
            # Save blocks to file
            saved_file = save_blocks_to_file(
                parsed_document=parsed_document,
                output_path=blocks_output_dir,
                file_id=file_id,
                include_coordinates=include_coordinates,
                format_type=output_format,
                max_content_length=max_content_length
            )
            
            if saved_file:
                logger.info(f"Parser blocks saved to: {saved_file}")
                
                # Also log a summary
                summary = get_block_summary(parsed_document)
                logger.info(f"Block summary - Total: {summary['total_blocks']}, "
                          f"Pages: {len(summary['pages'])}, "
                          f"Types: {summary['block_types']}")
            else:
                logger.warning(f"Failed to save parser blocks for file_id: {file_id}")
                
        except Exception as e:
            logger.error(f"Error extracting parser blocks: {e}")
            # Don't raise - this is optional functionality

    def _prepare_postprocess_data(self, block: DocumentBlock, processing_method: str) -> Dict[str, Any]:
        """
        Prepare format-specific data needed by postprocess generators
        
        Args:
            block: The document block to prepare data for
            processing_method: The processing method used (layout_pdf, docx, etc.)
            
        Returns:
            Dictionary containing format-specific data for postprocess
        """
        if processing_method == "layout_pdf":
            return {
                "format_type": "pdf",
                "spans": block.metadata.get("spans", []) if block.metadata else [],
                "char_spans": block.metadata.get("char_spans", []) if block.metadata else [],
                "coordinates": block.coordinates,
                "page_index": block.metadata.get("page_index", 0) if block.metadata else 0,
                "font_info": {
                    "font_name": None,  # Will be extracted from spans during postprocess
                    "font_size": None
                }
            }
        elif processing_method == "docx":
            return {
                "format_type": "docx",
                "run_index": block.metadata.get("run_index") if block.metadata else None,
                "paragraph_index": block.metadata.get("paragraph_index") if block.metadata else None,
                "container": block.metadata.get("container") if block.metadata else None
            }
        elif processing_method in ["paddle_ocr_image", "paddle_ocr"]:
            return {
                "format_type": "image_ocr",
                "coordinates": block.coordinates,
                "original_coordinates": block.metadata.get("original_coordinates") if block.metadata else None,
                "ocr_segments": block.metadata.get("ocr_segments", []) if block.metadata else [],
                "image_xref": block.metadata.get("image_xref") if block.metadata else None
            }
        elif processing_method == "pptx":
            return {
                "format_type": "pptx",
                "run_index": block.metadata.get("run_index") if block.metadata else None,
                "paragraph_index": block.metadata.get("paragraph_index") if block.metadata else None,
                "container": block.metadata.get("container") if block.metadata else None
            }
        else:
            return {
                "format_type": "unknown",
                "coordinates": block.coordinates,
                "metadata": block.metadata
            }
