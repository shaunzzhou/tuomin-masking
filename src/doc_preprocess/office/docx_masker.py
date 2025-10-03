"""DOCX in-place masking utilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from src.data_masking.maskers.data_masker import DataMasker

from .docx_structure import (
    DocxExtractionResult,
    DocxRunSlice,
    DocxStructureExtractor,
)


@dataclass
class DocxMaskingResult:
    """Outcome of masking a DOCX file in-place."""

    extraction: DocxExtractionResult
    masked_text: str
    masking_info: List[Dict[str, object]]


class DocxMaskingEngine:
    """Coordinates DOCX text extraction and masking."""

    def __init__(
        self,
        *,
        extractor: Optional[DocxStructureExtractor] = None,
        data_masker: Optional[DataMasker] = None,
    ) -> None:
        self.extractor = extractor or DocxStructureExtractor()
        self.data_masker = data_masker or DataMasker()

    def mask_document(self, file_path: str) -> DocxMaskingResult:
        """Apply masking tokens directly to the DOCX runs."""
        extraction = self.extractor.extract(file_path)
        masked_text, entities = self.data_masker.mask_text(extraction.full_text)

        if not entities:
            # Nothing to mask, but return a result for consistency
            return DocxMaskingResult(
                extraction=extraction,
                masked_text=masked_text,
                masking_info=[],
            )

        # Apply entities to runs in place
        run_texts = self._apply_entities_to_runs(extraction.runs, entities)

        # Write the new text back to the live docx runs
        for slice_obj, new_text in zip(extraction.runs, run_texts):
            slice_obj.run.text = new_text

        # Join masked run texts to provide the combined masked buffer
        combined_masked_text = "".join(run_texts)

        # Augment masking info with run metadata for traceability
        enriched_info = self._attach_run_metadata(extraction.runs, entities)

        return DocxMaskingResult(
            extraction=extraction,
            masked_text=combined_masked_text,
            masking_info=enriched_info,
        )

    # ------------------------------------------------------------------
    def _apply_entities_to_runs(
        self,
        runs: Sequence[DocxRunSlice],
        entities: List[Dict[str, object]],
    ) -> List[str]:
        """Return updated run texts after applying masking tokens."""
        replacements: List[List[Tuple[int, int, str]]] = [list() for _ in runs]

        # Ensure entities are processed in document order
        sorted_entities = sorted(entities, key=lambda e: e.get("position", (0, 0))[0])

        for entity in sorted_entities:
            start, end = entity.get("position", (0, 0))
            token = entity.get("masking_token", "")
            token_applied = False

            for idx, run_slice in enumerate(runs):
                if end <= run_slice.start:
                    if token_applied:
                        break
                    continue
                if start >= run_slice.end and not token_applied:
                    continue

                overlap_start = max(run_slice.start, start)
                overlap_end = min(run_slice.end, end)
                if overlap_start >= overlap_end:
                    continue

                rel_start = overlap_start - run_slice.start
                rel_end = overlap_end - run_slice.start

                if not token_applied:
                    replacements[idx].append((rel_start, rel_end, str(token)))
                    token_applied = True
                else:
                    replacements[idx].append((rel_start, rel_end, ""))

        # Build new run texts using the collected replacements
        new_texts: List[str] = []
        for run_slice, run_replacements in zip(runs, replacements):
            if not run_replacements:
                new_texts.append(run_slice.text)
                continue

            text = run_slice.text
            result_parts: List[str] = []
            cursor = 0

            for rel_start, rel_end, replacement in sorted(run_replacements, key=lambda r: r[0]):
                if rel_start > cursor:
                    result_parts.append(text[cursor:rel_start])
                elif rel_start < cursor:
                    rel_start = cursor

                result_parts.append(replacement)
                cursor = max(cursor, rel_end)

            if cursor < len(text):
                result_parts.append(text[cursor:])

            new_texts.append("".join(result_parts))

        return new_texts

    def _attach_run_metadata(
        self,
        runs: Sequence[DocxRunSlice],
        entities: List[Dict[str, object]],
    ) -> List[Dict[str, object]]:
        """Enrich masking info with run-level metadata."""
        enriched: List[Dict[str, object]] = []
        for index, entity in enumerate(entities, start=1):
            start, _ = entity.get("position", (0, 0))
            entity_with_meta = dict(entity)
            entity_with_meta.setdefault("entity_id", f"docx_entity_{index}")
            for idx, run_slice in enumerate(runs):
                if run_slice.start <= start < run_slice.end:
                    entity_with_meta["run_index"] = idx
                    entity_with_meta["container"] = run_slice.container
                    entity_with_meta.update(run_slice.metadata)
                    break
            enriched.append(entity_with_meta)
        return enriched
