#!/usr/bin/env python3
from pathlib import Path

import httpx

from dev_scripts.export_content_list import load_env
from dev_scripts.run_masking_from_csv import read_content_list
from src.data_masking.maskers.document_masker import DocumentMasker


def main() -> None:
    load_env()
    csv_path = Path("data/dev_outputs/test_content_list.csv")
    content_list = read_content_list(csv_path)
    target = next(item for item in content_list if item["block_id"] == "page8_table1")

    masker = DocumentMasker()
    llm = masker.data_masker.entity_extractor.llm_extractor
    segment = masker._prepare_llm_input(
        target["content"], target.get("block_type", "paragraph")
    )
    prompt = llm.prompt_template.format(
        text=segment,
        segment_id="debug_segment",
        label_options=", ".join(llm.label_options),
    )
    print(prompt)

    print("LLM enabled:", llm._enabled)
    if not llm._enabled:
        print("LLM is disabled; skipping call.")
        return

    headers = {"Content-Type": "application/json"}
    if llm.api_key:
        headers["Authorization"] = f"Bearer {llm.api_key}"
    headers.update(llm.extra_headers)

    payload = {
        "model": llm.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": llm.temperature,
    }

    client = llm._client or httpx.Client(timeout=llm.timeout)
    close_after = client is not llm._client

    try:
        response = client.post(llm.endpoint, headers=headers, json=payload)
        print("HTTP status:", response.status_code)
        print("Raw response text:")
        print(response.text)
        response.raise_for_status()
        data = response.json()
    finally:
        if close_after:
            client.close()

    parsed = llm._parse_response_payload(data)
    print("\nParsed spans:")
    print(parsed)


if __name__ == "__main__":
    main()
