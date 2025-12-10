"""Docx structure utilities for in-place masking pipeline.

This module focuses on extracting text runs from a DOCX file while
retaining enough contextual information (location, offsets) to map
masking decisions back to the underlying python-docx runs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple
from docx import Document as load_docx
from docx.document import Document as DocxDocument
from docx.text.run import Run as DocxRun


logger = logging.getLogger(__name__)


@dataclass
class DocxRunSlice:
    """Represents the textual portion of a python-docx run.

    Attributes:
        run: The live python-docx ``Run`` object.
        text: Exact text held by the run (including whitespace).
        start: Start offset of *text* within the aggregated document buffer.
        end: End offset (exclusive) within the aggregated buffer.
        container: Identifier describing where the run resides
            (``body``, ``table``, ``header``, ``footer``).
        metadata: Additional indices that uniquely locate the run inside
            the document (e.g. table index, row index, paragraph index).
    """

    run: DocxRun
    text: str
    start: int
    end: int
    container: str
    metadata: Dict[str, int]


@dataclass
class DocxTextBlock:
    """Aggregated textual block composed of one or more runs."""

    text: str
    container: str
    metadata: Dict[str, int]
    run_segments: List[Dict[str, int]]


@dataclass
class DocxImageInfo:
    """Metadata for an inline DOCX image occurrence."""

    instance_id: str
    rel_id: str
    container: str
    metadata: Dict[str, int]
    content_type: str
    blob: bytes
    filename: Optional[str] = None


@dataclass
class DocxExtractionResult:
    """Holds the results of extracting text runs from a DOCX document."""

    document: DocxDocument
    full_text: str
    runs: List[DocxRunSlice]
    blocks: List[DocxTextBlock]
    images: List[DocxImageInfo]


class DocxStructureExtractor:
    """Extracts text and run mapping from a DOCX file."""

    def extract(self, file_path: str) -> DocxExtractionResult:
        """Load the document and build a run-to-text mapping.

        Args:
            file_path: Path to the DOCX file.

        Returns:
            ``DocxExtractionResult`` containing the loaded document, a
            concatenated text buffer, and metadata for each run.
        """
        document = load_docx(file_path)

        buffer_parts: List[str] = []
        slices: List[DocxRunSlice] = []
        blocks: List[DocxTextBlock] = []
        image_refs: List[Dict[str, Any]] = []
        current_offset = 0

        # Body paragraphs (outside tables)
        for para_index, paragraph in enumerate(document.paragraphs):
            current_offset = self._append_block(
                paragraph.runs,
                buffer_parts,
                slices,
                blocks,
                image_refs,
                current_offset,
                container="body",
                metadata={"paragraph_index": para_index},
            )

        # Tables (including nested ones)
        for table_index, table in enumerate(document.tables):
            current_offset = self._process_table(
                table,
                buffer_parts,
                slices,
                blocks,
                image_refs,
                current_offset,
                path=(table_index,),
                metadata_prefix={},
            )

        # Headers and footers for each section
        for section_index, section in enumerate(document.sections):
            current_offset = self._process_header_footer(
                getattr(section, "header", None),
                buffer_parts,
                slices,
                blocks,
                image_refs,
                current_offset,
                container="header",
                metadata_prefix={"section_index": section_index},
            )
            current_offset = self._process_header_footer(
                getattr(section, "footer", None),
                buffer_parts,
                slices,
                blocks,
                image_refs,
                current_offset,
                container="footer",
                metadata_prefix={"section_index": section_index},
            )

        full_text = "".join(buffer_parts)
        images = self._build_image_infos(document, image_refs)
        return DocxExtractionResult(
            document=document,
            full_text=full_text,
            runs=slices,
            blocks=blocks,
            images=images,
        )

    def _extract_run_image_rel_ids(self, element: Any) -> List[str]:
        rel_ids: List[str] = []
        try:
            for blip in element.iter(BLIP_TAG):
                rel_id = blip.get(REL_EMBED_ATTR)
                if rel_id:
                    rel_ids.append(rel_id)
        except AttributeError:
            pass

        try:
            for image_data in element.iter(VML_IMAGE_TAG):
                rel_id = image_data.get(REL_ID_ATTR)
                if rel_id:
                    rel_ids.append(rel_id)
        except AttributeError:
            pass

        if len(rel_ids) > 1:
            seen: set[str] = set()
            unique: List[str] = []
            for rel_id in rel_ids:
                if rel_id in seen:
                    continue
                seen.add(rel_id)
                unique.append(rel_id)
            return unique
        return rel_ids

    def _build_image_infos(
        self,
        document: DocxDocument,
        image_refs: List[Dict[str, Any]],
    ) -> List[DocxImageInfo]:
        images: List[DocxImageInfo] = []
        if not image_refs:
            return images

        related_parts = getattr(document.part, "related_parts", {})

        for index, image_ref in enumerate(image_refs):
            rel_id = image_ref.get("rel_id")
            if not rel_id:
                continue
            image_part = related_parts.get(rel_id)
            if image_part is None:
                # logger.debug(
                #     "docx.image.missing_part",
                #     extra={"payload": {"rel_id": rel_id}},
                # )
                continue

            blob = getattr(image_part, "blob", None)
            if not blob:
                # logger.debug(
                #     "docx.image.empty_blob",
                #     extra={"payload": {"rel_id": rel_id}},
                # )
                continue

            content_type = getattr(image_part, "content_type", "")
            filename = getattr(image_part, "filename", None)

            images.append(
                DocxImageInfo(
                    instance_id=f"{rel_id}_{index}",
                    rel_id=rel_id,
                    container=image_ref.get("container", ""),
                    metadata=image_ref.get("metadata", {}),
                    content_type=content_type or "",
                    blob=blob,
                    filename=filename,
                )
            )
        return images

    # ------------------------------------------------------------------
    def _append_block(
        self,
        runs: Iterable[DocxRun],
        buffer_parts: List[str],
        slices: List[DocxRunSlice],
        blocks: List[DocxTextBlock],
        image_refs: List[Dict[str, Any]],
        offset: int,
        *,
        container: str,
        metadata: Dict[str, int],
    ) -> int:
        """Aggregate runs into a logical text block and register mapping."""
        block_segments: List[Dict[str, int]] = []
        block_parts: List[str] = []
        block_offset = 0

        for run_position, run in enumerate(runs):
            element = getattr(run, "_element", getattr(run, "element", None))
            if element is not None:
                rel_ids = self._extract_run_image_rel_ids(element)
                for rel_id in rel_ids:
                    image_refs.append(
                        {
                            "rel_id": rel_id,
                            "container": container,
                            "metadata": {**metadata, "run_position": run_position},
                        }
                    )

            text = run.text or ""
            if not text:
                continue

            buffer_parts.append(text)
            text_length = len(text)
            start = offset
            end = start + text_length

            slices.append(
                DocxRunSlice(
                    run=run,
                    text=text,
                    start=start,
                    end=end,
                    container=container,
                    metadata={**metadata, "run_position": run_position},
                )
            )
            offset = end
            block_start = block_offset
            block_end = block_start + text_length
            block_segments.append(
                {
                    "run_index": len(slices) - 1,
                    "start": block_start,
                    "end": block_end,
                }
            )
            block_parts.append(text)
            block_offset = block_end

        block_text = "".join(block_parts)
        if block_text:
            # logger.debug(
            #     "docx.block.aggregated",
            #     extra={
            #         "payload": {
            #             "container": container,
            #             "metadata": metadata,
            #             "run_count": len(block_segments),
            #             "text_length": len(block_text),
            #         }
            #     },
            # )
            blocks.append(
                DocxTextBlock(
                    text=block_text,
                    container=container,
                    metadata=dict(metadata),
                    run_segments=block_segments,
                )
            )

        return offset

    def _process_table(
        self,
        table,
        buffer_parts: List[str],
        slices: List[DocxRunSlice],
        blocks: List[DocxTextBlock],
        image_refs: List[Dict[str, Any]],
        offset: int,
        *,
        path: Tuple[int, ...],
        metadata_prefix: Optional[Dict[str, int]] = None,
    ) -> int:
        prefix = metadata_prefix or {}
        for row_index, row in enumerate(table.rows):
            for cell_index, cell in enumerate(row.cells):
                meta = {
                    **prefix,
                    "table_index": path[0],
                    "row_index": row_index,
                    "cell_index": cell_index,
                }
                for paragraph_index, paragraph in enumerate(cell.paragraphs):
                    offset = self._append_block(
                        paragraph.runs,
                        buffer_parts,
                        slices,
                        blocks,
                        image_refs,
                        offset,
                        container="table",
                        metadata={**meta, "paragraph_index": paragraph_index},
                    )
                for nested_table_index, nested in enumerate(cell.tables):
                    offset = self._process_table(
                        nested,
                        buffer_parts,
                        slices,
                        blocks,
                        image_refs,
                        offset,
                        path=path + (row_index, cell_index, nested_table_index),
                        metadata_prefix=meta,
                    )
        return offset

    def _process_header_footer(
        self,
        part: Optional[Any],
        buffer_parts: List[str],
        slices: List[DocxRunSlice],
        blocks: List[DocxTextBlock],
        image_refs: List[Dict[str, Any]],
        offset: int,
        *,
        container: str,
        metadata_prefix: Dict[str, int],
    ) -> int:
        if part is None:
            return offset

        for paragraph_index, paragraph in enumerate(part.paragraphs):
            offset = self._append_block(
                paragraph.runs,
                buffer_parts,
                slices,
                blocks,
                image_refs,
                offset,
                container=container,
                metadata={**metadata_prefix, "paragraph_index": paragraph_index},
            )
        for table_index, table in enumerate(part.tables):
            offset = self._process_table(
                table,
                buffer_parts,
                slices,
                blocks,
                image_refs,
                offset,
                path=(table_index,),
                metadata_prefix=metadata_prefix,
            )
        return offset
DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
VML_NS = "urn:schemas-microsoft-com:vml"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
BLIP_TAG = f"{{{DRAWING_NS}}}blip"
VML_IMAGE_TAG = f"{{{VML_NS}}}imagedata"
REL_EMBED_ATTR = f"{{{REL_NS}}}embed"
REL_ID_ATTR = f"{{{REL_NS}}}id"
