"""PDF parsing via PyMuPDF with layout metadata for masking pipeline."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import fitz  # PyMuPDF

from ...core.schemas import DocumentBlock, ParsedDocument

try:
    from pymupdf import table as pymupdf_table  # type: ignore[attr-defined]

    HAS_TABLE_SUPPORT = True
except Exception:  # pragma: no cover - optional dependency
    pymupdf_table = None
    HAS_TABLE_SUPPORT = False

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


def _collect_page_chars(raw_blocks: Sequence[Dict[str, Any]] | None) -> List[Dict[str, Any]]:
    """Collect page-level char entries with bbox for downstream table mapping."""
    page_chars: List[Dict[str, Any]] = []
    if not raw_blocks:
        return page_chars

    for block_idx, raw_block in enumerate(raw_blocks):
        lines = raw_block.get("lines", []) if raw_block else []
        for line_idx, line in enumerate(lines):
            spans = line.get("spans", [])
            for span_idx, span in enumerate(spans):
                chars = span.get("chars") or []
                for char_idx, char in enumerate(chars):
                    text = char.get("c", "")
                    bbox = char.get("bbox")
                    if not text or not bbox:
                        continue
                    page_chars.append(
                        {
                            "text": str(text),
                            "bbox": _round_bbox(bbox),
                            "assigned": False,
                            "block_index": block_idx,
                            "line_index": line_idx,
                            "span_index": span_idx,
                            "char_index": char_idx,
                        }
                    )
    return page_chars


def _rect_area(rect: fitz.Rect) -> float:
    """Return the area of a rectangle with compatibility fallback."""
    try:
        return float(rect.get_area())  # type: ignore[attr-defined]
    except AttributeError:  # PyMuPDF < 1.23 compatibility
        return max(0.0, float(rect.x1 - rect.x0) * float(rect.y1 - rect.y0))


def _extract_table_cell_char_meta(
        cell_bbox: Optional[List[float]],
        span_start: int,
        span_end: int,
        page_chars: List[Dict[str, Any]] | None,
) -> List[Dict[str, Any]]:
    """Return real char bbox list intersecting a table cell."""
    if not cell_bbox or not page_chars:
        return []

    cell_rect = fitz.Rect(cell_bbox)
    if _rect_area(cell_rect) <= 0:
        return []

    candidates: List[tuple[Dict[str, Any], fitz.Rect]] = []
    for entry in page_chars:
        if entry.get("assigned"):
            continue
        bbox = entry.get("bbox")
        if not bbox:
            continue
        char_rect = fitz.Rect(bbox)
        if not char_rect.intersects(cell_rect):
            continue
        overlap = char_rect & cell_rect
        if _rect_area(overlap) <= 0:
            continue
        base_area = _rect_area(char_rect)
        if base_area <= 0:
            continue
        if _rect_area(overlap) / base_area < 0.5:
            continue
        candidates.append((entry, char_rect))

    if not candidates:
        return []

    candidates.sort(key=lambda item: (round(item[1].y0, 3), item[1].x0))

    char_meta: List[Dict[str, Any]] = []
    cursor = span_start
    for entry, _rect in candidates:
        text = entry.get("text", "")
        if not text:
            continue
        length = max(len(text), 1)
        char_meta.append(
            {
                "bbox": entry["bbox"],
                "original_char": text,
                "line_index": int(entry.get("line_index", 0)),
            }
        )
        cursor += length
        entry["assigned"] = True
        if cursor >= span_end:
            break

    return char_meta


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
            block_id = f"{base_id}_image{img_idx + 1}_{placement_idx + 1}"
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


def _build_table_block(
        table: "pymupdf_table.Table",  # type: ignore[name-defined]
        page_index: int,
        block_id: str,
        page_chars: List[Dict[str, Any]] | None,
) -> DocumentBlock:
    """Construct DocumentBlock for a PyMuPDF table."""
    rows = table.rows  # TableRow objects
    extracted = table.extract() or []

    spans_meta: List[Dict[str, Any]] = []
    table_cells_meta: List[Dict[str, Any]] = []
    table_cell_map: Dict[str, Dict[str, Any]] = {}
    content_parts: List[str] = []
    cursor = 0

    combined_char_spans: List[Dict[str, Any]] = []

    for row_index, row in enumerate(rows):
        row_texts = extracted[row_index] if row_index < len(extracted) else []
        row_builder: List[str] = []
        for col_index, cell in enumerate(row.cells):
            text = ""
            if col_index < len(row_texts) and row_texts[col_index] is not None:
                text = str(row_texts[col_index])

            span_start = cursor
            span_end = span_start + len(text)
            cell_id = f"{block_id}_r{row_index}_c{col_index}"

            bbox_list: Optional[List[float]] = None
            if cell is not None:
                bbox_list = _round_bbox(cell)
                spans_meta.append(
                    {
                        "text": text,
                        "start": span_start,
                        "end": span_end,
                        "bbox": bbox_list,
                        "row_index": row_index,
                        "col_index": col_index,
                        "cell_id": cell_id,
                    }
                )
            cell_info = {
                "row": row_index,
                "col": col_index,
                "bbox": bbox_list,
                "text": text,
                "start": span_start,
                "end": span_end,
                "cell_id": cell_id,
            }
            if text and bbox_list:
                char_meta = _extract_table_cell_char_meta(bbox_list, span_start, span_end, page_chars)
                if not char_meta:
                    x0, y0, x1, y1 = map(float, bbox_list)
                    width = max(x1 - x0, 1.0)
                    advance = width / max(len(text), 1)
                    cur = x0
                    pad = advance * 0.1
                    char_meta = []
                    for ch in text:
                        left = cur + pad
                        right = cur + advance - pad
                        char_box = [max(left, x0), y0, min(right, x1), y1]
                        char_meta.append({"bbox": char_box, "original_char": ch, "line_index": 0})
                        cur += advance
                if char_meta:
                    char_cursor = span_start
                    for meta in char_meta:
                        bbox_meta = meta.get("bbox")
                        if not bbox_meta or len(bbox_meta) != 4:
                            continue
                        char_value = meta.get("original_char")
                        if char_value is None or char_value == "":
                            char_value = meta.get("char", "")
                        char_str = str(char_value) if char_value is not None else ""
                        length = len(char_str) if char_str else 1
                        meta["char"] = char_str
                        meta["start"] = char_cursor
                        meta["end"] = char_cursor + length
                        meta["cell_id"] = cell_id
                        meta["line_index"] = int(meta.get("line_index", 0))
                        combined_char_spans.append(
                            {
                                "char": char_str,
                                "start": meta["start"],
                                "end": meta["end"],
                                "bbox": bbox_meta,
                                "line_index": meta["line_index"],
                                "cell_id": cell_id,
                            }
                        )
                        char_cursor += length
                    cell_info["char_meta"] = char_meta
            table_cells_meta.append(cell_info)
            table_cell_map[cell_id] = cell_info

            row_builder.append(text)
            cursor = span_end

            if col_index < len(row.cells) - 1:
                row_builder.append(" | ")
                cursor += 3

        content_parts.append("".join(row_builder))
        if row_index < len(rows) - 1:
            content_parts.append("\n")
            cursor += 1

    content = "".join(content_parts)
    coordinates = {
        "page": page_index,
        "bbox": _round_bbox(table.bbox),
    }

    header = table.header
    metadata: Dict[str, Any] = {
        "source": "layout_pdf",
        "page_index": page_index,
        "is_table": True,
        "spans": spans_meta,
        "char_spans": combined_char_spans,
        "table_bbox": _round_bbox(table.bbox),
        "table_cells": table_cells_meta,
        "table_cell_map": table_cell_map,
        "table_rows": extracted,
    }
    if header:
        metadata["table_header"] = list(header.names)
        metadata["table_header_bbox"] = _round_bbox(header.bbox)
        metadata["table_header_external"] = header.external
        metadata["table_header_cells"] = [
            {
                "bbox": _round_bbox(cell),
                "name": name,
            }
            for cell, name in zip(header.cells, header.names)
        ]

    return DocumentBlock(
        block_id=block_id,
        block_type="table",
        processing_type="text",
        content=content,
        level=0,
        coordinates=coordinates,
        confidence=1.0,
        metadata=metadata,
    )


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
                page_items: List[tuple[float, float, DocumentBlock]] = []
                table_rects: List[fitz.Rect] = []
                page_chars: List[Dict[str, Any]] | None = None

                if HAS_TABLE_SUPPORT:
                    try:
                        table_finder = pymupdf_table.find_tables(page)  # type: ignore[union-attr]
                        tables = list(getattr(table_finder, "tables", []))
                    except Exception as exc:  # pragma: no cover - PyMuPDF table issues
                        logger.debug("Table detection failed on page %s: %s", page_index + 1, exc)
                        tables = []
                    if tables:
                        page_chars = _collect_page_chars(raw_blocks)
                    for table_idx, table_obj in enumerate(tables):
                        block_id = f"page{page_index + 1}_table{table_idx + 1}"
                        try:
                            table_block = _build_table_block(table_obj, page_index, block_id, page_chars)
                        except Exception as exc:  # pragma: no cover - defensive
                            logger.debug("Failed building table block %s: %s", block_id, exc)
                            continue
                        bbox = table_block.coordinates.get("bbox") if table_block.coordinates else None
                        rect = fitz.Rect(bbox) if bbox else None
                        if rect:
                            table_rects.append(rect)
                            top, left = rect.y0, rect.x0
                        else:  # pragma: no cover - unlikely
                            top, left = 0.0, 0.0
                        page_items.append((top, left, table_block))
                        text_block_count += 1

                def _overlaps_table(rect: Optional[fitz.Rect]) -> bool:
                    if not rect or not table_rects:
                        return False
                    for table_rect in table_rects:
                        if rect.intersects(table_rect):
                            return True
                    return False

                for block_idx, block in enumerate(blocks):
                    block_type = block.get("type", 0)
                    block_id = f"page{page_index + 1}_block{block_idx + 1}"
                    raw_block = raw_blocks[block_idx] if block_idx < len(raw_blocks) else None
                    if block_type == 0:
                        bbox = block.get("bbox")
                        rect = fitz.Rect(bbox) if bbox else None
                        if _overlaps_table(rect):
                            continue
                        text_block = _build_text_block(block, raw_block, page_index, block_id)
                        if text_block:
                            block_bbox = text_block.coordinates.get("bbox") if text_block.coordinates else None
                            block_rect = fitz.Rect(block_bbox) if block_bbox else rect
                            top = block_rect.y0 if block_rect else 0.0
                            left = block_rect.x0 if block_rect else 0.0
                            page_items.append((top, left, text_block))
                            text_block_count += 1
                    elif block_type == 1:
                        # Image blocks will be collected separately to ensure consistent metadata.
                        continue

                # Collect image placements regardless of text availability.
                image_blocks = _build_image_blocks(page, page_index, f"page{page_index + 1}")
                for image_block in image_blocks:
                    bbox = image_block.coordinates.get("bbox") if image_block.coordinates else None
                    rect = fitz.Rect(bbox) if bbox else None
                    top = rect.y0 if rect else 0.0
                    left = rect.x0 if rect else 0.0
                    page_items.append((top, left, image_block))

                # Fallback: if a page produced no text blocks, keep plain text for compatibility.
                if not any(item[2].processing_type == "text" for item in page_items):
                    plain_text = page.get_text().strip()
                    if plain_text:
                        block_id = f"page{page_index + 1}_fallback"
                        coordinates = {"page": page_index, "bbox": None}
                        metadata = {
                            "source": "layout_pdf_fallback",
                            "page_index": page_index,
                        }
                        fallback_block = DocumentBlock(
                            block_id=block_id,
                            block_type="paragraph",
                            processing_type="text",
                            content=plain_text,
                            level=0,
                            coordinates=coordinates,
                            confidence=0.6,
                            metadata=metadata,
                        )
                        page_items.append((0.0, 0.0, fallback_block))

                page_items.sort(key=lambda item: (item[0], item[1], item[2].block_id))
                document_blocks.extend(block for _, _, block in page_items)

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
            file_type="pdf"
        )


__all__ = ["LayoutPDFParser"]
