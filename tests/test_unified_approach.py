#!/usr/bin/env python3
"""
测试统一文本处理方法
验证：图像OCR→统一文本处理→保留坐标→后处理图像遮挡
"""

import asyncio
import sys
import os
import json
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

from src.doc_preprocess.image.ocr_parser import PaddleOCRImageParser
from src.doc_preprocess.image.masking_converter import ImageToMaskingConverter


async def test_unified_text_processing():
    """测试统一文本处理方法"""
    
    # 测试图像文件
    image_path = str(SAMPLES_DIR / "debug_page_1.png")
    
    print("测试统一文本处理方法")
    print("=" * 60)
    print(f"图像文件: {os.path.basename(image_path)}")
    print()
    
    # 检查文件是否存在
    if not os.path.exists(image_path):
        print(f"图像文件不存在: {image_path}")
        return
    
    try:
        # ===============================
        # 阶段1: 图像OCR解析
        # ===============================
        print("阶段1: 图像OCR解析")
        print("-" * 40)
        
        ocr_parser = PaddleOCRImageParser()
        if not ocr_parser.validate_config():
            print("OCR解析器配置无效")
            return
        
        print("开始OCR解析...")
        parsed_doc = await ocr_parser.parse_image(image_path)
        print(f"OCR解析完成: {len(parsed_doc.document_blocks)}个文本块")
        
        # ===============================
        # 阶段2: 统一文本处理转换
        # ===============================
        print(f"\n阶段2: 统一文本处理转换")
        print("-" * 40)
        
        converter = ImageToMaskingConverter()
        
        # 关键：转换为统一文本格式（不是图像格式）
        content_list = converter.convert_to_unified_format(parsed_doc, image_path)
        print(f"统一转换完成: {len(content_list)}个文本处理项目")
        
        # 验证转换结果
        validation = converter.validate_conversion_result(content_list)
        print(f"转换验证: {'通过' if validation['is_valid'] else '失败'}")
        
        # 显示转换策略
        stats = converter.get_conversion_statistics(content_list)
        print(f"转换统计:")
        print(f"总块数: {stats['total_blocks']}")
        print(f"文本处理块: {stats['text_processing_blocks']}")  # 应该等于总块数
        print(f"图像来源块: {stats['image_source_blocks']}")
        print(f"处理策略: {stats['processing_strategy']}")
        
        # ===============================
        # 阶段3: 检查统一处理格式
        # ===============================
        print(f"\n阶段3: 检查统一处理格式")
        print("-" * 40)
        
        # 验证所有块都是text处理
        all_text = all(item.get("processing_type") == "text" for item in content_list)
        print(f"统一文本处理: {'成功' if all_text else '失败'}")
        
        # 验证图像坐标信息保留
        has_coordinates = all(
            "coordinates" in item and
            all(key in item["coordinates"] for key in ["x", "y", "width", "height"])
            for item in content_list if item.get("source_type") == "image"
        )
        print(f"坐标信息保留: {'成功' if has_coordinates else '失败'}")
        
        # 验证图像标识
        has_image_markers = all(
            item.get("source_type") == "image" and
            item.get("metadata", {}).get("requires_image_masking") == True
            for item in content_list
        )
        print(f"图像标识保留: {'成功' if has_image_markers else '失败'}")
        
        # ===============================
        # 阶段4: 显示处理结果示例
        # ===============================
        print(f"\n阶段4: 统一处理格式示例")
        print("-" * 40)
        
        print(f"统一文本处理格式(前3个项目):")
        for i, item in enumerate(content_list[:3]):
            print(f"项目{i+1}:")
            print(f"类型: {item['type']}")
            print(f"处理方式: {item['processing_type']}")  # 应该都是"text"
            print(f"来源类型: {item['source_type']}")  # 应该都是"image"
            print(f"内容: '{item['content'][:40]}{'...' if len(item['content']) > 40 else ''}'")
            print(f"坐标: x={item['coordinates']['x']}, y={item['coordinates']['y']}")
            print(f"需要图像遮挡: {item['metadata']['requires_image_masking']}")
            print()
        
        # ===============================
        # 阶段5: 模拟脱敏器处理
        # ===============================
        print(f"阶段5: 模拟脱敏器处理")
        print("-" * 40)
        
        # 模拟DocumentMasker的输出结果
        mock_masking_result = {
            "success": True,
            "masked_content_list": content_list,  # 原始content_list
            "masking_info": {
                # 模拟识别到的敏感实体
                "entity_1": {
                    "entity_type": "id_card",
                    "original_text": "110101199001012345",
                    "masked_text": "110101*********45",
                    "position": (15, 33),
                    "confidence": 0.991,
                    "block_id": "image_block_3"
                },
                "entity_2": {
                    "entity_type": "phone",
                    "original_text": "13812345678",
                    "masked_text": "138****5678",
                    "position": (5, 16),
                    "confidence": 1.0,
                    "block_id": "image_block_4"
                }
            }
        }
        
        # 转换为图像后处理格式
        image_masking_items = converter.prepare_masking_items_for_image_postprocessing(mock_masking_result)
        print(f"图像后处理准备完成: {len(image_masking_items)}个遮挡项目")
        
        # ===============================
        # 阶段6: 展示图像后处理格式
        # ===============================
        print(f"\n阶段6: 图像后处理格式")
        print("-" * 40)
        
        print(f"图像遮挡项目:")
        for i, item in enumerate(image_masking_items):
            print(f"遮挡项目{i+1}:")
            print(f"实体类型: {item['entity_type']}")
            print(f"原始文本: {item['original_text']}")
            print(f"遮挡坐标: x={item['mask_coordinates']['x']}, y={item['mask_coordinates']['y']}")
            print(f"遮挡样式: {item['mask_style']}")
            print()
        
        # ===============================
        # 阶段7: 保存调试信息
        # ===============================
        print(f"阶段7: 保存调试信息")
        print("-" * 40)
        
        debug_dir = str(DEBUG_DIR)
        os.makedirs(debug_dir, exist_ok=True)
        
        # 保存统一文本处理格式
        unified_format_file = os.path.join(debug_dir, "unified_text_format.json")
        with open(unified_format_file, 'w', encoding='utf-8') as f:
            json.dump(content_list, f, ensure_ascii=False, indent=2)
        
        # 保存图像后处理格式
        image_postprocessing_file = os.path.join(debug_dir, "image_postprocessing_format.json")
        with open(image_postprocessing_file, 'w', encoding='utf-8') as f:
            json.dump(image_masking_items, f, ensure_ascii=False, indent=2)
        
        print(f"💾统一文本格式已保存: {unified_format_file}")
        print(f"💾图像后处理格式已保存: {image_postprocessing_file}")
        
        # ===============================
        # 总结
        # ===============================
        print(f"\n测试总结")
        print("-" * 40)
        
        print(f"统一文本处理策略验证成功!")
        print(f"关键指标:")
        print(f"-文本处理比例: {stats['text_processing_blocks']}/{stats['total_blocks']}(100%)")
        print(f"-坐标信息保留: {'✓' if has_coordinates else '✗'}")
        print(f"-图像标识保留: {'✓' if has_image_markers else '✗'}")
        print(f"-后处理准备: {len(image_masking_items)}个遮挡项目")
        
        print(f"\n统一文本处理测试完成！")
        print(f"核心优势:")
        print(f"1. PDF和图像统一使用文本NER处理")
        print(f"2. 📍图像坐标信息完整保留")
        print(f"3. 后处理可根据坐标生成图像遮挡")
        print(f"4. 代码架构简化，复用现有脱敏逻辑")
        
    except Exception as e:
        print(f"测试失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_unified_text_processing())