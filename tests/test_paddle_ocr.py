#!/usr/bin/env python3
"""
Test script to directly call PaddleOCR API with a PDF file
"""

import httpx
import base64
import json
import asyncio
import os
from pathlib import Path

from dev_scripts._paths import SAMPLES_DIR, DEBUG_DIR

async def test_paddle_ocr_api():
    """Test PaddleOCR API with the debug PDF file"""

    # Configuration
    api_url = "https://api.ai.antalpha.com/v1/paddleOCR/ocr"
    api_key = "docling-antalpha666"

    # Test both PDF and PNG files
    test_files = [
        {
            "path": str(SAMPLES_DIR / "debug_page_1.pdf"),
            "fileType": 0,  # PDF
            "name": "PDF",
        },
        {
            "path": str(SAMPLES_DIR / "debug_page_1.png"),
            "fileType": 1,  # Image
            "name": "PNG",
        },
    ]

    for test_file in test_files:
        file_path = test_file["path"]
        file_type = test_file["fileType"]
        file_name = test_file["name"]

        print(f"\n{'='*60}")
        print(f"Testing {file_name} file: {file_path}")
        print(f"{'='*60}")

        # Check if file exists
        if not os.path.exists(file_path):
            print(f"{file_name} file not found: {file_path}")
            continue

        try:
            # Read and encode file
            with open(file_path, "rb") as f:
                file_content = f.read()
                file_base64 = base64.b64encode(file_content).decode("utf-8")

            print(f"File size: {len(file_content)} bytes")
            print(f"Base64 size: {len(file_base64)} characters")

            # 正确的API调用格式-根据截图
            request_data = {
                "file": file_base64,  # 文件的base64编码
                "fileType": file_type,  # 0=PDF, 1=图像
                "visualize": False,  # 是否返回可视化结果
            }

            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

            print(f"使用正确格式调用PaddleOCR API...")
            print(f"fileType: {file_type} ({'PDF' if file_type==0 else '图像'})")
            print(f"visualize: False")

            # Make API call
            async with httpx.AsyncClient(timeout=300.0) as client:
                response = await client.post(api_url, headers=headers, json=request_data)

                print(f"Response status: {response.status_code}")
                print(f"Response headers: {dict(response.headers)}")

                if response.status_code == 200:
                    result = response.json()
                    print(f"API call successful!")
                    print(f"Response structure:")
                    print(f"Top-level keys: {list(result.keys())}")

                    # 保存结果到文件
                    output_file = str((DEBUG_DIR / f"paddle_ocr_{file_name.lower()}_result.json").resolve())
                    with open(output_file, "w", encoding="utf-8") as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                    print(f"{file_name} result saved to: {output_file}")

                    # 尝试提取文本内容
                    if "result" in result and "ocrResults" in result["result"]:
                        ocr_results = result["result"]["ocrResults"]
                        print(f"\n=== {file_name} 提取的文本 ===")

                        for page_idx, page_result in enumerate(ocr_results):
                            if "prunedResult" in page_result:
                                pruned = page_result["prunedResult"]
                                if "rec_texts" in pruned:
                                    texts = pruned["rec_texts"]
                                    scores = pruned.get("rec_scores", [])

                                    print(f"页面 {page_idx+1}: 识别到 {len(texts)} 行文本")
                                    for i, text in enumerate(texts[:10]):  # 只显示前10行
                                        score = scores[i] if i < len(scores) else 0
                                        print(f"{i+1:2d}. '{text}' (置信度: {score:.3f})")

                                    if len(texts) > 10:
                                        print(f"...还有 {len(texts)-10} 行文本")
                else:
                    print(f"{file_name} API call failed")
                    print(f"Response text: {response.text}")

        except Exception as e:
            print(f"{file_name} Error: {str(e)}")
            import traceback

            traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_paddle_ocr_api())
