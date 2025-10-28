"""DOCX post-processing utilities."""

from __future__ import annotations

import logging
from pathlib import Path

from src.core.schemas import MaskingResult
from src.utils.office_converter import OfficeConversionError, convert_docx_to_doc

logger = logging.getLogger(__name__)


class DocxNativeWriter:
    """Writes masked DOCX documents produced by the DOCX pipeline."""

    def __init__(self, output_base_dir: Path):
        self.output_dir = Path(output_base_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write(self, masking_result: MaskingResult, file_id: str, original_filename: str = None) -> Path:
        self._apply_masked_content(masking_result)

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
            logger.warning("未找到DOCX脱敏内容，跳过写回")
            return

        for item in masked_items:
            run_index = item.get("run_index")
            new_text = item.get("content", "")
            run_info = extraction_runs.get(run_index)
            print("[DEBUG] Applying to DOCX:", run_index, repr(new_text), repr(run_info.get("run").text))
            if not run_info:
                logger.warning("无法写回DOCX运行: %s", run_index)
                continue

            run = run_info.get("run")
            if run is None:
                logger.warning("DOCX运行对象缺失: %s", run_index)
                continue

            run.text = new_text
