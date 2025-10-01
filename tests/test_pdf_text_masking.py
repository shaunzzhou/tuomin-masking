#!/usr/bin/env python3
"""
PDF文本脱敏测试脚本
测试PDF文本区域脱敏功能
"""

import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from Data_Masking.pdf_text_masker import PDFTextMasker


def test_pdf_text_masking():
    """测试PDF文本脱敏功能"""
    print("测试PDF文本脱敏功能...")
    
    # 创建PDF文本脱敏器
    masker = PDFTextMasker()
    
    # 测试PDF文件
    input_pdf = "tuomin_test.docx.pdf"
    output_pdf = "outputs/tuomin_test_text_masked.pdf"
    
    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False
    
    # 定义敏感文本列表
    sensitive_texts = [
        "张伟明", "13812345678", "zhangweiming@example.com",
        "110101199001012345", "6222123456781234",
        "北京市朝阳区光华路街道幸福小区",
        "王建国", "赵丽", "陈志强", "刘晓红",
        "¥50,000.00", "H202300123", "BL20230420001",
        "HT-2023-001", "EMP0012023", "市场部高级经理",
        "税前Y35,000", "紧急联系人", "主治医生"
    ]
    
    print(f"输入PDF: {input_pdf}")
    print(f"输出PDF: {output_pdf}")
    print(f"敏感文本数量: {len(sensitive_texts)}")
    
    # 执行文本脱敏
    success = masker.mask_pdf_text_regions(input_pdf, output_pdf, sensitive_texts)
    
    if success:
        print("PDF文本脱敏成功!")
        print(f"脱敏后的PDF已保存到: {output_pdf}")
        
        # 检查输出文件
        if os.path.exists(output_pdf):
            file_size = os.path.getsize(output_pdf)
            print(f"输出文件大小: {file_size}字节")
        else:
            print("输出文件未找到")
    else:
        print("PDF文本脱敏失败")
    
    return success


def test_pattern_masking():
    """测试模式脱敏功能"""
    print("\n测试模式脱敏功能...")
    
    masker = PDFTextMasker()
    input_pdf = "tuomin_test.docx.pdf"
    output_pdf = "outputs/tuomin_test_pattern_masked.pdf"
    
    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False
    
    # 执行模式脱敏
    success = masker.mask_pdf_by_patterns(input_pdf, output_pdf)
    
    if success:
        print("PDF模式脱敏成功!")
        print(f"脱敏后的PDF已保存到: {output_pdf}")
        
        if os.path.exists(output_pdf):
            file_size = os.path.getsize(output_pdf)
            print(f"输出文件大小: {file_size}字节")
    else:
        print("PDF模式脱敏失败")
    
    return success


def test_specific_text_masking():
    """测试特定文本脱敏功能"""
    print("\n测试特定文本脱敏功能...")
    
    masker = PDFTextMasker()
    input_pdf = "tuomin_test.docx.pdf"
    output_pdf = "outputs/tuomin_test_specific_masked.pdf"
    
    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False
    
    # 定义文本替换字典
    text_replacements = {
        "张伟明": "***姓名***",
        "13812345678": "***手机号***",
        "zhangweiming@example.com": "***邮箱***",
        "110101199001012345": "***身份证***",
        "¥50,000.00": "***金额***",
        "王建国": "***医生***",
        "赵丽": "***联系人***"
    }
    
    print(f"文本替换字典: {text_replacements}")
    
    # 执行特定文本脱敏
    success = masker.mask_specific_texts(input_pdf, output_pdf, text_replacements)
    
    if success:
        print("PDF特定文本脱敏成功!")
        print(f"脱敏后的PDF已保存到: {output_pdf}")
        
        if os.path.exists(output_pdf):
            file_size = os.path.getsize(output_pdf)
            print(f"输出文件大小: {file_size}字节")
    else:
        print("PDF特定文本脱敏失败")
    
    return success


def main():
    """主函数"""
    print("PDF文本脱敏功能测试")
    print("=" * 50)
    
    # 确保输出目录存在
    os.makedirs("outputs", exist_ok=True)
    
    # 测试文本脱敏
    test_pdf_text_masking()
    
    # 测试模式脱敏
    test_pattern_masking()
    
    # 测试特定文本脱敏
    test_specific_text_masking()
    
    print("\n所有测试完成!")
    print("\n生成的文件:")
    print("- outputs/tuomin_test_text_masked.pdf (文本脱敏)")
    print("- outputs/tuomin_test_pattern_masked.pdf (模式脱敏)")
    print("- outputs/tuomin_test_specific_masked.pdf (特定文本脱敏)")


if __name__ == "__main__":
    main()
