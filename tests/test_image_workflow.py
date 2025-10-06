#!/usr/bin/env python3
"""
测试图像处理工作流
"""

import asyncio
import os
import sys
import logging
from pathlib import Path
from dotenv import load_dotenv

# 添加项目路径到sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# 加载环境变量
env_path = PROJECT_ROOT / '.env'
load_dotenv(env_path)

DATA_DIR = PROJECT_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
DEV_OUTPUT_DIR = DATA_DIR / "dev_outputs"
DEBUG_DIR = DATA_DIR / "debug"
DEV_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DEBUG_DIR.mkdir(parents=True, exist_ok=True)

from src.doc_preprocess.parser_router import ProcessingRouter

# 配置日志
logging.basicConfig(level=logging.INFO)


async def test_image_processing():
    """测试图像处理工作流"""
    
    # 测试图像文件路径
    image_path = str(SAMPLES_DIR / "debug_page_1.png")
    output_dir = str(DEV_OUTPUT_DIR / "test_output")
    
    print("测试图像处理工作流")
    print(f"图像文件: {image_path}")
    print(f"输出目录: {output_dir}")
    print("=" * 60)
    
    # 检查环境变量
    print("环境变量检查:")
    print(f"PADDLE_OCR_API_URL: {os.getenv('PADDLE_OCR_API_URL', '未设置')}")
    print(f"PADDLE_OCR_API_KEY: {'已设置' if os.getenv('PADDLE_OCR_API_KEY') else '未设置'}")
    print()
    
    # 检查文件是否存在
    if not os.path.exists(image_path):
        print(f"图像文件不存在: {image_path}")
        return
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    try:
        # 初始化路由器
        router = ProcessingRouter()
        
        # 获取路由策略
        strategy = router.get_routing_strategy(image_path)
        print("路由策略:")
        for key, value in strategy.items():
            print(f"{key}: {value}")
        print()
        
        # 处理图像文件
        print("开始处理图像...")
        parsed_doc = await router.route_document(image_path, output_dir)
        
        print("\n图像处理完成!")
        print(f"处理结果:")
        print(f"成功: {parsed_doc.success}")
        print(f"文本块数量: {len(parsed_doc.document_blocks)}")
        print(f"文档信息: {parsed_doc.document_info}")
        print(f"处理统计: {parsed_doc.processing_stats}")
        
        if parsed_doc.warnings:
            print(f"警告信息: {parsed_doc.warnings}")
        
        # 显示提取的文本内容
        print(f"\n提取的文本内容:")
        print("-" * 40)
        for i, block in enumerate(parsed_doc.document_blocks[:10]):  # 只显示前10个块
            print(f"Block{i+1}({block.block_type}):")
            print(f"置信度: {block.confidence:.3f}")
            print(f"内容: '{block.content[:100]}{'...' if len(block.content) > 100 else ''}'")
            if block.coordinates:
                print(f"坐标: {block.coordinates}")
            print()
        
        if len(parsed_doc.document_blocks) > 10:
            print(f"...还有{len(parsed_doc.document_blocks) - 10}个文本块")
        
    except Exception as e:
        print(f"图像处理失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_image_processing())