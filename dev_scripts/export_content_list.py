#!/usr/bin/env python3
import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Dict, Any, List

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.append(str(project_root))


def load_env() -> None:
    env_path = project_root / ".env"
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as env_file:
        for line in env_file:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ[key.strip()] = value.strip().strip('"').strip("'")


def prepare_postprocess_data(block: "DocumentBlock", processing_method: str) -> Dict[str, Any]:
    metadata = block.metadata or {}
    if processing_method == "layout_pdf":
        return {
            "format_type": "pdf",
            "spans": metadata.get("spans", []),
            "char_spans": metadata.get("char_spans", []),
            "coordinates": block.coordinates,
            "page_index": metadata.get("page_index", 0),
            "font_info": {"font_name": None, "font_size": None},
        }
    if processing_method == "docx":
        return {
            "format_type": "docx",
            "run_index": metadata.get("run_index"),
            "paragraph_index": metadata.get("paragraph_index"),
            "container": metadata.get("container"),
        }
    if processing_method in {"paddle_ocr", "paddle_ocr_image"}:
        return {
            "format_type": "image_ocr",
            "coordinates": block.coordinates,
            "original_coordinates": metadata.get("original_coordinates"),
            "ocr_segments": metadata.get("ocr_segments", []),
            "image_xref": metadata.get("image_xref"),
        }
    if processing_method == "pptx":
        return {
            "format_type": "pptx",
            "run_index": metadata.get("run_index"),
            "paragraph_index": metadata.get("paragraph_index"),
            "container": metadata.get("container"),
        }
    return {"format_type": "unknown", "coordinates": block.coordinates, "metadata": metadata}


async def build_content_list(file_path: Path) -> Dict[str, Any]:
    from src.doc_preprocess.core.router import ProcessingRouter

    router = ProcessingRouter()
    parsed_document = await router.route_document(str(file_path))
    processing_method = parsed_document.document_info.get("processing_method", "unknown")

    content_list: List[Dict[str, Any]] = []
    for block in parsed_document.document_blocks:
        item = {
            "block_id": block.block_id,
            "block_type": block.block_type,
            "processing_type": block.processing_type,
            "level": block.level,
            "confidence": block.confidence,
            "content": block.content,
            "coordinates": block.coordinates,
            "metadata": block.metadata,
            "postprocess_data": prepare_postprocess_data(block, processing_method),
            "processing_method": processing_method,
        }
        content_list.append(item)

    return {
        "content_list": content_list,
        "document_info": parsed_document.document_info,
        "processing_stats": parsed_document.processing_stats,
        "warnings": parsed_document.warnings or [],
    }


def write_csv(rows: List[Dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "block_id",
        "block_type",
        "processing_type",
        "level",
        "confidence",
        "content",
        "processing_method",
        "postprocess_data",
        "coordinates",
        "metadata",
    ]

    with output_path.open("w", encoding="utf-8", newline="") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            serialised = row.copy()
            for key in ("postprocess_data", "coordinates", "metadata"):
                serialised[key] = json.dumps(serialised.get(key), ensure_ascii=False)
            writer.writerow(serialised)


async def async_main(args: argparse.Namespace) -> None:
    file_path = Path(args.input).resolve()
    if not file_path.exists():
        raise SystemExit(f"Input file not found: {file_path}")

    result = await build_content_list(file_path)
    content_list = result["content_list"]

    if args.csv:
        csv_path = Path(args.csv).resolve()
    else:
        default_name = file_path.stem + "_content_list.csv"
        csv_path = project_root / "data" / "dev_outputs" / default_name

    write_csv(content_list, csv_path)

    if args.json:
        json_path = Path(args.json).resolve()
        json_path.parent.mkdir(parents=True, exist_ok=True)
        with json_path.open("w", encoding="utf-8") as json_file:
            json.dump(result, json_file, ensure_ascii=False, indent=2)

    print(f"Extracted {len(content_list)} content blocks to {csv_path}")
    if args.json:
        print(f"Saved structured debug data to {json_path}")


def main() -> None:
    load_env()

    parser = argparse.ArgumentParser(
        description="Extract content_list from a source file and write it to CSV."
    )
    parser.add_argument("input", help="Path to the source document (PDF/DOCX/PPTX/Image).")
    parser.add_argument("--csv", help="Optional path for the generated CSV file.")
    parser.add_argument(
        "--json",
        help="Optional path to dump the structured content_list payload as JSON.",
    )
    args = parser.parse_args()

    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
