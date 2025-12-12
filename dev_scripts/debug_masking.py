#!/usr/bin/env python3
"""
debug_masking.py
================

Utility script to inspect the two-stage masking pipeline (regex -> LLM).
For every parsed block it records:
  1. The original block text (input to regex).
  2. Regex matches returned by the rule-based extractor.
  3. The text passed to the LLM after masking regex hits.
  4. The raw JSON payload returned by the LLM call.

The information is saved into a CSV file so it can be reviewed or shared.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))


def load_env() -> None:
    """Manually load environment variables from .env if present."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ[key.strip()] = value.strip().strip('"').strip("'")


async def parse_document(file_path: Path):
    """Run the ProcessingRouter to obtain document blocks."""
    from src.doc_preprocess.core.router import ProcessingRouter

    router = ProcessingRouter()
    parsed = await router.route_document(str(file_path))
    if not parsed.success:
        raise RuntimeError("Document parsing failed")
    return parsed


def serialize(value: Any) -> str:
    """Serialize complex objects to JSON strings for CSV output."""
    try:
        return json.dumps(value, ensure_ascii=False)
    except TypeError:
        return json.dumps(str(value), ensure_ascii=False)


def collect_debug_rows(parsed_document) -> List[Dict[str, Any]]:
    """Iterate over blocks and capture regex + LLM inputs/outputs."""
    from src.data_masking.maskers.document_masker import DocumentMasker

    document_masker = DocumentMasker()
    regex_extractor = document_masker.data_masker.entity_extractor.regex_extractor
    llm_extractor = document_masker.data_masker.entity_extractor.llm_extractor
    llm_enabled = getattr(llm_extractor, "_enabled", False)

    rows: List[Dict[str, Any]] = []

    for block in parsed_document.document_blocks:
        content = block.content or ""
        block_id = block.block_id
        block_type = block.block_type

        if not content.strip():
            continue

        regex_entities = regex_extractor.extract_entities(content)
        masked_for_llm = document_masker._mask_regex_entities_for_llm(content, regex_entities)
        llm_input = document_masker._prepare_llm_input(masked_for_llm, block_type)

        llm_prompt: Optional[str] = None
        if llm_input.strip():
            try:
                llm_prompt = llm_extractor.prompt_template.format(text=llm_input)
            except Exception as exc:  # noqa: BLE001
                llm_prompt = f"<prompt_format_error: {exc}>"

        llm_raw: Optional[Any] = None
        if llm_enabled and llm_prompt:
            try:
                llm_raw = llm_extractor._call_llm(llm_prompt)
            except Exception as exc:  # noqa: BLE001
                llm_raw = {"error": str(exc)}

        rows.append(
            {
                "block_id": block_id,
                "block_type": block_type,
                "processing_type": block.processing_type,
                "regex_input": content,
                "regex_entities": serialize(regex_entities),
                "llm_input": llm_input,
                "llm_prompt": llm_prompt,
                "llm_raw_output": serialize(llm_raw),
            }
        )

    return rows


def write_csv(rows: List[Dict[str, Any]], output_path: Path) -> None:
    """Write captured rows to CSV."""
    if not rows:
        print("No rows to write. Document may have no text blocks.")
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "block_id",
        "block_type",
        "processing_type",
        "regex_input",
        "regex_entities",
        "llm_input",
        "llm_prompt",
        "llm_raw_output",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    load_env()

    parser = argparse.ArgumentParser(
        description="Inspect regex/LLM inputs and outputs for each document block."
    )
    parser.add_argument("file", help="Path to the source document (PDF/DOCX/PPTX/Image).")
    parser.add_argument(
        "--output",
        "-o",
        help="Optional CSV output path. Defaults to data/dev_outputs/debug_masking_<timestamp>.csv",
    )
    args = parser.parse_args()

    file_path = Path(args.file).resolve()
    if not file_path.exists():
        raise SystemExit(f"Input file not found: {file_path}")

    parsed_document = asyncio.run(parse_document(file_path))
    rows = collect_debug_rows(parsed_document)

    if args.output:
        output_path = Path(args.output).resolve()
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"debug_masking_{ts}.csv"
        output_path = PROJECT_ROOT / "data" / "dev_outputs" / default_name

    write_csv(rows, output_path)
    print(f"Wrote masking debug CSV to {output_path} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
