#!/usr/bin/env python3
"""
综合PDF脱敏测试脚本
测试所有PDF脱敏功能
"""

import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from Data_Masking.pdf_text_masker import PDFTextMasker
from Data_Masking.advanced_pdf_masker import AdvancedPDFMasker

def test_all_masking_methods():
    """测试所有脱敏方法"""
    print("综合PDF脱敏功能测试")
    print("=" * 60)

    # 确保输出目录存在
    os.makedirs("outputs", exist_ok=True)

    input_pdf = "tuomin_test.docx.pdf"

    if not os.path.exists(input_pdf):
        print(f"错误: 输入PDF文件不存在: {input_pdf}")
        return False

    # 定义敏感文本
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
    print(f"敏感文本数量: {len(sensitive_texts)}")
    print()

    # 1. 基础文本脱敏
    print("1. 测试基础文本脱敏...")
    basic_masker = PDFTextMasker()
    success1 = basic_masker.mask_pdf_text_regions(
        input_pdf,
        "outputs/tuomin_basic_masked.pdf",
        sensitive_texts
    )
    print(f"结果: {'成功' if success1 else '失败'}")
    print()

    # 2. 模式脱敏
    print("2. 测试模式脱敏...")
    success2 = basic_masker.mask_pdf_by_patterns(
        input_pdf,
        "outputs/tuomin_pattern_masked.pdf"
    )
    print(f"结果: {'成功' if success2 else '失败'}")
    print()

    # 3. 特定文本脱敏
    print("3. 测试特定文本脱敏...")
    text_replacements = {
        "张伟明": "***姓名***",
        "13812345678": "***手机号***",
        "zhangweiming@example.com": "***邮箱***",
        "110101199001012345": "***身份证***",
        "¥50,000.00": "***金额***",
        "王建国": "***医生***",
        "赵丽": "***联系人***"
    }
    success3 = basic_masker.mask_specific_texts(
        input_pdf,
        "outputs/tuomin_specific_masked.pdf",
        text_replacements
    )
    print(f"结果: {'成功' if success3 else '失败'}")
    print()

    # 4. 高级脱敏（高亮方式）
    print("4. 测试高级脱敏（高亮方式）...")
    advanced_masker = AdvancedPDFMasker()
    success4 = advanced_masker.mask_pdf_with_highlight(
        input_pdf,
        "outputs/tuomin_highlight_masked.pdf",
        sensitive_texts
    )
    print(f"结果: {'成功' if success4 else '失败'}")
    print()

    # 5. 从脱敏信息文件创建脱敏PDF
    print("5. 测试从脱敏信息文件创建脱敏PDF...")
    masking_info_file = "outputs/tuomin_test.docx_masking_info.json"
    if os.path.exists(masking_info_file):
        success5 = advanced_masker.create_masked_pdf_from_masking_info(
            input_pdf,
            "outputs/tuomin_entity_masked.pdf",
            masking_info_file
        )
        print(f"结果: {'成功' if success5 else '失败'}")
    else:
        print("跳过: 脱敏信息文件不存在")
        success5 = False
    print()

    # 总结
    print("测试总结")
    print("-" * 30)
    print(f"基础文本脱敏: {'✓' if success1 else '✗'}")
    print(f"模式脱敏: {'✓' if success2 else '✗'}")
    print(f"特定文本脱敏: {'✓' if success3 else '✗'}")
    print(f"高级脱敏（高亮）: {'✓' if success4 else '✗'}")
    print(f"实体脱敏: {'✓' if success5 else '✗'}")

    success_count = sum([success1, success2, success3, success4, success5])
    print(f"\n总成功率: {success_count}/5 ({success_count/5*100:.1f}%)")

    # 列出生成的文件
    print("\n生成的文件:")
    output_files = [
        "outputs/tuomin_basic_masked.pdf",
        "outputs/tuomin_pattern_masked.pdf",
        "outputs/tuomin_specific_masked.pdf",
        "outputs/tuomin_highlight_masked.pdf",
        "outputs/tuomin_entity_masked.pdf"
    ]

    for file_path in output_files:
        if os.path.exists(file_path):
            file_size = os.path.getsize(file_path)
            print(f"{file_path} ({file_size}字节)")
        else:
            print(f"{file_path} (未生成)")

    return success_count > 0

def check_pdf_content(pdf_path: str):
    """检查PDF内容"""
    try:
        import fitz
        doc = fitz.open(pdf_path)

        print(f"\n检查PDF内容: {pdf_path}")
        print("-" * 40)

        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()

            print(f"第{page_num+1}页文本长度: {len(text)}")

            # 检查是否包含脱敏标记
            if "***" in text or "脱敏" in text:
                print(f"包含脱敏标记: 是")
            else:
                print(f"包含脱敏标记: 否")

            # 显示前100个字符
            print(f"内容预览: {text[:100]}...")
            print()

        doc.close()

    except Exception as e:
        print(f"检查PDF内容失败: {str(e)}")

def main():
    """主函数"""
    # 运行所有测试
    success = test_all_masking_methods()

    if success:
        print("\n所有测试完成!")

        # 检查生成的PDF文件
        print("\n检查生成的PDF文件:")
        check_pdf_content("outputs/tuomin_basic_masked.pdf")
        check_pdf_content("outputs/tuomin_highlight_masked.pdf")
    else:
        print("\n测试失败")


if __name__ == "__main__":
    main()
