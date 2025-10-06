#!/usr/bin/env python3
"""
测试OCR坐标修复效果
"""

import asyncio
import os
import sys
from pathlib import Path

# 设置OCR API环境变量（必要时覆盖为测试值）
os.environ.setdefault("PADDLE_OCR_API_URL", "https://api.ai.antalpha.com/v1/paddleOCR/ocr")
os.environ.setdefault("PADDLE_OCR_API_KEY", "test-api-key-for-development")

from dev_scripts._paths import (
    PROJECT_ROOT,
    DATA_DIR,
    SAMPLES_DIR,
    DEV_OUTPUT_DIR,
    DEBUG_DIR,
    UPLOADS_DIR,
)

sys.path.insert(0, str(PROJECT_ROOT))

from src.doc_preprocess.image.ocr_parser import PaddleOCRImageParser


async def test_coordinate_fix():
    """测试坐标修复效果"""
    
    # 测试图像路径-使用原始图像文件
    test_image = str((SAMPLES_DIR / "debug_page_1.png").resolve())
    
    if not os.path.exists(test_image):
        print(f"测试图像不存在: {test_image}")
        print("请确保图像文件存在")
        return
    
    print("🧪开始测试OCR坐标修复...")
    print(f"测试图像: {test_image}")
    print("=" * 60)
    
    try:
        # 初始化OCR解析器
        parser = PaddleOCRImageParser()
        
        # 检查配置
        if not parser.validate_config():
            print("OCR解析器配置无效")
            return
        
        print("OCR解析器配置验证通过")
        print()
        
        # 解析图像
        print("开始解析图像...")
        parsed_doc = await parser.parse_image(test_image)
        
        if parsed_doc.success:
            print("图像解析成功!")
            print(f"识别到{len(parsed_doc.document_blocks)}个文本块")
            print()
            
            # 显示前几个文本块的详细信息
            print("文本块详细信息:")
            print("-" * 40)
            
            for i, block in enumerate(parsed_doc.document_blocks[:5]):  # 只显示前5个
                print(f"块{i+1}:")
                print(f"内容: '{block.content[:50]}{'...' if len(block.content) > 50 else ''}'")
                print(f"置信度: {block.confidence:.3f}")
                
                if block.coordinates:
                    coords = block.coordinates
                    print(f"矩形框: x={coords['x']:.1f}, y={coords['y']:.1f}, "
                          f"w={coords['width']:.1f}, h={coords['height']:.1f}")
                else:
                    print("无坐标信息")
                
                # 显示原始坐标（如果有）
                if hasattr(block, 'metadata') and block.metadata and 'original_coordinates' in block.metadata:
                    original_coords = block.metadata['original_coordinates']
                    if original_coords:
                        print(f"原始四边形: {original_coords}")
                
                print()
            
            if len(parsed_doc.document_blocks) > 5:
                print(f"...还有{len(parsed_doc.document_blocks) - 5}个文本块")
            
            print("调试图像生成位置:")
            debug_dir = str((DEBUG_DIR / "ocr_coordinates").resolve())
            base_name = Path(test_image).stem
            print(f"标准OCR框: {debug_dir}/{base_name}_ocr_boxes.png")
            print(f"详细调试图: {debug_dir}/{base_name}_detailed_debug.png")
        
        else:
            print("图像解析失败")
    
    except Exception as e:
        print(f"测试失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_coordinate_fix())
