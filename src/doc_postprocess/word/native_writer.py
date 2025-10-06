"""DOCX post-processing utilities."""

from __future__ import annotations

import logging
from pathlib import Path

from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)


class DocxNativeWriter:
    """Writes masked DOCX documents produced by the DOCX pipeline."""

    def __init__(self, output_base_dir: Path):
        self.output_dir = Path(output_base_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def write(self, masking_result: MaskingResult, file_id: str) -> Path:
        doc = masking_result.document_info.get("docx_document")
        if doc is None:
            raise ValueError("docx_document missing from masking_result.document_info")

        output_path = self.output_dir / f"{file_id}_masked.docx"
        doc.save(output_path)
        logger.info(f"DOCX文件已保存: {output_path}")

        # Remove the document object to avoid accidental serialization
        masking_result.document_info.pop("docx_document", None)
        masking_result.document_info["masked_docx_path"] = str(output_path)

        return output_path
