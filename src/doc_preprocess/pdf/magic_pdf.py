"""Fallback PDF parsing via magic-pdf and PyMuPDF.

This module covers the legacy "magic-pdf" path that converts PDF files into
Markdown/structured text when Docling/Paddle OCR are unavailable. It is kept
under the canonical `doc_preprocess.pdf` package so the router no longer needs
to import from a legacy namespace.
"""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path
from typing import Any, Dict

import fitz  # PyMuPDF

try:
    import pytesseract
    from PIL import Image, ImageEnhance

    OCR_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    OCR_AVAILABLE = False

logger = logging.getLogger(__name__)


def _project_root() -> Path:
    """Return repository root assuming this module lives under src/."""
    return Path(__file__).resolve().parents[3]


def _ensure_output_dir(output_dir: Path | None, pdf_path: Path) -> Path:
    if output_dir is None:
        output_dir = pdf_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def pdf_to_markdown_converter(pdf_path: str, output_dir: str | None = None) -> Dict[str, Any]:
    """Convert a PDF into markdown text + block list via PyMuPDF and optional OCR."""
    try:
        pdf_file = Path(pdf_path)
        if not pdf_file.exists():
            raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")

        target_dir = _ensure_output_dir(Path(output_dir) if output_dir else None, pdf_file)

        doc = fitz.open(pdf_file)
        md_content = ""
        content_list = []

        for page_num, page in enumerate(doc):
            text = page.get_text()

            if not text.strip() and OCR_AVAILABLE:
                text = _run_page_ocr(page, page_num, pdf_file, target_dir)

            if text.strip():
                content_list.append(
                    {
                        "type": "text",
                        "content": text.strip(),
                        "page": page_num + 1,
                        "level": 1,
                    }
                )
                md_content += f"\n\n{text.strip()}\n\n"

        doc.close()

        logger.info("PDF转换成功: %s", pdf_path)
        logger.info("Markdown内容长度: %s", len(md_content))
        logger.info("内容块数量: %s", len(content_list))

        return {
            "md_content": md_content,
            "content_list_content": content_list,
            "success": True,
            "message": "PDF转换成功",
        }

    except Exception as exc:  # pragma: no cover - defensive
        logger.error("PDF转换失败: %s", exc)
        return {
            "md_content": "",
            "content_list_content": [],
            "success": False,
            "message": f"PDF转换失败: {exc}",
        }


def _run_page_ocr(page: fitz.Page, page_num: int, pdf_path: Path, output_dir: Path) -> str:
    """Attempt OCR on a PyMuPDF page when direct text extraction fails."""
    if not OCR_AVAILABLE:
        return ""

    try:
        mat = fitz.Matrix(3.0, 3.0)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        image = Image.open(io.BytesIO(pix.tobytes("png")))

        if image.mode != "L":
            image = image.convert("L")

        enhancer = ImageEnhance.Contrast(image)
        image = enhancer.enhance(2.0)

        text = ""
        for lang in ("chi_sim+eng", "chi_sim", "eng"):
            try:
                text = pytesseract.image_to_string(image, lang=lang, config="--psm 6")
                if text.strip():
                    break
            except Exception as ocr_exc:  # pragma: no cover - logging only
                logger.debug("OCR失败(%s): %s", lang, ocr_exc)

        if text.strip():
            logger.info("第%s页使用OCR提取文本，长度: %s", page_num + 1, len(text))
            _write_ocr_debug_file(text, page_num, pdf_path, output_dir)

        return text

    except Exception as exc:  # pragma: no cover - logging only
        logger.warning("第%s页OCR失败: %s", page_num + 1, exc)
        return ""


def _write_ocr_debug_file(text: str, page_num: int, pdf_path: Path, output_dir: Path) -> None:
    try:
        project_root = _project_root()
        debug_dir = project_root / "data" / "ocr"
        debug_dir.mkdir(parents=True, exist_ok=True)

        debug_file = debug_dir / f"ocr_raw_page_{page_num + 1}.txt"
        with debug_file.open("w", encoding="utf-8") as handle:
            handle.write(f"PDF文件: {pdf_path}\n")
            handle.write(f"页码: {page_num + 1}\n")
            handle.write(f"文本长度: {len(text)}\n")
            handle.write("=" * 50 + "\n")
            handle.write(text)
            handle.write("\n" + "=" * 50 + "\n")

        logger.info("OCR原始结果已保存: %s", debug_file)
    except Exception as exc:  # pragma: no cover
        logger.warning("保存OCR调试文件失败: %s", exc)


def process_pdf_file(pdf_path: str, output_dir: str | None = None) -> Dict[str, Any]:
    """Public entrypoint used by the processing router for the magic-pdf path."""
    pdf_file = Path(pdf_path)
    if pdf_file.suffix.lower() != ".pdf":
        return {"success": False, "message": "文件必须是PDF格式"}

    result = pdf_to_markdown_converter(pdf_path, output_dir)
    if result.get("success"):
        base_name = pdf_file.stem
        target_dir = Path(output_dir) if output_dir else pdf_file.parent
        md_file_path = target_dir / f"{base_name}.md"

        try:
            with md_file_path.open("w", encoding="utf-8") as handle:
                handle.write(result["md_content"])
            result["md_file_path"] = str(md_file_path)
            result["message"] = f"PDF转换成功，Markdown文件已保存到: {md_file_path}"
        except Exception as exc:  # pragma: no cover
            result["success"] = False
            result["message"] = f"保存Markdown文件失败: {exc}"

    return result


__all__ = ["process_pdf_file", "pdf_to_markdown_converter"]
