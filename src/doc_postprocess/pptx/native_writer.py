"""PPTX post-processing utilities."""

from __future__ import annotations

import logging
from pathlib import Path

from src.core.schemas import MaskingResult
from src.utils.office_converter import OfficeConversionError, convert_pptx_to_ppt

logger = logging.getLogger(__name__)


class PptxNativeWriter:
    """Writes masked PPTX documents produced by the PPTX pipeline."""

    def __init__(self, output_base_dir: Path) -> None:
        self.output_dir = Path(output_base_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write(self, masking_result: MaskingResult, file_id: str, original_filename: str = None) -> Path:
        self._apply_masked_content(masking_result)

        presentation = masking_result.document_info.get("pptx_presentation")
        if presentation is None:
            raise ValueError("pptx_presentation missing from masking_result.document_info")

        # 使用原始文件名生成输出文件名
        if original_filename:
            stem = Path(original_filename).stem
            output_filename = f"{stem}_masked.pptx"
        else:
            output_filename = f"{file_id}_masked.pptx"
        
        output_path = self.output_dir / output_filename
        presentation.save(output_path)
        logger.info("PPTX文件已保存: %s", output_path)

        legacy_output: Path | None = None
        original_suffix = Path(original_filename).suffix.lower() if original_filename else ""
        if original_suffix == ".ppt":
            legacy_candidate = output_path.with_suffix(".ppt")
            if legacy_candidate.exists():
                legacy_candidate.unlink()
            try:
                legacy_output = convert_pptx_to_ppt(output_path, output_path.parent)
                logger.info("已额外生成PPT格式输出: %s", legacy_output)
            except OfficeConversionError as exc:
                logger.warning("PPTX转换PPT失败，将回退为PPTX输出: %s", exc)
                legacy_output = None

        # Remove heavy python-pptx objects to avoid accidental serialization
        masking_result.document_info.pop("pptx_presentation", None)
        masking_result.document_info.pop("pptx_runs", None)
        masking_result.document_info.pop("pptx_masked_content", None)
        masking_result.document_info["masked_pptx_path"] = str(output_path)
        if legacy_output:
            masking_result.document_info["masked_ppt_path"] = str(legacy_output)
            output_path = legacy_output

        return output_path

    def _apply_masked_content(self, masking_result: MaskingResult) -> None:
        presentation = masking_result.document_info.get("pptx_presentation")
        extraction_runs = masking_result.document_info.get("pptx_runs", {})

        if not presentation or not extraction_runs:
            logger.warning("PPTX原始运行信息缺失，跳过写回脱敏内容")
            return

        masked_items = masking_result.document_info.get("pptx_masked_content")
        if not masked_items:
            logger.warning("未找到PPTX脱敏内容，跳过写回")
            return

        for item in masked_items:
            run_index = item.get("run_index")
            new_text = item.get("content", "")
            if run_index is None:
                continue

            run_info = extraction_runs.get(run_index)
            if not run_info:
                logger.warning("无法写回PPTX运行: %s", run_index)
                continue

            run = run_info.get("run")
            if run is None:
                logger.warning("PPTX运行对象缺失: %s", run_index)
                continue

            run.text = new_text
