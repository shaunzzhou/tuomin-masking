"""
PDF文档生成器：优先在原始PDF上进行遮挡，必要时降级重排。
"""

from __future__ import annotations

import io
import logging
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

import fitz  # PyMuPDF
from PIL import Image

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)
logging.getLogger("PIL.PngImagePlugin").setLevel(logging.WARNING)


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
        if not original_pdf or not Path(original_pdf).exists():
            return False
        return any(block.mask_regions for block in masking_result.masked_blocks)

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

            doc.save(output_path)
        finally:
            doc.close()

    def _apply_text_masks(self, doc: fitz.Document, text_masks: Dict[int, List[Dict[str, object]]]) -> None:
        for page_index, regions in text_masks.items():
            page = doc.load_page(page_index)
            image_option = getattr(fitz, "PDF_REDACT_IMAGE_PRESERVE", 0)
            for region in regions:
                # replacement = region.get("replacement") or "***"
                replacement = ""
                for bbox in region.get("bboxes", []):
                    try:
                        rect = fitz.Rect(bbox)
                        # padding = 1
                        # rect = rect + (-padding, -padding, padding, padding)
                        # rect = rect & page.rect
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("无效的文本遮挡区域%s: %s", bbox, exc)
                        continue
                    annot = page.add_redact_annot(rect, text=replacement, fill=(1, 1, 1))
                    annot.set_border(width=0)
                    annot.update()
            page.apply_redactions(images=image_option)

    def _apply_image_masks(self, doc: fitz.Document, image_masks: Dict[int, List[Dict[str, object]]]) -> None:
        for page_index, regions in image_masks.items():
            page = doc.load_page(page_index)

            grouped: Dict[int, List[List[float]]] = {}
            for region in regions:
                xref = region.get("image_xref")
                if not xref:
                    logger.debug("图像遮挡缺少 xref，已跳过: %s", region)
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
                    logger.warning("加载图像失败 xref=%s: %s", xref, exc)
                    continue

                try:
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
                    image.save(buffer, format="PNG")
                    buffer.seek(0)
                    page.replace_image(xref, stream=buffer.getvalue())
                except Exception as exc:  # noqa: BLE001
                    logger.warning("图像遮挡失败 xref=%s: %s", xref, exc)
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
