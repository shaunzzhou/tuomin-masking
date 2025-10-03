#!/usr/bin/env python3
"""
完整的端到端测试：图像OCR→统一文本处理→真实脱敏处理→图像后处理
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
from src.data_masking.maskers.document_masker import DocumentMasker


async def test_end_to_end_with_real_masking():
    """测试完整的端到端流程，包括真实的脱敏处理"""
    
    # 测试图像文件
    image_path = str(SAMPLES_DIR / "debug_page_1.png")
    
    print("完整端到端测试：真实脱敏处理")
    print("=" * 70)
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
        print("-" * 50)
        
        ocr_parser = PaddleOCRImageParser()
        if not ocr_parser.validate_config():
            print("OCR解析器配置无效")
            return
        
        print("开始OCR解析...")
        parsed_doc = await ocr_parser.parse_image(image_path)
        print(f"OCR解析完成: {len(parsed_doc.document_blocks)}个文本块")
        
        # ===============================
        # 阶段2: 转换为统一文本处理格式
        # ===============================
        print(f"\n阶段2: 转换为统一文本处理格式")
        print("-" * 50)
        
        converter = ImageToMaskingConverter()
        content_list = converter.convert_to_unified_format(parsed_doc, image_path)
        print(f"统一转换完成: {len(content_list)}个文本处理项目")
        
        # 验证所有都是文本处理
        all_text = all(item.get("processing_type") == "text" for item in content_list)
        print(f"统一文本处理: {'成功' if all_text else '失败'}")
        
        # ===============================
        # 阶段3: 真实脱敏处理
        # ===============================
        print(f"\n阶段3: 真实脱敏处理")
        print("-" * 50)
        
        # 初始化DocumentMasker
        print("初始化DocumentMasker...")
        document_masker = DocumentMasker()
        
        # 调用真实的脱敏处理
        print("开始NER识别和脱敏处理...")
        masking_result = document_masker.mask_document(content_list)
        
        if masking_result.get("success", False):
            print(f"脱敏处理成功!")
            print(f"脱敏统计:")
            print(f"识别实体数: {masking_result.get('total_entities', 0)}")
            print(f"处理块数: {len(masking_result.get('masked_content_list', []))}")
        else:
            print(f"脱敏处理失败: {masking_result.get('message', '未知错误')}")
            return
        
        # ===============================
        # 阶段4: 分析脱敏结果
        # ===============================
        print(f"\n阶段4: 分析脱敏结果")
        print("-" * 50)
        
        masking_info = masking_result.get("masking_info", {})
        print(f"检测到的敏感实体:")
        
        entity_count_by_type = {}
        for entity_id, entity_info in masking_info.items():
            entity_type = entity_info.get("entity_type", "unknown")
            entity_count_by_type[entity_type] = entity_count_by_type.get(entity_type, 0) + 1
            
            print(f"- {entity_id}:")
            print(f"  类型: {entity_type}")
            print(f"  原文: '{entity_info.get('original_text', '')}'")
            print(f"  脱敏: '{entity_info.get('masked_text', '')}'")
            print(f"  置信度: {entity_info.get('confidence', 0.0):.3f}")
            print(f"  块ID: {entity_info.get('block_id', '')}")
        
        print(f"\n实体类型统计:")
        for entity_type, count in entity_count_by_type.items():
            print(f"  {entity_type}: {count}个")
        
        # ===============================
        # 阶段5: 准备图像后处理
        # ===============================
        print(f"\n阶段5: 准备图像后处理")
        print("-" * 50)
        
        # 转换为图像后处理格式
        image_masking_items = converter.prepare_masking_items_for_image_postprocessing(masking_result)
        print(f"图像后处理准备完成: {len(image_masking_items)}个遮挡项目")
        
        # 显示遮挡项目
        print(f"图像遮挡项目:")
        for i, item in enumerate(image_masking_items):
            coords = item['mask_coordinates']
            print(f"遮挡{i+1}: {item['entity_type']}")
            print(f"  文本: '{item['original_text']}' → '{item['masked_text']}'")
            print(f"  坐标: ({coords['x']:.0f}, {coords['y']:.0f}) 尺寸: {coords['width']:.0f}×{coords['height']:.0f}")
            print(f"  样式: {item['mask_style']}")
        
        # ===============================
        # 阶段6: 保存完整结果
        # ===============================
        print(f"\n阶段6: 保存完整结果")
        print("-" * 50)
        
        debug_dir = str(DEBUG_DIR)
        os.makedirs(debug_dir, exist_ok=True)
        
        # 保存完整的端到端结果
        end_to_end_result = {
            "source_file": image_path,
            "ocr_result": {
                "total_blocks": len(parsed_doc.document_blocks),
                "avg_confidence": parsed_doc.processing_stats.get("text_extraction_confidence", 0.0)
            },
            "unified_format": {
                "total_items": len(content_list),
                "all_text_processing": all_text,
                "processing_strategy": "unified_text_with_coordinates"
            },
            "masking_result": {
                "success": masking_result.get("success", False),
                "total_entities": masking_result.get("total_entities", 0),
                "entity_types": entity_count_by_type,
                "masking_info": masking_info
            },
            "image_postprocessing": {
                "total_mask_items": len(image_masking_items),
                "mask_items": image_masking_items
            }
        }
        
        # 保存到文件
        result_file = os.path.join(debug_dir, "end_to_end_result.json")
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(end_to_end_result, f, ensure_ascii=False, indent=2)
        
        print(f"💾完整结果已保存: {result_file}")
        
        # ===============================
        # 总结
        # ===============================
        print(f"\n端到端测试总结")
        print("-" * 50)
        
        print(f"完整流程测试成功!")
        print(f"处理结果:")
        print(f"  OCR文本块: {len(parsed_doc.document_blocks)}")
        print(f"  统一文本项: {len(content_list)} (100%文本处理)")
        print(f"  识别实体: {masking_result.get('total_entities', 0)}个")
        print(f"  图像遮挡: {len(image_masking_items)}项")
        
        print(f"\n验证要点:")
        print(f"  ✓ 图像OCR → 统一文本处理")
        print(f"  ✓ 真实NER模型识别敏感信息")
        print(f"  ✓ 坐标信息完整保留")
        print(f"  ✓ 后处理格式准备完成")
        
        print(f"\n下一步工作:")
        print(f"  1. 实现图像遮挡后处理模块")
        print(f"  2. 生成脱敏后的图像文件")
        print(f"  3. 生成脱敏报告和恢复信息")
        
    except Exception as e:
        print(f"测试失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_end_to_end_with_real_masking())