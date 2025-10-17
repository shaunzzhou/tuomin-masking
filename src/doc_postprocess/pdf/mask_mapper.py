"""Utilities to map masked text back to PDF coordinates."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional, Tuple

from ...core.schemas import DocumentBlock, MaskedBlock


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


def _collect_bboxes(spans: Iterable[Dict[str, object]], start: int, end: int) -> List[List[float]]:
    """Map a character range back to the span bounding boxes."""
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

        spans = []
        if source.metadata:
            spans = source.metadata.get("spans", [])
        if not spans:
            # No coordinate info; skip mapping but leave masked text intact.
            continue

        page_index = None
        if source.coordinates:
            page_index = source.coordinates.get("page")
        if page_index is None and source.metadata:
            page_index = source.metadata.get("page_index")
        if page_index is None:
            # Without page index we cannot map back.
            continue

        for start, end in _find_changed_ranges(original_text, masked_text):
            bboxes = _collect_bboxes(spans, start, end)
            if not bboxes:
                continue
            masked_segment = original_text[start:end]
            masked_block.mask_regions.append(
                {
                    "type": "text",
                    "page": page_index,
                    "bboxes": bboxes,
                    "original": masked_segment,
                    "replacement": masked_text[start : start + len(masked_segment)] or "***",
                }
            )
