"""Utilities to map masked text back to PDF coordinates."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Tuple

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
        bboxes.append(bbox)
    return bboxes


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
