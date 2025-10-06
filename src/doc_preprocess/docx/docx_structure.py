"""Docx structure utilities for in-place masking pipeline.

This module focuses on extracting text runs from a DOCX file while
retaining enough contextual information (location, offsets) to map
masking decisions back to the underlying python-docx runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple
from docx import Document as load_docx
from docx.document import Document as DocxDocument
from docx.text.run import Run as DocxRun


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
class DocxExtractionResult:
    """Holds the results of extracting text runs from a DOCX document."""

    document: DocxDocument
    full_text: str
    runs: List[DocxRunSlice]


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
        current_offset = 0

        # Body paragraphs (outside tables)
        for para_index, paragraph in enumerate(document.paragraphs):
            current_offset = self._append_runs(
                paragraph.runs,
                buffer_parts,
                slices,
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
                current_offset,
                container="header",
                metadata_prefix={"section_index": section_index},
            )
            current_offset = self._process_header_footer(
                getattr(section, "footer", None),
                buffer_parts,
                slices,
                current_offset,
                container="footer",
                metadata_prefix={"section_index": section_index},
            )

        full_text = "".join(buffer_parts)
        return DocxExtractionResult(document=document, full_text=full_text, runs=slices)

    # ------------------------------------------------------------------
    def _append_runs(
        self,
        runs: Iterable[DocxRun],
        buffer_parts: List[str],
        slices: List[DocxRunSlice],
        offset: int,
        *,
        container: str,
        metadata: Dict[str, int],
    ) -> int:
        """Append run text to the buffer and register mapping."""
        for run_index, run in enumerate(runs):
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
                    metadata={**metadata, "run_index": run_index},
                )
            )
            offset = end
        return offset

    def _process_table(
        self,
        table,
        buffer_parts: List[str],
        slices: List[DocxRunSlice],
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
                    offset = self._append_runs(
                        paragraph.runs,
                        buffer_parts,
                        slices,
                        offset,
                        container="table",
                        metadata={**meta, "paragraph_index": paragraph_index},
                    )
                for nested_table_index, nested in enumerate(cell.tables):
                    offset = self._process_table(
                        nested,
                        buffer_parts,
                        slices,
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
        offset: int,
        *,
        container: str,
        metadata_prefix: Dict[str, int],
    ) -> int:
        if part is None:
            return offset

        for paragraph_index, paragraph in enumerate(part.paragraphs):
            offset = self._append_runs(
                paragraph.runs,
                buffer_parts,
                slices,
                offset,
                container=container,
                metadata={**metadata_prefix, "paragraph_index": paragraph_index},
            )
        for table_index, table in enumerate(part.tables):
            offset = self._process_table(
                table,
                buffer_parts,
                slices,
                offset,
                path=(table_index,),
                metadata_prefix=metadata_prefix,
            )
        return offset
