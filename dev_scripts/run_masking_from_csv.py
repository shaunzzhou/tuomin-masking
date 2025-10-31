#!/usr/bin/env python3
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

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


def parse_json_field(raw: str) -> Any:
    if raw is None or raw == "":
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def read_content_list(csv_path: Path) -> List[Dict[str, Any]]:
    import csv

    csv.field_size_limit(sys.maxsize)

    with csv_path.open("r", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows: List[Dict[str, Any]] = []
        for row in reader:
            item = {
                "block_id": row.get("block_id", ""),
                "block_type": row.get("block_type", ""),
                "processing_type": row.get("processing_type", "text"),
                "level": int(row.get("level", 0) or 0),
                "confidence": float(row.get("confidence", 1.0) or 1.0),
                "content": row.get("content", ""),
                "processing_method": row.get("processing_method", "unknown"),
                "postprocess_data": parse_json_field(row.get("postprocess_data")),
                "coordinates": parse_json_field(row.get("coordinates")),
                "metadata": parse_json_field(row.get("metadata")),
            }
            rows.append(item)
    return rows


def run_masking(content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    from src.data_masking.maskers.document_masker import DocumentMasker

    masker = DocumentMasker()
    masking_input = [
        {
            "block_id": item["block_id"],
            "content": item["content"],
            "processing_type": item["processing_type"],
            "block_type": item.get("block_type", "paragraph"),
            "postprocess_data": item.get("postprocess_data") or {},
        }
        for item in content_list
    ]
    return masker.mask_document(masking_input)


def build_output_payload(
    content_list: List[Dict[str, Any]],
    masking_result: Dict[str, Any],
) -> Dict[str, Any]:
    from src.data_masking.maskers.data_masker import DataMasker

    blocks_by_id = {item["block_id"]: item for item in content_list}
    data_masker = DataMasker(enable_change_tracking=False)

    entities_by_type: Counter[str] = Counter()
    entities_by_source: Counter[str] = Counter()
    block_results: List[Dict[str, Any]] = []

    for item in masking_result.get("content_with_entities", []):
        block_id = item.get("block_id")
        detected_entities = item.get("detected_entities", [])
        original_item = blocks_by_id.get(block_id, {})
        original_text = item.get("content", "")
        postprocess = original_item.get("postprocess_data") or {}
        metadata = original_item.get("metadata") or {}
        page_index = metadata.get("page_index")
        if page_index is None:
            page_index = postprocess.get("page_index")
        masked_text, masking_info = data_masker.mask_text_with_entities(
            original_text, detected_entities
        )

        for entity in detected_entities:
            label = entity.get("label", "unknown")
            source = entity.get("detected_by", "unknown")
            entities_by_type[label] += 1
            entities_by_source[source] += 1

        block_results.append(
            {
                "block_id": block_id,
                "block_type": original_item.get("block_type"),
                "processing_type": item.get("processing_type"),
                "content": original_text,
                "detected_entities": detected_entities,
                "masked_content": masked_text,
                "masking_info": masking_info,
                "level": original_item.get("level"),
                "page_index": page_index,
            }
        )

    return {
        "success": masking_result.get("success", False),
        "message": masking_result.get("message"),
        "total_entities": masking_result.get("total_entities", 0),
        "entities_by_type": dict(entities_by_type),
        "entities_by_source": dict(entities_by_source),
        "blocks": block_results,
        "warnings": masking_result.get("warnings", []),
    }


def write_entities_csv(payload: Dict[str, Any], csv_path: Path) -> None:
    import csv

    rows: List[Dict[str, Any]] = []
    for block in payload.get("blocks", []):
        block_id = block.get("block_id")
        block_type = block.get("block_type")
        processing_type = block.get("processing_type")
        content = block.get("content", "")
        detected_entities = block.get("detected_entities", [])
        masking_info = block.get("masking_info", [])
        masking_map = {
            tuple(info.get("position", ())): info for info in masking_info if info.get("position")
        }

        for entity in detected_entities:
            position = (entity.get("start"), entity.get("end"))
            mask_details = masking_map.get(position, {})
            rows.append(
                {
                    "block_id": block_id,
                    "block_type": block_type,
                    "processing_type": processing_type,
                    "entity_label": entity.get("label"),
                    "detected_by": entity.get("detected_by"),
                    "confidence": entity.get("confidence"),
                    "start": entity.get("start"),
                    "end": entity.get("end"),
                    "original_text": entity.get("text"),
                    "masking_token": mask_details.get("masking_token"),
                    "masked_content": block.get("masked_content"),
                    "block_content": content,
                }
            )

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as csvfile:
        if not rows:
            csvfile.write("")
            return
        fieldnames = [
            "block_id",
            "block_type",
            "processing_type",
            "entity_label",
            "detected_by",
            "confidence",
            "start",
            "end",
            "original_text",
            "masking_token",
            "masked_content",
            "block_content",
        ]
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    load_env()

    parser = argparse.ArgumentParser(
        description="Run document masking logic on a content_list exported to CSV."
    )
    parser.add_argument("csv", help="Path to the content_list CSV.")
    parser.add_argument(
        "--json",
        help="Optional path for the masking result JSON output.",
    )
    parser.add_argument(
        "--entities-csv",
        dest="entities_csv",
        help="Optional path for the masking entities CSV output.",
    )
    args = parser.parse_args()

    csv_path = Path(args.csv).resolve()
    if not csv_path.exists():
        raise SystemExit(f"CSV file not found: {csv_path}")

    content_list = read_content_list(csv_path)
    if not content_list:
        raise SystemExit("CSV did not contain any content rows.")

    masking_result = run_masking(content_list)
    payload = build_output_payload(content_list, masking_result)

    if args.json:
        json_path = Path(args.json).resolve()
    else:
        default_json_name = csv_path.stem + "_masking_result.json"
        json_path = csv_path.with_name(default_json_name)

    json_path.parent.mkdir(parents=True, exist_ok=True)
    with json_path.open("w", encoding="utf-8") as json_file:
        json.dump(payload, json_file, ensure_ascii=False, indent=2)

    if args.entities_csv:
        csv_output_path = Path(args.entities_csv).resolve()
    else:
        default_csv_name = csv_path.stem + "_masking_entities.csv"
        csv_output_path = csv_path.with_name(default_csv_name)

    write_entities_csv(payload, csv_output_path)

    print(f"Wrote masking debug payload to {json_path}")
    print(f"Wrote entity summary CSV to {csv_output_path}")
    print(f"Total entities: {payload.get('total_entities', 0)}")


if __name__ == "__main__":
    main()
