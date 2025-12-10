"""PPTX structure utilities for in-place masking pipeline.

This module focuses on extracting text runs from a PPTX file while
retaining slide, shape, and placeholder metadata so that downstream
masking logic can map updates back onto the python-pptx objects.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List

from pptx import Presentation

logger = logging.getLogger(__name__)


@dataclass
class PptxRunSlice:
    """Represents a text run extracted from a PPTX slide."""

    run: Any
    text: str
    start: int
    end: int
    container: str
    metadata: Dict[str, Any]


@dataclass
class PptxTextBlock:
    """Aggregated textual block composed of one or more PPTX runs."""

    text: str
    container: str
    metadata: Dict[str, Any]
    run_segments: List[Dict[str, int]]


@dataclass
class PptxExtractionResult:
    """Holds the python-pptx presentation, runs, and aggregated blocks."""

    presentation: Any
    full_text: str
    runs: List[PptxRunSlice]
    blocks: List[PptxTextBlock]


class PptxStructureExtractor:
    """Extract text runs, block groupings, and metadata from a PPTX document."""

    def extract(self, file_path: str) -> PptxExtractionResult:
        presentation = Presentation(file_path)

        buffer_parts: List[str] = []
        slices: List[PptxRunSlice] = []
        blocks: List[PptxTextBlock] = []
        offset = 0

        for slide_index, slide in enumerate(presentation.slides):
            offset = self._process_slide(
                slide=slide,
                slide_index=slide_index,
                buffer_parts=buffer_parts,
                slices=slices,
                blocks=blocks,
                offset=offset,
            )

        full_text = "".join(buffer_parts)
        return PptxExtractionResult(
            presentation=presentation,
            full_text=full_text,
            runs=slices,
            blocks=blocks,
        )

    def _process_slide(
        self,
        *,
        slide,
        slide_index: int,
        buffer_parts: List[str],
        slices: List[PptxRunSlice],
        blocks: List[PptxTextBlock],
        offset: int,
    ) -> int:
        for shape_index, shape in enumerate(getattr(slide, "shapes", [])):
            placeholder_meta = self._get_shape_metadata(shape)
            metadata_base = {
                "slide_index": slide_index,
                "shape_index": shape_index,
                **placeholder_meta,
            }

            if getattr(shape, "has_text_frame", False):
                text_frame = shape.text_frame
                if text_frame is not None:
                    offset = self._process_text_frame(
                        text_frame=text_frame,
                        buffer_parts=buffer_parts,
                        slices=slices,
                        blocks=blocks,
                        offset=offset,
                        container="shape",
                        metadata_base=metadata_base,
                    )

            if getattr(shape, "has_table", False):
                table = shape.table
                if table is not None:
                    offset = self._process_table(
                        table=table,
                        buffer_parts=buffer_parts,
                        slices=slices,
                        blocks=blocks,
                        offset=offset,
                        container="table_cell",
                        metadata_base=metadata_base,
                    )

        notes_slide = getattr(slide, "notes_slide", None)
        if notes_slide is not None:
            text_frame = getattr(notes_slide, "notes_text_frame", None)
            if text_frame is not None:
                offset = self._process_text_frame(
                    text_frame=text_frame,
                    buffer_parts=buffer_parts,
                    slices=slices,
                    blocks=blocks,
                    offset=offset,
                    container="notes",
                    metadata_base={"slide_index": slide_index, "notes": True},
                )

        return offset

    def _process_text_frame(
        self,
        *,
        text_frame,
        buffer_parts: List[str],
        slices: List[PptxRunSlice],
        blocks: List[PptxTextBlock],
        offset: int,
        container: str,
        metadata_base: Dict[str, Any],
    ) -> int:
        for paragraph_index, paragraph in enumerate(getattr(text_frame, "paragraphs", [])):
            metadata = {
                **metadata_base,
                "paragraph_index": paragraph_index,
            }
            offset = self._append_block(
                runs=getattr(paragraph, "runs", []),
                buffer_parts=buffer_parts,
                slices=slices,
                blocks=blocks,
                offset=offset,
                container=container,
                metadata=metadata,
            )
        return offset

    def _process_table(
        self,
        *,
        table,
        buffer_parts: List[str],
        slices: List[PptxRunSlice],
        blocks: List[PptxTextBlock],
        offset: int,
        container: str,
        metadata_base: Dict[str, Any],
    ) -> int:
        for row_index, row in enumerate(getattr(table, "rows", [])):
            for col_index, cell in enumerate(getattr(row, "cells", [])):
                text_frame = getattr(cell, "text_frame", None)
                metadata = {
                    **metadata_base,
                    "row_index": row_index,
                    "col_index": col_index,
                }
                if text_frame is not None:
                    offset = self._process_text_frame(
                        text_frame=text_frame,
                        buffer_parts=buffer_parts,
                        slices=slices,
                        blocks=blocks,
                        offset=offset,
                        container=container,
                        metadata_base=metadata,
                    )
        return offset

    def _append_block(
        self,
        *,
        runs: Iterable[Any],
        buffer_parts: List[str],
        slices: List[PptxRunSlice],
        blocks: List[PptxTextBlock],
        offset: int,
        container: str,
        metadata: Dict[str, Any],
    ) -> int:
        block_segments: List[Dict[str, int]] = []
        block_parts: List[str] = []
        block_offset = 0

        for run_position, run in enumerate(runs or []):
            text = getattr(run, "text", "") or ""
            if not text:
                continue

            buffer_parts.append(text)
            text_length = len(text)
            start = offset
            end = start + text_length

            run_metadata = {**metadata, "run_position": run_position}
            slices.append(
                PptxRunSlice(
                    run=run,
                    text=text,
                    start=start,
                    end=end,
                    container=container,
                    metadata=run_metadata,
                )
            )
            offset = end

            segment = {
                "run_index": len(slices) - 1,
                "start": block_offset,
                "end": block_offset + text_length,
            }
            block_segments.append(segment)
            block_parts.append(text)
            block_offset += text_length

            hyperlink = getattr(run, "hyperlink", None)
            if hyperlink and getattr(hyperlink, "address", None):
                slices[-1].metadata = {
                    **slices[-1].metadata,
                    "hyperlink": hyperlink.address,
                }

        block_text = "".join(block_parts)
        if block_text:
            blocks.append(
                PptxTextBlock(
                    text=block_text,
                    container=container,
                    metadata=dict(metadata),
                    run_segments=block_segments,
                )
            )
            # logger.debug(
            #     "pptx.block.aggregated",
            #     extra={
            #         "payload": {
            #             "container": container,
            #             "metadata": metadata,
            #             "run_count": len(block_segments),
            #             "text_length": len(block_text),
            #         }
            #     },
            # )

        return offset

    def _get_shape_metadata(self, shape) -> Dict[str, Any]:
        metadata: Dict[str, Any] = {}
        shape_id = getattr(shape, "shape_id", None)
        if shape_id is not None:
            metadata["shape_id"] = shape_id

        shape_name = getattr(shape, "name", None)
        if shape_name:
            metadata["shape_name"] = shape_name

        shape_type = getattr(shape, "shape_type", None)
        if shape_type is not None:
            metadata["shape_type"] = getattr(shape_type, "name", str(shape_type))

        placeholder_format = getattr(shape, "placeholder_format", None)
        if placeholder_format is not None:
            placeholder_type = getattr(placeholder_format, "type", None)
            if placeholder_type is not None:
                metadata["placeholder_type"] = getattr(placeholder_type, "name", str(placeholder_type))
            placeholder_idx = getattr(placeholder_format, "idx", None)
            if placeholder_idx is not None:
                metadata["placeholder_index"] = placeholder_idx

        return metadata
