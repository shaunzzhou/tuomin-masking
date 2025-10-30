#!/usr/bin/env python3
"""
Diagnostic helper for the masking pipeline (steps 4–6).

This script focuses on the post-preprocessing stages:
    Step 4: Document masking (regex + LLM) via DocumentMasker
    Step 5: Data rebuild – inspecting MaskedBlock objects produced by the full pipeline
    Step 6: Coordinate mapping – applying mask regions back to the PDF coordinates

It reuses the logging helpers from `inspect_step_outputs.py` so the output format matches
the existing tooling while narrowing the scope to the later stages of the workflow.
"""

from __future__ import annotations

import argparse
import asyncio
from copy import deepcopy
from pathlib import Path
from typing import Iterable, List

from dev_scripts.inspect_step_outputs import OutputInspector  # type: ignore[override]
from src.core.schemas import MaskedBlock, MaskingResult, ParsedDocument
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.pdf.mask_mapper import apply_mask_regions
from src.doc_preprocess.pdf.layout_pdf import LayoutPDFParser
from src.services.masking_service import MaskingService
from src.core.file_manager import FileManager
from src.doc_postprocess.core.output_manager import OutputManager
from src.doc_preprocess.core.router import ProcessingRouter


def _build_content_list(parsed_document: ParsedDocument) -> List[dict]:
    """Mirror step2 conversion logic (DocumentBlock -> content item dict)."""
    content_list: List[dict] = []
    for block in parsed_document.document_blocks:
        item = {
            "type": block.block_type,
            "content": block.content,
            "level": block.level,
            "processing_type": block.processing_type,
            "block_id": block.block_id,
        }
        if block.coordinates:
            item["coordinates"] = block.coordinates
        if block.metadata:
            item["metadata"] = block.metadata
        content_list.append(item)
    return content_list


async def _run_full_masking(sample_file: Path) -> MaskingResult:
    """Execute the complete MaskingService pipeline and return its MaskingResult payload."""
    file_manager = FileManager(ttl_minutes=10)
    output_manager = OutputManager("data/outputs", "uploads")
    document_masker = DocumentMasker()
    processing_router = ProcessingRouter()

    masking_service = MaskingService(
        file_manager=file_manager,
        document_masker=document_masker,
        processing_router=processing_router,
        output_manager=output_manager,
        upload_dir=Path("uploads"),
        output_dir=Path("data/outputs"),
    )

    file_bytes = sample_file.read_bytes()
    service_result = await masking_service.process_document(
        file_name=sample_file.name,
        file_bytes=file_bytes,
        masking_options={},
    )
    return service_result.masking_result


def _inspect_step4(inspector: OutputInspector, content_list: List[dict]) -> None:
    """Run and log step4 (DocumentMasker two-stage detection) using OutputInspector helpers."""
    inspector.print_header(4, "Document Masking Output (Two-Stage Entity Detection)")

    document_masker = DocumentMasker()
    items_to_process = [
        {
            "content": item.get("content", ""),
            "block_id": item.get("block_id", "unknown"),
            "processing_type": item.get("processing_type", "text"),
            "postprocess_data": {},
        }
        for item in content_list
    ]

    inspector.log_and_print(f"Running DocumentMasker on {len(items_to_process)} items …")
    mask_result = document_masker.mask_document(items_to_process)
    inspector.log_and_print(f"Masking completed: success={mask_result.get('success')}, "
                            f"total_entities={mask_result.get('total_entities', 0)}")

    inspector.print_data("content_with_entities", mask_result.get("content_with_entities", []))


def _inspect_step5(inspector: OutputInspector,
                   parsed_document: ParsedDocument,
                   masking_result: MaskingResult) -> List[MaskedBlock]:
    """Inspect the data rebuild stage by analysing MaskedBlock objects."""
    inspector.print_header(5, "Data Rebuild Output (MaskingResult -> MaskedBlock)")

    original_blocks = parsed_document.document_blocks
    masked_blocks = masking_result.masked_blocks

    inspector.log_and_print(f"Original blocks: {len(original_blocks)}")
    inspector.log_and_print(f"Masked blocks:   {len(masked_blocks)}")
    inspector.log_and_print(f"Masking records: {len(masking_result.masking_records)}")

    block_lookup = {block.block_id: block for block in original_blocks}

    for idx, masked_block in enumerate(masked_blocks[:3]):
        inspector.log_and_print(f"\n[{idx}] Block ID: {masked_block.block_id}")
        original = block_lookup.get(masked_block.block_id)
        if original:
            inspector.log_and_print(f"  Original snippet: {original.content[:80]!r}")
        inspector.log_and_print(f"  Masked snippet:   {masked_block.masked_content[:80]!r}")
        inspector.log_and_print(f"  Has sensitive data: {masked_block.has_sensitive_data}")
        inspector.log_and_print(f"  Entities in block:  {len(masked_block.entities_in_block)}")
        inspector.log_and_print(f"  Mask regions:       {len(masked_block.mask_regions)}")

    inspector.print_data("MaskedBlocks (full)", masked_blocks)
    inspector.print_data("MaskingRecords", masking_result.masking_records)

    return masked_blocks


def _clone_blocks_without_regions(masked_blocks: Iterable[MaskedBlock]) -> List[MaskedBlock]:
    """Create shallow copies of MaskedBlock instances with mask_regions cleared."""
    clones: List[MaskedBlock] = []
    for block in masked_blocks:
        clone = MaskedBlock(
            block_id=block.block_id,
            block_type=block.block_type,
            processing_type=block.processing_type,
            coordinates=deepcopy(block.coordinates),
            confidence=block.confidence,
            metadata=deepcopy(block.metadata),
            masked_content=block.masked_content,
            mask_regions=[],
            has_sensitive_data=block.has_sensitive_data,
            entities_in_block=list(block.entities_in_block),
            original_content=block.original_content,
            recovery_data=deepcopy(block.recovery_data),
        )
        clones.append(clone)
    return clones


def _inspect_step6(inspector: OutputInspector,
                   parsed_document: ParsedDocument,
                   masked_blocks: List[MaskedBlock]) -> None:
    """Inspect coordinate mapping by re-running apply_mask_regions on cleared clones."""
    inspector.print_header(6, "Coordinate Mapping Output (apply_mask_regions)")

    original_blocks = parsed_document.document_blocks
    cloned_blocks = _clone_blocks_without_regions(masked_blocks)

    inspector.log_and_print(f"Original blocks: {len(original_blocks)}")
    inspector.log_and_print(f"Masked block clones (pre-mapping regions): "
                            f"{sum(len(b.mask_regions) for b in cloned_blocks)}")

    apply_mask_regions(original_blocks, cloned_blocks)

    total_regions = sum(len(b.mask_regions) for b in cloned_blocks)
    inspector.log_and_print(f"Masked block clones (post-mapping regions): {total_regions}")

    blocks_with_regions = [block for block in cloned_blocks if block.mask_regions]
    inspector.log_and_print(f"Blocks with regions after mapping: {len(blocks_with_regions)}")

    for idx, block in enumerate(blocks_with_regions[:3]):
        inspector.log_and_print(f"\n[{idx}] Block ID: {block.block_id}")
        inspector.log_and_print(f"  Region count: {len(block.mask_regions)}")
        inspector.log_and_print(f"  Original snippet: {block.original_content[:80]!r}")
        inspector.log_and_print(f"  Masked snippet:   {block.masked_content[:80]!r}")
        if block.mask_regions:
            inspector.log_and_print(f"  First region: {block.mask_regions[0]}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect masking pipeline steps 4-6 (masking, rebuild, coordinate mapping)",
    )
    parser.add_argument("pdf_file", help="Path to the PDF file to inspect")
    parser.add_argument(
        "--output",
        "-o",
        help="Optional output file for the combined log (default: data/debug/post_masking_steps.txt)",
    )
    args = parser.parse_args()

    sample_file = Path(args.pdf_file).resolve()
    if not sample_file.exists():
        raise FileNotFoundError(f"Sample file not found: {sample_file}")

    output_file = Path(args.output) if args.output else Path("data/debug/post_masking_steps.txt")
    inspector = OutputInspector(sample_file, output_file)

    inspector.log_and_print(">>> Starting post-preprocessing inspection (steps 4-6)")

    parser_engine = LayoutPDFParser()
    parsed_document = parser_engine.parse_document(str(sample_file))
    content_list = _build_content_list(parsed_document)

    _inspect_step4(inspector, content_list)

    masking_result = asyncio.run(_run_full_masking(sample_file))
    inspector.log_and_print("\nMaskingService pipeline completed; analysing outputs …")

    masked_blocks = _inspect_step5(inspector, parsed_document, masking_result)
    _inspect_step6(inspector, parsed_document, masked_blocks)

    inspector.log_and_print(f"\nInspection finished. Detailed log written to: {inspector.output_file}")


if __name__ == "__main__":
    main()
