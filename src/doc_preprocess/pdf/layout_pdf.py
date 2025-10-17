"""PDF parsing via PyMuPDF with layout metadata for masking pipeline."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import fitz  # PyMuPDF

from ...core.schemas import DocumentBlock, ParsedDocument

logger = logging.getLogger(__name__)


def _round_bbox(bbox: Sequence[float]) -> List[float]:
    """Round bounding box coordinates for stable downstream usage."""
    return [round(float(value), 3) for value in bbox]


def _build_char_lookup(raw_block: Optional[Dict[str, Any]]) -> Dict[tuple[int, int], List[Dict[str, Any]]]:
    """Return mapping of (line_idx, span_idx) -> char metadata list."""
    if not raw_block:
        return {}

    lookup: Dict[tuple[int, int], List[Dict[str, Any]]] = {}
    for line_idx, line in enumerate(raw_block.get("lines", [])):
        for span_idx, span in enumerate(line.get("spans", [])):
            chars = span.get("chars") or []
            if chars:
                lookup[(line_idx, span_idx)] = chars
    return lookup


def _build_text_block(
    block: Dict[str, Any],
    raw_block: Optional[Dict[str, Any]],
    page_index: int,
    block_id: str,
) -> DocumentBlock | None:
    lines = block.get("lines", [])
    if not lines:
        return None

    spans_meta: List[Dict[str, Any]] = []
    char_spans_meta: List[Dict[str, Any]] = []
    fragments: List[str] = []
    cursor = 0
    char_lookup = _build_char_lookup(raw_block)

    for line_idx, line in enumerate(lines):
        spans = line.get("spans", [])
        for span_idx, span in enumerate(spans):
            span_text = span.get("text", "")
            if not span_text:
                continue
            start = cursor
            cursor += len(span_text)
            span_bbox = span.get("bbox")
            chars = char_lookup.get((line_idx, span_idx))
            if chars:
                char_cursor = start
                for char in chars:
                    char_text = char.get("c", "")
                    if not char_text:
                        continue
                    length = len(char_text)
                    char_bbox = char.get("bbox")
                    if not char_bbox:
                        char_cursor += length
                        continue
                    char_spans_meta.append(
                        {
                            "char": char_text,
                            "start": char_cursor,
                            "end": char_cursor + length,
                            "bbox": _round_bbox(char_bbox),
                            "line_index": line_idx,
                        }
                    )
                    char_cursor += length
            elif span_bbox:
                # Fallback: treat whole span as a single character region.
                char_spans_meta.append(
                    {
                        "char": span_text,
                        "start": start,
                        "end": cursor,
                        "bbox": _round_bbox(span_bbox),
                        "line_index": line_idx,
                    }
                )
            spans_meta.append(
                {
                    "text": span_text,
                    "start": start,
                    "end": cursor,
                    "bbox": _round_bbox(span_bbox) if span_bbox else None,
                    "font": span.get("font"),
                    "size": span.get("size"),
                    "color": span.get("color"),
                    "line_index": line_idx,
                }
            )
            fragments.append(span_text)
        if line_idx < len(lines) - 1:
            fragments.append("\n")
            cursor += 1

    content = "".join(fragments).strip("\n")
    if not content.strip():
        return None

    block_bbox = block.get("bbox")
    coordinates = {
        "page": page_index,
        "bbox": _round_bbox(block_bbox) if block_bbox else None,
    }

    metadata = {
        "source": "layout_pdf",
        "page_index": page_index,
        "spans": spans_meta,
        "char_spans": char_spans_meta,
        "block_number": block.get("number"),
    }

    return DocumentBlock(
        block_id=block_id,
        block_type="paragraph",
        processing_type="text",
        content=content,
        level=0,
        coordinates=coordinates,
        confidence=1.0,
        metadata=metadata,
    )


def _build_image_blocks(page: fitz.Page, page_index: int, base_id: str) -> List[DocumentBlock]:
    image_blocks: List[DocumentBlock] = []
    images = page.get_images(full=True)
    if not images:
        return image_blocks

    for img_idx, image_info in enumerate(images):
        xref = image_info[0]
        width = image_info[2]
        height = image_info[3]
        bpc = image_info[4]
        colorspace = image_info[5]
        placements = page.get_image_info(xref)
        for placement_idx, placement in enumerate(placements):
            bbox = placement.get("bbox")
            block_id = f"{base_id}_image{img_idx+1}_{placement_idx+1}"
            coordinates = {
                "page": page_index,
                "bbox": _round_bbox(bbox) if bbox else None,
            }
            metadata = {
                "source": "layout_pdf",
                "page_index": page_index,
                "xref": xref,
                "width": width,
                "height": height,
                "bpc": bpc,
                "colorspace": colorspace,
                "placement_index": placement_idx,
                "transform": placement.get("transform"),
            }
            image_blocks.append(
                DocumentBlock(
                    block_id=block_id,
                    block_type="image",
                    processing_type="image",
                    content="",
                    level=0,
                    coordinates=coordinates,
                    confidence=1.0,
                    metadata=metadata,
                )
            )
    return image_blocks


class LayoutPDFParser:
    """Parse PDFs using PyMuPDF and emit block metadata required for masking."""

    def parse_document(self, file_path: str) -> ParsedDocument:
        pdf_path = Path(file_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF文件不存在: {file_path}")

        started = time.perf_counter()
        doc = fitz.open(pdf_path)
        page_count = doc.page_count
        document_blocks: List[DocumentBlock] = []
        text_block_count = 0

        try:
            for page_index in range(doc.page_count):
                page = doc.load_page(page_index)
                page_dict = page.get_text("dict") or {}
                page_raw = page.get_text("rawdict") or {}
                blocks = page_dict.get("blocks", [])
                raw_blocks = page_raw.get("blocks", [])

                for block_idx, block in enumerate(blocks):
                    block_type = block.get("type", 0)
                    block_id = f"page{page_index+1}_block{block_idx+1}"
                    raw_block = raw_blocks[block_idx] if block_idx < len(raw_blocks) else None
                    if block_type == 0:
                        text_block = _build_text_block(block, raw_block, page_index, block_id)
                        if text_block:
                            document_blocks.append(text_block)
                            text_block_count += 1
                    elif block_type == 1:
                        # Image blocks will be collected separately to ensure consistent metadata.
                        continue

                # Collect image placements regardless of text availability.
                document_blocks.extend(
                    _build_image_blocks(page, page_index, f"page{page_index+1}")
                )

                # Fallback: if a page produced no text blocks, keep plain text for compatibility.
                if not any(
                    block.processing_type == "text"
                    and block.coordinates
                    and block.coordinates.get("page") == page_index
                    for block in document_blocks
                ):
                    plain_text = page.get_text().strip()
                    if plain_text:
                        block_id = f"page{page_index+1}_fallback"
                        coordinates = {"page": page_index, "bbox": None}
                        metadata = {
                            "source": "layout_pdf_fallback",
                            "page_index": page_index,
                        }
                        document_blocks.append(
                            DocumentBlock(
                                block_id=block_id,
                                block_type="paragraph",
                                processing_type="text",
                                content=plain_text,
                                level=0,
                                coordinates=coordinates,
                                confidence=0.6,
                                metadata=metadata,
                            )
                        )

        finally:
            doc.close()

        duration = time.perf_counter() - started

        processing_stats = {
            "total_blocks": len(document_blocks),
            "text_blocks": text_block_count,
            "parse_duration": round(duration, 3),
            "text_extraction_confidence": 1.0 if text_block_count else 0.5,
        }

        document_info = {
            "total_pages": page_count,
            "file_type": "pdf",
            "processing_method": "layout_pdf",
            "original_filename": pdf_path.name,
            "original_pdf_path": str(pdf_path.resolve()),
        }

        logger.info(
            "LayoutPDFParser parsed %s: %s blocks (text=%s, duration=%.3fs)",
            pdf_path.name,
            len(document_blocks),
            text_block_count,
            duration,
        )

        return ParsedDocument(
            success=True,
            document_blocks=document_blocks,
            document_info=document_info,
            processing_stats=processing_stats,
            warnings=[],
        )


__all__ = ["LayoutPDFParser"]
