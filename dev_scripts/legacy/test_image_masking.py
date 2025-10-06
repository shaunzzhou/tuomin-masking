#!/usr/bin/env python3
"""
图像脱敏测试脚本
测试PDF图像脱敏功能
"""

import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from Data_Masking.image_masker import ImageMasker


def test_image_masking():
    """测试图像脱敏功能"""
    print("测试图像脱敏功能...")
    
    # 创建图像脱敏器
    masker = ImageMasker()
    
    # 测试PDF文件
    input_pdf = "tuomin_test.docx.pdf"
    output_pdf = "outputs/tuomin_test_masked_images.pdf"
    
    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False
    
    # 定义敏感文本列表
    sensitive_texts = [
        "张伟明", "13812345678", "zhangweiming@example.com",
        "110101199001012345", "6222123456781234",
        "北京市朝阳区光华路街道幸福小区",
        "王建国", "赵丽", "陈志强", "刘晓红"
    ]
    
    print(f"输入PDF: {input_pdf}")
    print(f"输出PDF: {output_pdf}")
    print(f"敏感文本: {sensitive_texts}")
    
    # 执行图像脱敏
    success = masker.create_masked_pdf_with_regions(input_pdf, output_pdf, sensitive_texts)
    
    if success:
        print("图像脱敏成功!")
        print(f"脱敏后的PDF已保存到: {output_pdf}")
        
        # 检查输出文件
        if os.path.exists(output_pdf):
            file_size = os.path.getsize(output_pdf)
            print(f"输出文件大小: {file_size}字节")
        else:
            print("输出文件未找到")
    else:
        print("图像脱敏失败")
    
    return success


def test_text_region_extraction():
    """测试文本区域提取功能"""
    print("\n测试文本区域提取功能...")
    
    masker = ImageMasker()
    input_pdf = "tuomin_test.docx.pdf"
    
    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False
    
    # 提取文本区域
    text_regions = masker.extract_text_regions_from_pdf(input_pdf)
    
    print(f"提取到{len(text_regions)}个文本区域")
    
    # 显示前5个文本区域
    for i, region in enumerate(text_regions[:5]):
        print(f"区域{i+1}:")
        print(f"文本: {region['text'][:50]}...")
        print(f"页面: {region['page']}")
        print(f"位置: {region['bbox']}")
        print(f"字体: {region['font_name']}({region['font_size']})")
        print()
    
    return True


if __name__ == "__main__":
    print("图像脱敏功能测试")
    print("=" * 50)
    
    # 测试文本区域提取
    test_text_region_extraction()
    
    # 测试图像脱敏
    test_image_masking()
    
    print("\n测试完成!")
