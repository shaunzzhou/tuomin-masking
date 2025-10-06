#!/usr/bin/env python3
"""
测试重新组织后的doc_preprocess模块结构
"""

import sys
import os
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


def test_imports():
    """测试所有模块导入是否正常"""
    print("测试重新组织后的模块导入...")
    
    try:
        # 测试核心路由器
        from src.doc_preprocess.core.router import ProcessingRouter
        print("核心路由器导入成功")
        
        # 测试解析器
        from src.doc_preprocess.parsers.paddle_ocr import PaddleOCRDocumentParser
        from src.doc_preprocess.parsers.docling import DoclingDocumentParser
        print("文档解析器导入成功")
        
        # 测试图像处理
        from src.doc_preprocess.image.ocr_parser import PaddleOCRImageParser
        from src.doc_preprocess.image.masking_converter import ImageToMaskingConverter
        print("图像处理模块导入成功")
        
        # 测试遗留模块
        from src.doc_preprocess.pdf.magic_pdf import process_pdf_file
        print("遗留模块导入成功")
        
        # 测试主模块导入
        from src.doc_preprocess import (
            ProcessingRouter,
            PaddleOCRDocumentParser,
            DoclingDocumentParser,
            PaddleOCRImageParser,
            ImageToMaskingConverter,
            process_pdf_file
        )
        print("主模块统一导入成功")
        
        return True
        
    except ImportError as e:
        print(f"导入失败: {e}")
        return False


def test_functionality():
    """测试基本功能是否正常"""
    print("\n测试基本功能...")
    
    try:
        from src.doc_preprocess import ProcessingRouter, PaddleOCRImageParser
        
        # 测试路由器初始化
        router = ProcessingRouter()
        print("路由器初始化成功")
        
        # 测试图像解析器初始化
        image_parser = PaddleOCRImageParser()
        config_valid = image_parser.validate_config()
        print(f"图像解析器初始化成功(配置有效: {config_valid})")
        
        # 测试路由策略
        test_image = str(SAMPLES_DIR / "debug_page_1.png")
        if os.path.exists(test_image):
            strategy = router.get_routing_strategy(test_image)
            print(f"路由策略获取成功: {strategy['recommended_processor']}")
        
        return True
        
    except Exception as e:
        print(f"功能测试失败: {e}")
        return False


def show_new_structure():
    """显示新的目录结构"""
    print("\n新的目录结构:")
    print("src/doc_preprocess/")
    print("├── __init__.py  # 主模块入口")
    print("├── core/")
    print("│   ├── __init__.py")
    print("│   └── router.py  # 智能路由器")
    print("├── parsers/")
    print("│   ├── __init__.py")
    print("│   ├── paddle_ocr.py  # PaddleOCR文档解析器")
    print("│   └── docling.py  # Docling解析器")
    print("├── image/")
    print("│   ├── __init__.py")
    print("│   ├── ocr_parser.py  # 专用图像OCR解析器")
    print("│   └── masking_converter.py  # 图像脱敏转换器")
    print("└── legacy/")
    print("    ├── __init__.py")
    print("    └── pdf2md.py  # 向后兼容支持")


if __name__ == "__main__":
    print("测试重新组织后的doc_preprocess模块结构")
    print("=" * 60)
    
    show_new_structure()
    
    print("\n" + "=" * 60)
    import_success = test_imports()
    
    if import_success:
        function_success = test_functionality()
        
        if function_success:
            print("\n所有测试通过！新的模块结构工作正常")
        else:
            print("\n功能测试失败，需要进一步调试")
    else:
        print("\n导入测试失败，需要修复导入路径")
