"""Utilities for DOCX mask generation."""

from __future__ import annotations

from typing import Callable, Dict, List, Sequence

PositionRatioFn = Callable[[str, int], float]


def build_docx_image_masks(
    detected_entities: Sequence[Dict[str, object]],
    ocr_segments: Sequence[Dict[str, object]],
    position_ratio_fn: PositionRatioFn,
) -> List[List[float]]:
    """Compute pixel bboxes for DOCX image redaction based on OCR segments."""

    pixel_masks: List[List[float]] = []

    for entity in detected_entities:
        start = int(_safe_get(entity, "start", 0))
        end = int(_safe_get(entity, "end", 0))
        if start >= end:
            continue

        for segment in ocr_segments:
            seg_start = int(_safe_get(segment, "start", 0))
            seg_end = int(_safe_get(segment, "end", 0))
            if seg_start >= seg_end:
                continue
            if seg_start >= end or seg_end <= start:
                continue

            segment_text = str(_safe_get(segment, "text", ""))
            pixel_bbox = _safe_bbox(segment.get("pixel_bbox"))
            if not segment_text or not pixel_bbox:
                continue

            overlap_start = max(start, seg_start)
            overlap_end = min(end, seg_end)

            cropped = crop_bbox_for_overlap(
                segment_text,
                pixel_bbox,
                overlap_start - seg_start,
                overlap_end - seg_start,
                position_ratio_fn,
            )
            if cropped:
                pixel_masks.append(cropped)

    return pixel_masks


def crop_bbox_for_overlap(
    segment_text: str,
    pixel_bbox: List[float],
    relative_start: int,
    relative_end: int,
    position_ratio_fn: PositionRatioFn,
) -> List[float] | None:
    """Trim a segment bbox to match the entity overlap."""

    if relative_start < 0:
        relative_start = 0
    if relative_end > len(segment_text):
        relative_end = len(segment_text)
    if relative_start >= relative_end:
        return None

    start_ratio = position_ratio_fn(segment_text, relative_start)
    end_ratio = position_ratio_fn(segment_text, relative_end)

    start_ratio = min(max(start_ratio, 0.0), 1.0)
    end_ratio = min(max(end_ratio, 0.0), 1.0)
    if end_ratio <= start_ratio:
        return None

    x0, y0, x1, y1 = pixel_bbox
    width = x1 - x0
    if width <= 0:
        return None

    cropped_x0 = x0 + width * start_ratio
    cropped_x1 = x0 + width * end_ratio
    if cropped_x1 <= cropped_x0:
        return None

    return [cropped_x0, y0, cropped_x1, y1]


def _safe_get(mapping: Dict[str, object], key: str, default: object) -> object:
    value = mapping.get(key, default)
    return value if value is not None else default


def _safe_bbox(raw: object) -> List[float] | None:
    if not isinstance(raw, (list, tuple)):
        return None
    if len(raw) != 4:
        return None
    try:
        return [float(value) for value in raw]
    except (TypeError, ValueError):
        return None

