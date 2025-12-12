"""
PDF文档生成器：优先在原始PDF上进行遮挡，必要时降级重排。
"""

from __future__ import annotations

import io
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from PIL import Image

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)
logging.getLogger("PIL.PngImagePlugin").setLevel(logging.WARNING)

_SHRINK_MIN = 0.2
_SHRINK_MAX = 0.6
_MONO_FONT = "Courier"
_MONO_WIDTH_RATIO = 0.6  # approximate width ratio for Courier-Bold


def _shrink_rect(rect: fitz.Rect) -> fitz.Rect:
    """Shrink rectangle slightly to preserve nearby borders."""
    shrunk = fitz.Rect(rect)
    inset_x = min(max(shrunk.width * 0.03 + 0.1, _SHRINK_MIN), _SHRINK_MAX)

    if shrunk.width > inset_x * 2:
        shrunk.x0 += inset_x
        shrunk.x1 -= inset_x
    return shrunk


def _shrink_char_rect(rect: fitz.Rect) -> fitz.Rect:
    shrunk = fitz.Rect(rect)
    inset_x = min(rect.width * 0.12, 0.35)
    inset_y = min(rect.height * 0.18, 0.5)
    if shrunk.width > inset_x * 2:
        shrunk.x0 += inset_x
        shrunk.x1 -= inset_x
    if shrunk.height > inset_y * 2:
        shrunk.y0 += inset_y
        shrunk.y1 -= inset_y
    return shrunk


def _map_font_name(font_name: Optional[str]) -> str:
    if not font_name:
        return "Helvetica"
    name = font_name.lower()
    if "times" in name:
        return "Times-Roman"
    if "courier" in name:
        return "Courier"
    if "symbol" in name:
        return "Symbol"
    if "zapf" in name or "dingbat" in name:
        return "ZapfDingbats"
    if "helvetica" in name or "arial" in name:
        return "Helvetica"
    return "Helvetica"


class PDFGenerator(BaseDocumentGenerator):
    """PDF文档生成器"""

    def get_file_extension(self) -> str:
        return ".pdf"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs,
    ) -> Path:
        output_path = self._resolve_output_path(file_id, original_filename)

        if self._can_apply_inline_pdf(masking_result):
            try:
                self._generate_with_inline_redaction(masking_result, output_path)
                logger.info("已基于原始PDF完成遮挡: %s", output_path)
                return output_path
            except Exception as exc:  # noqa: BLE001
                logger.warning("原始PDF遮挡失败，降级到重新排版: %s", exc, exc_info=True)

        self._generate_via_reportlab(masking_result, output_path)
        logger.info("PDF文档已重新排版生成: %s", output_path)
        return output_path

    def _resolve_output_path(self, file_id: str, original_filename: Optional[str]) -> Path:
        if original_filename:
            candidate = Path(original_filename).stem
            if candidate:
                filename = f"{candidate}_masked{self.get_file_extension()}"
                return self.output_dir / filename
        return self.get_output_path(file_id)

    # ------------------------------------------------------------------
    # Inline redaction helpers
    # ------------------------------------------------------------------
    def _can_apply_inline_pdf(self, masking_result: MaskingResult) -> bool:
        document_info = masking_result.document_info or {}
        original_pdf = document_info.get("original_pdf_path")
        
        logger.info("🔍 检查是否可以使用 inline redaction:")
        logger.info("  - original_pdf_path: %s", original_pdf)
        logger.info("  - PDF 文件存在: %s", original_pdf and Path(original_pdf).exists() if original_pdf else False)
        
        if not original_pdf or not Path(original_pdf).exists():
            logger.warning("❌ 没有原始 PDF 路径或文件不存在，将使用 ReportLab 重新排版")
            return False
        
        has_mask_regions = any(block.mask_regions for block in masking_result.masked_blocks)
        logger.info("  - 有 mask_regions: %s", has_mask_regions)
        
        if not has_mask_regions:
            logger.warning("❌ 没有 mask_regions，将使用 ReportLab 重新排版")
            return False
        
        logger.info("✅ 可以使用 inline redaction (直接在原 PDF 上遮挡)")
        return True

    def _generate_with_inline_redaction(self, masking_result: MaskingResult, output_path: Path) -> None:
        original_pdf = Path(masking_result.document_info["original_pdf_path"])
        doc = fitz.open(original_pdf)
        try:
            text_masks: Dict[int, List[Dict[str, object]]] = defaultdict(list)
            image_masks: Dict[int, List[Dict[str, object]]] = defaultdict(list)

            for block in masking_result.masked_blocks:
                for region in block.mask_regions:
                    page = int(region.get("page", 0))
                    region_type = region.get("type", "text")
                    if region_type == "image":
                        image_masks[page].append(region)
                    else:
                        text_masks[page].append(region)

            if text_masks:
                self._apply_text_masks(doc, text_masks)
            if image_masks:
                self._apply_image_masks(doc, image_masks)

            doc.save(output_path, deflate=True, garbage=4, clean=True)
        finally:
            doc.close()

    def _apply_text_masks(self, doc: fitz.Document, text_masks: Dict[int, List[Dict[str, object]]]) -> None:
        for page_index, regions in text_masks.items():
            page = doc.load_page(page_index)
            image_option = getattr(fitz, "PDF_REDACT_IMAGE_PRESERVE", 0)
            jobs: List[Tuple[List[fitz.Rect], Dict[str, object]]] = []

            def _render_mask_line(
                segment: Dict[str, Any],
                font_name_hint: Optional[str],
                font_size_hint: Optional[float],
                fallback_rect: Optional[fitz.Rect],
            ) -> None:
                replacement_line = str(segment.get("replacement") or "")
                if not replacement_line:
                    return
                mask_chars: List[str] = ["*"] * len(replacement_line)
                char_count = len(mask_chars)
                if char_count == 0:
                    return

                char_boxes_raw = segment.get("char_boxes") or []
                union_rect: Optional[fitz.Rect] = None
                for box in char_boxes_raw:
                    try:
                        rect = fitz.Rect(box) & page.rect
                    except Exception:
                        continue
                    if rect.width <= 0 or rect.height <= 0:
                        continue
                    union_rect = rect if union_rect is None else union_rect | rect

                line_rect = None
                bbox = segment.get("bbox")
                if bbox and len(bbox) == 4:
                    try:
                        line_rect = fitz.Rect(bbox) & page.rect
                    except Exception:
                        line_rect = None
                if line_rect is None and union_rect is not None:
                    line_rect = union_rect
                if line_rect is None and fallback_rect is not None:
                    line_rect = fallback_rect
                if line_rect is None:
                    return

                line_rect = line_rect & page.rect
                if line_rect.width <= 0 or line_rect.height <= 0:
                    return

                inset_x = min(max(line_rect.width * 0.01 + 0.08, 0.18), 0.5)
                inset_y = min(max(line_rect.height * 0.04 + 0.05, 0.18), 0.6)
                if line_rect.width > inset_x * 2:
                    line_rect.x0 += inset_x
                    line_rect.x1 -= inset_x
                if line_rect.height > inset_y * 2:
                    line_rect.y0 += inset_y
                    line_rect.y1 -= inset_y
                line_rect = line_rect & page.rect
                if line_rect.width <= 0 or line_rect.height <= 0:
                    return

                advance = line_rect.width / max(char_count, 1)
                char_boxes: List[fitz.Rect] = []
                for idx in range(char_count):
                    left = line_rect.x0 + idx * advance
                    right = line_rect.x0 + (idx + 1) * advance
                    if idx == char_count - 1:
                        right = line_rect.x1
                    char_boxes.append(fitz.Rect(left, line_rect.y0, right, line_rect.y1))

                heights = [box.height for box in char_boxes if box.height > 0]
                if not heights:
                    return
                rect_for_limit = fitz.Rect(char_boxes[0])
                for box in char_boxes[1:]:
                    rect_for_limit |= box
                rect_for_limit = rect_for_limit & page.rect
                if rect_for_limit.width <= 0 or rect_for_limit.height <= 0:
                    return

                avg_height = sum(heights) / len(heights)
                max_height = max(heights)
                allowed_height = max(
                    min(max_height * 0.98, rect_for_limit.height * 0.98),
                    6.0,
                )

                font_name = _map_font_name(font_name_hint) if font_name_hint else _MONO_FONT
                if font_size_hint:
                    target_size = font_size_hint
                else:
                    target_size = min(
                        avg_height * 0.95,
                        rect_for_limit.width / max(char_count * _MONO_WIDTH_RATIO, 1e-3),
                    )
                fontsize = max(min(target_size, allowed_height), 6.0)

                for idx, box in enumerate(char_boxes):
                    if idx >= char_count:
                        break
                    ch = mask_chars[idx]
                    clipped = box & page.rect
                    if clipped.width <= 0 or clipped.height <= 0:
                        continue
                    inner = _shrink_char_rect(clipped)
                    if inner.width <= 0 or inner.height <= 0:
                        continue
                    baseline_adjust = 0.12
                    baseline = inner.y1 - inner.height * baseline_adjust
                    try:
                        page.insert_text(
                            (inner.x0, baseline),
                            ch,
                            fontsize=fontsize,
                            fontname=font_name,
                            color=(0, 0, 0),
                        )
                    except ValueError as exc:
                        logger.debug("Skipping insert_text for empty content at %s: %s", box, exc)

            for region in regions:
                replacement = str(region.get("replacement") or "***")
                bboxes: List[List[float]] = region.get("bboxes", [])
                if not bboxes or not replacement:
                    continue

                raw_rects: List[fitz.Rect] = []
                for bbox in bboxes:
                    try:
                        raw_rect = fitz.Rect(bbox)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("无效的文本遮挡区域%s: %s", bbox, exc)
                        continue
                    raw_rects.append(fitz.Rect(raw_rect))
                    rect = _shrink_rect(raw_rect) & page.rect
                    annot = page.add_redact_annot(rect, text="", fill=None)
                    annot.update()

                if not raw_rects:
                    continue

                jobs.append((raw_rects, region))

            if not jobs:
                page.apply_redactions(images=image_option)
                continue

            page.apply_redactions(images=image_option)

            for raw_rects, region in jobs:
                replacement = str(region.get("replacement") or "***")
                char_meta = region.get("char_meta", [])
                line_segments = [segment for segment in region.get("line_segments", []) if isinstance(segment, dict)]
                union_rect = fitz.Rect(raw_rects[0])
                for rr in raw_rects[1:]:
                    union_rect |= rr
                text_rect = union_rect & page.rect
                if text_rect.width <= 0 or text_rect.height <= 0:
                    continue

                inset_x = min(max(text_rect.width * 0.01 + 0.1, 0.18), 0.6)
                if text_rect.width > inset_x * 2:
                    text_rect.x0 += inset_x
                    text_rect.x1 -= inset_x
                text_rect = text_rect & page.rect
                if text_rect.width <= 0 or text_rect.height <= 0:
                    continue

                font_name_hint = region.get("font_name")
                font_size_hint: Optional[float] = None
                try:
                    if region.get("font_size"):
                        font_size_hint = float(region["font_size"])  # type: ignore[index]
                except Exception:  # noqa: BLE001
                    font_size_hint = None

                if line_segments:
                    for segment in line_segments:
                        _render_mask_line(segment, font_name_hint, font_size_hint, text_rect)
                    continue

                char_boxes: List[fitz.Rect] = []
                if char_meta:
                    for meta in char_meta:
                        box = meta.get("bbox")
                        if box:
                            char_boxes.append(fitz.Rect(box) & page.rect)

                char_count = max(len(replacement), 1)
                if not char_boxes or len(char_boxes) != len(replacement):
                    char_boxes.clear()
                    advance = text_rect.width / char_count
                    for idx in range(char_count):
                        left = text_rect.x0 + idx * advance
                        right = left + advance
                        char_boxes.append(fitz.Rect(left, text_rect.y0, right, text_rect.y1))
                    use_char_meta = False
                else:
                    use_char_meta = bool(char_meta)

                font_name = _map_font_name(font_name_hint) if font_name_hint else _MONO_FONT

                heights = [box.height for box in char_boxes if box.height > 0]
                avg_height = sum(heights) / len(heights) if heights else text_rect.height
                max_height = max(heights) if heights else text_rect.height
                allowed_height = max(min(max_height * 1.02, text_rect.height * 0.98), 6.0)

                if font_size_hint:
                    target_size = font_size_hint
                elif use_char_meta:
                    target_size = avg_height * 0.95
                else:
                    target_size = (text_rect.width / char_count) / _MONO_WIDTH_RATIO

                fontsize = max(min(target_size, allowed_height), 6.0)

                for idx, box in enumerate(char_boxes):
                    if idx >= len(replacement):
                        break
                    ch = replacement[idx]
                    if not isinstance(ch, str):
                        ch = str(ch)
                    if not ch.strip():
                        ch = "*"
                    clipped = box & page.rect
                    if clipped.width <= 0 or clipped.height <= 0:
                        continue
                    if use_char_meta:
                        pad_x = min(clipped.width * 0.04 + 0.02, clipped.width * 0.45)
                        pad_y = min(clipped.height * 0.06 + 0.02, clipped.height * 0.45)
                        inner = fitz.Rect(
                            clipped.x0 + pad_x,
                            clipped.y0 + pad_y,
                            clipped.x1 - pad_x,
                            clipped.y1 - pad_y,
                        )
                    else:
                        inner = _shrink_char_rect(clipped)
                    if inner.width <= 0 or inner.height <= 0:
                        continue
                    baseline_adjust = 0.12 if not use_char_meta else 0.08
                    baseline = inner.y1 - inner.height * baseline_adjust
                    try:
                        page.insert_text(
                            (inner.x0, baseline),
                            ch,
                            fontsize=fontsize,
                            fontname=font_name,
                            color=(0, 0, 0),
                        )
                    except ValueError as exc:
                        logger.debug("Skipping insert_text for empty content at %s: %s", box, exc)

    def _apply_image_masks(self, doc: fitz.Document, image_masks: Dict[int, List[Dict[str, object]]]) -> None:
        for page_index, regions in image_masks.items():
            page = doc.load_page(page_index)

            grouped: Dict[int, List[List[float]]] = {}
            for region in regions:
                xref = region.get("image_xref")
                if not xref:
                    # logger.debug("图像遮挡缺少 xref，已跳过: %s", region)
                    continue
                bboxes = region.get("pixel_bboxes") or []
                if not bboxes:
                    continue
                grouped.setdefault(int(xref), []).extend(bboxes)

            for xref, pixel_bboxes in grouped.items():
                pix: fitz.Pixmap | None = None
                try:
                    pix = fitz.Pixmap(doc, xref)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Image load failed xref=%s: %s", xref, exc)
                    continue

                try:
                    image_info: Dict[str, object] = {}
                    try:
                        image_info = doc.extract_image(xref) or {}
                    except Exception:  # noqa: BLE001 - best effort extraction
                        image_info = {}

                    original_ext = str(image_info.get("ext") or "").lower()
                    original_bytes = image_info.get("image")

                    if original_bytes:
                        image = Image.open(io.BytesIO(original_bytes))
                        if image.mode not in ("RGBA", "LA"):
                            image = image.convert("RGBA")
                    else:
                        if pix.colorspace is None or pix.n != 3:
                            pix = fitz.Pixmap(fitz.csRGB, pix)
                        png_bytes = pix.tobytes("png")
                        image = Image.open(io.BytesIO(png_bytes)).convert("RGBA")

                    for bbox in pixel_bboxes:
                        left, top, right, bottom = [int(v) for v in bbox]
                        left = max(0, min(left, pix.width))
                        right = max(0, min(right, pix.width))
                        top = max(0, min(top, pix.height))
                        bottom = max(0, min(bottom, pix.height))
                        if left >= right or top >= bottom:
                            continue

                        crop = image.crop((left, top, right, bottom))
                        small = crop.resize(
                            (max(1, crop.width // 20), max(1, crop.height // 20)),
                            Image.BILINEAR,
                        )
                        mosaic = small.resize(crop.size, Image.NEAREST)
                        image.paste(mosaic, (left, top))

                    buffer = io.BytesIO()
                    target_format = "PNG"
                    save_kwargs: Dict[str, object] = {"optimize": True}
                    image_to_save = image

                    if original_ext in {"jpg", "jpeg"}:
                        target_format = "JPEG"
                        image_to_save = image.convert("RGB")
                        save_kwargs.update({"quality": 90, "subsampling": 0, "optimize": True})
                    elif original_ext in {"png"}:
                        target_format = "PNG"
                        if image.mode not in ("RGBA", "RGB", "LA"):
                            image_to_save = image.convert("RGBA")
                    elif original_ext in {"jp2", "jpx"}:
                        target_format = "JPEG2000"
                        image_to_save = image.convert("RGB")
                        save_kwargs.pop("optimize", None)

                    image_to_save.save(buffer, format=target_format, **save_kwargs)
                    buffer.seek(0)
                    page.replace_image(xref, stream=buffer.getvalue())
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Image masking failed xref=%s: %s", xref, exc)
                finally:
                    if pix:
                        pix = None

    # ------------------------------------------------------------------
    # Fallback rendering
    # ------------------------------------------------------------------
    def _generate_via_reportlab(self, masking_result: MaskingResult, output_path: Path) -> None:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        self._register_chinese_fonts()

        doc = SimpleDocTemplate(str(output_path), pagesize=A4)
        story: List[object] = []
        styles = getSampleStyleSheet()

        font_name = getattr(self, "_chinese_font_name", None)
        bold_font_name = getattr(self, "_chinese_bold_font_name", None)

        if font_name:
            normal_font = font_name
            bold_font = bold_font_name or font_name
        else:
            normal_font = "Helvetica"
            bold_font = "Helvetica-Bold"

        logger.info("ReportLab 字体: normal=%s, bold=%s", normal_font, bold_font)

        chinese_normal_style = ParagraphStyle(
            "ChineseNormal",
            parent=styles["Normal"],
            fontName=normal_font,
            fontSize=12,
            leading=14,
        )

        chinese_heading_style = ParagraphStyle(
            "ChineseHeading",
            parent=styles["Heading1"],
            fontName=bold_font,
            fontSize=16,
            leading=20,
        )

        for block in masking_result.masked_blocks:
            if not block.masked_content or not block.masked_content.strip():
                continue
            content = self._clean_html_content(block.masked_content)
            style = chinese_heading_style if block.block_type == "heading" else chinese_normal_style
            story.append(Paragraph(content, style))
            story.append(Spacer(1, 12 if block.block_type == "heading" else 6))

        if not story:
            story.append(Paragraph("文档已完成脱敏处理", chinese_normal_style))

        doc.build(story)

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------
    def _clean_html_content(self, content: str) -> str:
        import re

        content = re.sub(r"<[^>]+>", "", content)
        content = content.replace("&amp;", "&")
        content = content.replace("&lt;", "<")
        content = content.replace("&gt;", ">")
        content = content.replace("&quot;", '"')
        return content.strip()

    def _register_chinese_fonts(self):
        from reportlab.lib.fonts import addMapping
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import os
        import platform

        try:
            if hasattr(self, "_fonts_registered") and self._fonts_registered:
                return

            self._chinese_font_name = None
            self._chinese_bold_font_name = None
            self._fonts_registered = False

            system = platform.system()

            if system == "Darwin":
                font_paths = [
                    "/System/Library/Fonts/STHeiti Medium.ttc",
                    "/System/Library/Fonts/STHeiti Light.ttc",
                    "/System/Library/Fonts/Supplemental/Songti.ttc",
                    "/Library/Fonts/Arial Unicode MS.ttf",
                ]
            elif system == "Linux":
                font_paths = [
                    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
                    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
                    "/usr/share/fonts/truetype/arphic/uming.ttc",
                ]
            elif system == "Windows":
                font_paths = [
                    "C:/Windows/Fonts/simsun.ttc",
                    "C:/Windows/Fonts/msyh.ttc",
                ]
            else:
                font_paths = []

            chinese_font_path = next((path for path in font_paths if os.path.exists(path)), None)

            if chinese_font_path:
                pdfmetrics.registerFont(TTFont("ChineseFont", chinese_font_path))
                pdfmetrics.registerFont(TTFont("ChineseFont-Bold", chinese_font_path))
                addMapping("ChineseFont", 0, 0, "ChineseFont")
                addMapping("ChineseFont", 1, 0, "ChineseFont-Bold")
                self._chinese_font_name = "ChineseFont"
                self._chinese_bold_font_name = "ChineseFont-Bold"
                self._fonts_registered = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("注册中文字体失败: %s", exc)
