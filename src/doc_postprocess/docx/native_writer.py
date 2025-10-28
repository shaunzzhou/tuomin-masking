"""DOCX post-processing utilities."""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path
from typing import List, Tuple

from src.core.schemas import MaskingResult
from src.utils.office_converter import OfficeConversionError, convert_docx_to_doc
try:
    from PIL import Image
except ImportError:  # pragma: no cover - optional dependency
    Image = None

logger = logging.getLogger(__name__)


class DocxNativeWriter:
    """Writes masked DOCX documents produced by the DOCX pipeline."""

    def __init__(self, output_base_dir: Path):
        self.output_dir = Path(output_base_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write(self, masking_result: MaskingResult, file_id: str, original_filename: str = None) -> Path:
        self._apply_masked_content(masking_result)
        self._apply_image_masks(masking_result)

        doc = masking_result.document_info.get("docx_document")
        if doc is None:
            raise ValueError("docx_document missing from masking_result.document_info")

        # 使用原始文件名生成输出文件名
        if original_filename:
            stem = Path(original_filename).stem
            output_filename = f"{stem}_masked.docx"
        else:
            output_filename = f"{file_id}_masked.docx"
        
        output_path = self.output_dir / output_filename
        doc.save(output_path)
        logger.info(f"DOCX文件已保存: {output_path}")

        legacy_output: Path | None = None
        original_suffix = Path(original_filename).suffix.lower() if original_filename else ""
        if original_suffix == ".doc":
            legacy_candidate = output_path.with_suffix(".doc")
            if legacy_candidate.exists():
                legacy_candidate.unlink()
            try:
                legacy_output = convert_docx_to_doc(output_path, output_path.parent)
                logger.info("已额外生成DOC格式输出: %s", legacy_output)
            except OfficeConversionError as exc:
                logger.warning("DOCX转换DOC失败，将回退为DOCX输出: %s", exc)
                legacy_output = None

        # Remove the document object to avoid accidental serialization
        masking_result.document_info.pop("docx_document", None)
        masking_result.document_info.pop("docx_runs", None)
        masking_result.document_info.pop("docx_masked_content", None)
        masking_result.document_info.pop("docx_image_masks", None)
        masking_result.document_info.pop("docx_images", None)
        masking_result.document_info["masked_docx_path"] = str(output_path)
        if legacy_output:
            masking_result.document_info["masked_doc_path"] = str(legacy_output)
            output_path = legacy_output

        return output_path

    def _apply_masked_content(self, masking_result: MaskingResult) -> None:
        doc = masking_result.document_info.get("docx_document")
        extraction_runs = masking_result.document_info.get("docx_runs", {})

        if not doc or not extraction_runs:
            logger.warning("DOCX原始运行信息缺失，跳过写回脱敏内容")
            return

        masked_items = masking_result.document_info.get("docx_masked_content")
        if not masked_items:
            logger.info("未找到DOCX文本脱敏内容，跳过写回")
            return

        for item in masked_items:
            run_index = item.get("run_index")
            new_text = item.get("content", "")
            run_info = extraction_runs.get(run_index)
            if not run_info:
                logger.warning("无法写回DOCX运行: %s", run_index)
                continue

            run = run_info.get("run")
            if run is None:
                logger.warning("DOCX运行对象缺失: %s", run_index)
                continue

            run.text = new_text

    def _apply_image_masks(self, masking_result: MaskingResult) -> None:
        image_masks = masking_result.document_info.get("docx_image_masks")
        if not image_masks:
            return
        if Image is None:
            logger.warning("Pillow 未安装，无法应用DOCX图像遮挡")
            return

        doc = masking_result.document_info.get("docx_document")
        if doc is None:
            logger.warning("DOCX文档缺失，无法应用图像遮挡")
            return

        related_parts = getattr(doc.part, "related_parts", {})
        applied = 0

        for mask in image_masks:
            rel_id = mask.get("rel_id")
            if not rel_id:
                continue
            part = related_parts.get(rel_id)
            if part is None:
                logger.warning("找不到DOCX图像部件: %s", rel_id)
                continue

            blob = getattr(part, "blob", None)
            if not blob:
                continue

            try:
                image = Image.open(BytesIO(blob))
            except Exception as exc:  # noqa: BLE001
                logger.warning("无法打开DOCX图像进行遮挡 (rel_id=%s): %s", rel_id, exc)
                continue

            bboxes = mask.get("pixel_bboxes", [])
            if not bboxes:
                continue

            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGBA")

            image_changed = False

            for bbox in bboxes:
                if not bbox or len(bbox) != 4:
                    continue
                left, top, right, bottom = self._normalise_bbox(bbox, image.width, image.height)
                if left >= right or top >= bottom:
                    continue

                region = image.crop((left, top, right, bottom))
                down_w = max(1, region.width // 20)
                down_h = max(1, region.height // 20)
                mosaic = region.resize((down_w, down_h), Image.BILINEAR).resize(region.size, Image.NEAREST)
                image.paste(mosaic, (left, top))
                image_changed = True

            if not image_changed:
                continue

            output = BytesIO()
            image_format = image.format or self._guess_format_from_part(part)
            try:
                image.save(output, format=image_format)
            except Exception:
                image_format = "PNG"
                output = BytesIO()
                image.save(output, format=image_format)
            part._blob = output.getvalue()
            applied += 1

        if applied:
            logger.info("已对 %s 个 DOCX 图像应用遮挡", applied)
        else:
            logger.info("DOCX图像遮挡指令未应用任何修改")

    def _guess_format_from_part(self, part) -> str:
        content_type = getattr(part, "content_type", "") or ""
        mapping = {
            "image/png": "PNG",
            "image/jpeg": "JPEG",
            "image/jpg": "JPEG",
            "image/gif": "GIF",
            "image/bmp": "BMP",
            "image/tiff": "TIFF",
            "image/webp": "WEBP",
        }
        return mapping.get(content_type.lower(), "PNG")

    def _normalise_bbox(self, bbox: List[float], width: int, height: int) -> Tuple[int, int, int, int]:
        x0, y0, x1, y1 = bbox
        left = max(0, min(int(round(x0)), width))
        right = max(0, min(int(round(x1)), width))
        top = max(0, min(int(round(y0)), height))
        bottom = max(0, min(int(round(y1)), height))
        return left, top, right, bottom
