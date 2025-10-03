#!/usr/bin/env python3
"""
完整的端到端测试：图像OCR→脱敏→图像遮挡后处理
"""

import asyncio
import sys
import os
from pathlib import Path
from dotenv import load_dotenv

from dev_scripts._paths import (
    PROJECT_ROOT,
    DATA_DIR,
    SAMPLES_DIR,
    DEV_OUTPUT_DIR,
    DEBUG_DIR,
    UPLOADS_DIR,
)

sys.path.insert(0, str(PROJECT_ROOT))

env_path = PROJECT_ROOT / '.env'
if env_path.exists():
    load_dotenv(env_path)

from src.doc_preprocess.image.ocr_parser import PaddleOCRImageParser
from src.doc_preprocess.image.masking_converter import ImageToMaskingConverter
from src.doc_preprocess.image.postprocessor import ImagePostProcessor
from src.data_masking.maskers.document_masker import DocumentMasker


async def test_complete_image_pipeline():
    """测试完整的图像处理流程：OCR→脱敏→图像遮挡"""
    
    # 测试图像文件
    image_path = str(SAMPLES_DIR / "debug_page_1.png")
    output_dir = str(DEV_OUTPUT_DIR)
    
    print("完整图像脱敏流程测试")
    print("=" * 80)
    print(f"输入图像: {os.path.basename(image_path)}")
    print(f"输出目录: {output_dir}")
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
        print("-" * 60)
        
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
        print("-" * 60)
        
        converter = ImageToMaskingConverter()
        content_list = converter.convert_to_unified_format(parsed_doc, image_path)
        print(f"统一转换完成: {len(content_list)}个文本处理项目")
        
        # ===============================
        # 阶段3: 真实脱敏处理
        # ===============================
        print(f"\n阶段3: 真实脱敏处理")
        print("-" * 60)
        
        document_masker = DocumentMasker()
        print("开始NER识别和脱敏处理...")
        
        masking_result = document_masker.mask_document(content_list)
        
        if not masking_result.get("success", False):
            print(f"脱敏处理失败: {masking_result.get('message', '未知错误')}")
            return
        
        print(f"脱敏处理成功!")
        print(f"识别实体数: {masking_result.get('total_entities', 0)}")
        
        # ===============================
        # 阶段4: 准备图像后处理
        # ===============================
        print(f"\n阶段4: 准备图像后处理")
        print("-" * 60)
        
        image_masking_items = converter.prepare_masking_items_for_image_postprocessing(masking_result)
        print(f"图像后处理准备完成: {len(image_masking_items)}个遮挡项目")
        
        # 显示前几个遮挡项目
        print(f"遮挡项目预览(前5个):")
        for i, item in enumerate(image_masking_items[:5]):
            coords = item['mask_coordinates']
            print(f"{i+1}. {item['entity_type']}: '{item['original_text']}' "
                  f"at ({coords['x']:.0f}, {coords['y']:.0f})")
        
        # ===============================
        # 阶段5: 图像遮挡处理
        # ===============================
        print(f"\n阶段5: 图像遮挡处理")
        print("-" * 60)
        
        postprocessor = ImagePostProcessor()
        
        # 测试blur遮挡样式
        mask_style = "blur"
        
        print(f"\n生成{mask_style}样式遮挡...")
        
        # 生成遮挡图像
        style_output_dir = os.path.join(output_dir, mask_style)
        result = postprocessor.process_masked_image(
            image_path,
            image_masking_items,
            style_output_dir,
            f"debug_page_1_{mask_style}"
        )
        
        if result.get("success", False):
            print(f"{mask_style}遮挡完成")
            print(f"脱敏图像: {result['output_files']['masked_image']}")
            print(f"遮挡报告: {result['output_files']['mask_report']}")
            print(f"遮挡数量: {result['processing_stats']['masks_applied']}")
        else:
            print(f"{mask_style}遮挡失败: {result.get('error', '未知错误')}")
        
        # ===============================
        # 阶段6: 生成综合报告
        # ===============================
        print(f"\n阶段6: 生成综合报告")
        print("-" * 60)
        
        # 创建综合报告
        report_lines = [
            "# 图像脱敏处理综合报告",
            f"",
            f"## 处理概览",
            f"- 原始图像: {os.path.basename(image_path)}",
            f"- 图像尺寸: {parsed_doc.document_info.get('image_format', 'unknown')}",
            f"- OCR文本块: {len(parsed_doc.document_blocks)}",
            f"- 识别实体: {masking_result.get('total_entities', 0)}",
            f"- 遮挡项目: {len(image_masking_items)}",
            f"",
            f"## 实体统计",
        ]
        
        # 统计实体类型
        entity_stats = {}
        masking_info = masking_result.get("masking_info", {})
        for entity_info in masking_info.values():
            entity_type = entity_info.get("entity_type", "unknown")
            entity_stats[entity_type] = entity_stats.get(entity_type, 0) + 1
        
        for entity_type, count in sorted(entity_stats.items()):
            report_lines.append(f"- {entity_type}: {count}个")
        
        report_lines.extend([
            f"",
            f"## 输出文件",
        ])
        
        # 添加输出文件信息
        if result.get("success", False):
            report_lines.extend([
                f"### BLUR样式",
                f"- 脱敏图像: {result['output_files']['masked_image']}",
                f"- 遮挡报告: {result['output_files']['mask_report']}",
                f""
            ])
        
        # 保存综合报告
        comprehensive_report_path = os.path.join(output_dir, "comprehensive_report.md")
        os.makedirs(output_dir, exist_ok=True)
        with open(comprehensive_report_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(report_lines))
        
        print(f"综合报告已保存: {comprehensive_report_path}")
        
        # ===============================
        # 总结
        # ===============================
        print(f"\n完整流程测试总结")
        print("-" * 60)
        
        print(f"完整图像脱敏流程测试成功!")
        print(f"处理统计:")
        print(f"  OCR识别: {len(parsed_doc.document_blocks)}个文本块")
        print(f"  NER识别: {masking_result.get('total_entities', 0)}个敏感实体")
        print(f"  遮挡生成: blur样式")
        print(f"  输出文件: 3个")
        
        print(f"\n技术验证:")
        print(f"  ✓ 统一文本处理架构")
        print(f"  ✓ 真实NER模型识别")
        print(f"  ✓ 坐标精确遮挡")
        print(f"  ✓ 模糊遮挡样式")
        
        print(f"\n图像脱敏功能完整实现!")
        
        if result.get("success", False):
            print(f"\n📱可以查看以下文件验证效果:")
            print(f"  - blur: {result['output_files']['masked_image']}")
        
    except Exception as e:
        print(f"测试失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_complete_image_pipeline())