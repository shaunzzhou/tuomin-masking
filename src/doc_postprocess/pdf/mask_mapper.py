"""Utilities to map masked text back to PDF coordinates."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from difflib import SequenceMatcher
import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import fitz  # PyMuPDF

from ...core.schemas import DocumentBlock, MaskedBlock

logger = logging.getLogger(__name__)
_DIAGNOSTIC_RECORDS: List[Dict[str, object]] = []


@dataclass
class MaskRegion:
    """Simple container for downstream redaction instructions."""

    type: str  # "text" | "image"
    page: int
    bboxes: List[List[float]]
    replacement: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "type": self.type,
            "page": self.page,
            "bboxes": self.bboxes,
            "replacement": self.replacement,
        }


def _map_table_masks(
    masked_block: MaskedBlock,
    source_block: DocumentBlock,
    page_index: int,
    original_text: str,
    masked_text: str,
) -> None:
    """Specialised mapping for table blocks using cell metadata."""
    metadata = source_block.metadata or {}
    cells: List[Dict[str, Any]] = metadata.get("table_cells") or []
    cell_map: Dict[str, Dict[str, Any]] = metadata.get("table_cell_map") or {}

    # Build a quick lookup by (start, end) when cell_id not supplied.
    range_map: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for cell in cells:
        start = cell.get("start")
        end = cell.get("end")
        if start is not None and end is not None:
            range_map[(int(start), int(end))] = cell

    map_position = _build_index_mapper(original_text, masked_text)

    for cell in cells:
        original = cell.get("text", "") or ""
        start = int(cell.get("start", -1))
        end = int(cell.get("end", -1))
        cell_id = cell.get("cell_id")

        # Determine masked counterpart.
        masked_value = None
        row = int(cell.get("row", -1))
        col = int(cell.get("col", -1))

        if masked_value is None and start >= 0 and end >= 0:
            mapped_start = map_position(start)
            mapped_end = map_position(end)
            mapped_start = max(0, min(mapped_start, len(masked_text)))
            mapped_end = max(mapped_start, min(mapped_end, len(masked_text)))
            masked_value = masked_text[mapped_start:mapped_end]
        if masked_value is None:
            continue

        masked_value = str(masked_value)
        if masked_value and set(masked_value) == {"*"} and len(masked_value) < len(original):
            masked_value = masked_value[0] * len(original)
        if masked_value == original:
            continue

        bbox = cell.get("bbox")
        if not bbox:
            continue

        font_name, font_size = _pick_span_font(metadata.get("spans", []), start, end)
        if not font_size and bbox:
            rect_height = bbox[3] - bbox[1]
            font_size = max(rect_height * 0.6, 6.0)

        stored_char_meta = cell.get("char_meta") or []
        char_meta: List[Dict[str, object]] = []
        line_boxes: List[List[float]] = []

        if stored_char_meta:
            line_rects: Dict[int, fitz.Rect] = {}
            for meta in stored_char_meta:
                bbox_meta = meta.get("bbox")
                original_char = meta.get("original_char") or meta.get("char")
                if not bbox_meta or not original_char:
                    continue
                rect = fitz.Rect(bbox_meta)
                line_idx = int(meta.get("line_index", 0))
                if line_idx in line_rects:
                    line_rects[line_idx] = line_rects[line_idx] | rect
                else:
                    line_rects[line_idx] = fitz.Rect(rect)
            if line_rects:
                cell_rect = fitz.Rect(bbox)
                for _line_idx, rect in sorted(line_rects.items(), key=lambda item: item[0]):
                    pad_x = min(rect.width * 0.04 + 0.2, 1.5)
                    pad_y = min(rect.height * 0.06 + 0.2, 1.2)
                    expanded = fitz.Rect(
                        rect.x0 - pad_x,
                        rect.y0 - pad_y,
                        rect.x1 + pad_x,
                        rect.y1 + pad_y,
                    )
                    expanded = expanded & cell_rect
                    if expanded.width <= 0 or expanded.height <= 0:
                        continue
                    line_boxes.append([expanded.x0, expanded.y0, expanded.x1, expanded.y1])
        if not line_boxes:
            line_boxes = [bbox]

        if masked_value:
            masked_chars = list(masked_value)
        else:
            masked_chars = ["*"] * len(original or "*")

        masked_block.mask_regions.append(
            {
                "type": "text",
                "page": page_index,
                "bboxes": line_boxes,
                "original": original,
                "replacement": "".join(masked_chars) or "***",
                "cell_id": cell_id,
                "row": row,
                "col": col,
                "font_name": font_name,
                "font_size": font_size,
                "char_meta": char_meta,
                "char_meta_raw": stored_char_meta,
            }
        )


def _build_index_mapper(original: str, masked: str):
    """Return helper that maps indices in original string to masked string."""
    matcher = SequenceMatcher(None, original, masked, autojunk=False)
    opcodes = matcher.get_opcodes()

    def map_position(index: int) -> int:
        offset = 0
        for tag, i1, i2, j1, j2 in opcodes:
            if index < i1:
                return index + offset
            if tag == "equal":
                if index <= i2:
                    return j1 + (index - i1)
                delta = (j2 - j1) - (i2 - i1)
                offset += delta
            elif tag in {"replace", "delete"}:
                if index <= i2:
                    return j2
                delta = (j2 - j1) - (i2 - i1)
                offset += delta
            elif tag == "insert":
                offset += (j2 - j1)
        return index + offset

    return map_position


def _find_changed_ranges(original: str, masked: str) -> List[Tuple[int, int]]:
    """Return list of (start, end) indices in original text that were replaced."""
    matcher = SequenceMatcher(None, original, masked, autojunk=False)
    ranges: List[Tuple[int, int]] = []

    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i1 == i2:
            # insertion into masked text but nothing removed from original – no masking required.
            continue
        ranges.append((i1, i2))
    return ranges


def _collect_bboxes(
    spans: Iterable[Dict[str, object]],
    start: int,
    end: int,
    char_spans: Optional[Iterable[Dict[str, object]]] = None,
) -> List[List[float]]:
    """Map a character range back to the span bounding boxes."""
    if char_spans:
        char_bboxes = _collect_char_level_bboxes(char_spans, start, end)
        if char_bboxes:
            return char_bboxes

    bboxes: List[List[float]] = []
    for span in spans:
        span_start = span.get("start")
        span_end = span.get("end")
        bbox = span.get("bbox")
        if bbox is None or span_start is None or span_end is None:
            continue
        if span_end <= start or span_start >= end:
            continue

        span_text = span.get("text")
        clipped_bbox = _clip_bbox_to_range(
            list(map(float, bbox)),
            int(span_start),
            int(span_end),
            start,
            end,
            span_text=str(span_text) if span_text else None,
        )
        if clipped_bbox:
            bboxes.append(clipped_bbox)
    return bboxes


def _collect_char_level_bboxes(
    char_spans: Iterable[Dict[str, object]],
    start: int,
    end: int,
) -> List[List[float]]:
    """Combine character-level boxes into contiguous segments for masking."""
    filtered: List[Tuple[int, int, int, List[float]]] = []

    for char in char_spans:
        char_start = char.get("start")
        char_end = char.get("end")
        bbox = char.get("bbox")
        if (
            bbox is None
            or char_start is None
            or char_end is None
            or char_end <= start
            or char_start >= end
        ):
            continue
        line_index = int(char.get("line_index", 0))
        filtered.append(
            (
                line_index,
                int(char_start),
                int(char_end),
                [float(coord) for coord in bbox],
            )
        )

    if not filtered:
        return []

    filtered.sort(key=lambda item: (item[0], item[1]))

    clamp_left = min(rect[0] for _, _, _, rect in filtered) - 0.05
    clamp_right = max(rect[2] for _, _, _, rect in filtered) + 0.05

    line_rects: Dict[int, List[fitz.Rect]] = {}

    for line_idx, start_idx, end_idx, rect in filtered:
        x0, y0, x1, y1 = rect
        width = max(x1 - x0, 0.05)
        height = max(y1 - y0, 0.05)

        pad_x = min(width * 0.03 + 0.04, 0.2)
        pad_y = min(height * 0.07 + 0.04, 0.3)

        local_limit = min(width * 0.1, 0.05)
        x0_limit = x0 - local_limit
        x1_limit = x1 + local_limit

        x0_padded = max(x0 - pad_x, x0_limit)
        y0_padded = y0 - pad_y
        x1_padded = min(x1 + pad_x, x1_limit)
        y1_padded = y1 + pad_y

        x0_padded = max(x0_padded, clamp_left)
        x1_padded = min(x1_padded, clamp_right)

        line_rects.setdefault(line_idx, []).append(
            fitz.Rect(x0_padded, y0_padded, x1_padded, y1_padded)
        )

    merged_boxes: List[List[float]] = []
    gap = 0.8
    for _, rects in sorted(line_rects.items()):
        rects.sort(key=lambda r: r.x0)
        if not rects:
            continue
        current = fitz.Rect(rects[0])
        for rect in rects[1:]:
            if rect.x0 <= current.x1 + gap:
                current = current | rect
            else:
                merged_boxes.append([current.x0, current.y0, current.x1, current.y1])
                current = fitz.Rect(rect)
        merged_boxes.append([current.x0, current.y0, current.x1, current.y1])

    return merged_boxes


def _pick_span_font(
    spans: Iterable[Dict[str, object]], start: int, end: int
) -> Tuple[Optional[str], Optional[float]]:
    best_span: Optional[Dict[str, object]] = None
    best_overlap = 0
    for span in spans:
        span_start = span.get("start")
        span_end = span.get("end")
        if span_start is None or span_end is None:
            continue
        overlap = min(span_end, end) - max(span_start, start)
        if overlap <= 0 or overlap < best_overlap:
            continue
        best_span = span
        best_overlap = overlap
    if best_span:
        return best_span.get("font"), best_span.get("size")
    return None, None

def _clip_bbox_to_range(
    bbox: List[float],
    span_start: int,
    span_end: int,
    target_start: int,
    target_end: int,
    span_text: Optional[str] = None,
) -> List[float] | None:
    """Clip the bbox so it only covers characters that changed."""
    total = span_end - span_start
    if total <= 0:
        return bbox

    overlap_start = max(target_start, span_start)
    overlap_end = min(target_end, span_end)
    if overlap_end <= overlap_start:
        return None

    ratio_start, ratio_end = _compute_span_ratios(
        span_start,
        span_end,
        target_start,
        target_end,
        span_text,
    )

    x0, y0, x1, y1 = bbox
    width = x1 - x0
    height = y1 - y0

    if abs(width) >= abs(height):
        new_x0 = x0 + width * ratio_start
        new_x1 = x0 + width * ratio_end
        if new_x1 <= new_x0:
            return None
        return [new_x0, y0, new_x1, y1]

    new_y0 = y0 + height * ratio_start
    new_y1 = y0 + height * ratio_end
    if new_y1 <= new_y0:
        return None
    return [x0, new_y0, x1, new_y1]


def _compute_span_ratios(
    span_start: int,
    span_end: int,
    target_start: int,
    target_end: int,
    span_text: Optional[str],
) -> Tuple[float, float]:
    offset_start = max(target_start - span_start, 0)
    offset_end = max(target_end - span_start, 0)

    total_chars = span_end - span_start
    if not span_text or len(span_text) != total_chars:
        divisor = max(total_chars, 1)
        return offset_start / divisor, offset_end / divisor

    weights = [_character_width_weight(ch) for ch in span_text]
    cumulative: List[float] = [0.0]
    for weight in weights:
        cumulative.append(cumulative[-1] + weight)

    total_weight = cumulative[-1]
    if total_weight <= 0:
        divisor = max(total_chars, 1)
        return offset_start / divisor, offset_end / divisor

    ratio_start = cumulative[min(offset_start, len(weights))] / total_weight
    ratio_end = cumulative[min(offset_end, len(weights))] / total_weight
    return ratio_start, ratio_end


def _character_width_weight(ch: str) -> float:
    if not ch:
        return 1.0
    if ch.isspace():
        return 0.2
    if ord(ch) < 128:
        return 0.55
    return 1.0


def apply_mask_regions(original_blocks: Iterable[DocumentBlock], masked_blocks: Iterable[MaskedBlock]) -> None:
    """Populate MaskedBlock.mask_regions using metadata from original DocumentBlocks."""
    block_map: Dict[str, DocumentBlock] = {block.block_id: block for block in original_blocks}

    for masked_block in masked_blocks:
        source = block_map.get(masked_block.block_id)
        if not source:
            continue

        if masked_block.processing_type != "text":
            continue

        original_text = masked_block.original_content or source.content or ""
        masked_text = masked_block.masked_content or ""
        if not original_text or original_text == masked_text:
            continue

        index_mapper = _build_index_mapper(original_text, masked_text)

        page_index = None
        if source.coordinates:
            page_index = source.coordinates.get("page")
        if page_index is None and source.metadata:
            page_index = source.metadata.get("page_index")
        if page_index is None:
            continue

        metadata = source.metadata or {}
        if metadata.get("is_table"):
            _map_table_masks(masked_block, source, page_index, original_text, masked_text)
            continue

        spans = metadata.get("spans", [])
        char_spans = metadata.get("char_spans")
        if not spans:
            continue

        for start, end in _find_changed_ranges(original_text, masked_text):
            bboxes = _collect_bboxes(spans, start, end, char_spans=char_spans)
            _log_mask_diagnostics(
                block_id=masked_block.block_id,
                start=start,
                end=end,
                spans=spans,
                char_spans=char_spans,
                original_text=original_text,
                masked_text=masked_text,
                bboxes=bboxes,
            )
            if not bboxes:
                continue
            original_segment = original_text[start:end]
            mapped_start = index_mapper(start)
            mapped_end = index_mapper(end)
            mapped_start = max(0, min(mapped_start, len(masked_text)))
            mapped_end = max(mapped_start, min(mapped_end, len(masked_text)))
            replacement_segment = masked_text[mapped_start:mapped_end] or "***"
            if replacement_segment and set(replacement_segment) == {"*"} and len(replacement_segment) < len(original_segment):
                replacement_segment = replacement_segment[0] * len(original_segment)
            font_name, font_size = _pick_span_font(spans, start, end)
            if not font_size and bboxes:
                height = bboxes[0][3] - bboxes[0][1]
                font_size = max(height * 0.6, 6.0)
            masked_block.mask_regions.append(
                {
                    "type": "text",
                    "page": page_index,
                    "bboxes": bboxes,
                    "original": original_segment,
                    "replacement": replacement_segment,
                    "font_name": font_name,
                    "font_size": font_size,
                }
            )

def _log_mask_diagnostics(
    block_id: str,
    start: int,
    end: int,
    spans: Iterable[Dict[str, object]],
    char_spans: Optional[Iterable[Dict[str, object]]],
    original_text: str,
    masked_text: str,
    bboxes: Optional[List[List[float]]] = None,
) -> None:
    """Emit detailed diagnostics for problematic masking spans."""
    span_list = list(spans)
    char_list = list(char_spans) if char_spans else []

    record = {
        "block_id": block_id,
        "range": [start, end],
        "char_spans_present": bool(char_list),
        "original_excerpt": original_text[max(0, start - 20) : min(len(original_text), end + 20)],
        "masked_excerpt": masked_text[max(0, start - 20) : min(len(masked_text), end + 20)],
        "spans": [
            {
                "start": span.get("start"),
                "end": span.get("end"),
                "bbox": span.get("bbox"),
                "text": span.get("text"),
            }
            for span in span_list
        ],
    }
    if bboxes is not None:
        record["mask_bboxes"] = bboxes
    if char_list:
        record["char_spans"] = [
            {
                "start": char.get("start"),
                "end": char.get("end"),
                "line_index": char.get("line_index"),
                "bbox": char.get("bbox"),
                "char": char.get("char"),
            }
            for char in char_list
        ]
    _DIAGNOSTIC_RECORDS.append(record)

    logger.debug(
        "Mask diagnostics for block %s range (%d, %d): char_spans=%s",
        block_id,
        start,
        end,
        "available" if char_list else "missing",
    )
    logger.debug("Original text slice: %r", original_text[max(0, start - 20) : min(len(original_text), end + 20)])
    logger.debug("Masked text slice:   %r", masked_text[max(0, start - 20) : min(len(masked_text), end + 20)])

    for idx, span in enumerate(span_list):
        if idx >= 10:
            logger.debug("... %d additional spans omitted", len(span_list) - idx)
            break
        logger.debug(
            " span[%d]: start=%s end=%s bbox=%s text=%r",
            idx,
            span.get("start"),
            span.get("end"),
            span.get("bbox"),
            span.get("text"),
        )

    if char_list:
        for idx, char in enumerate(char_list):
            if idx >= 30:
                logger.debug(" ... %d additional char boxes omitted", len(char_list) - idx)
                break
            logger.debug(
                "  char[%d]: start=%s end=%s line=%s bbox=%s char=%r",
                idx,
                char.get("start"),
                char.get("end"),
                char.get("line_index"),
                char.get("bbox"),
                char.get("char"),
            )
