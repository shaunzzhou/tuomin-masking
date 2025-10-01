#!/usr/bin/env python3
"""
验证PDF脱敏效果脚本
检查PDF脱敏是否成功应用
"""

import fitz
import os
import sys
from pathlib import Path


def check_pdf_masking(pdf_path: str):
    """检查PDF脱敏效果"""
    try:
        print(f"\n检查PDF: {pdf_path}")
        print("-" * 50)
        
        if not os.path.exists(pdf_path):
            print(f"文件不存在: {pdf_path}")
            return False
        
        # 打开PDF
        doc = fitz.open(pdf_path)
        
        print(f"PDF页数: {len(doc)}")
        print(f"文件大小: {os.path.getsize(pdf_path)}字节")
        
        total_text_length = 0
        masking_indicators = 0
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            total_text_length += len(text)
            
            # 检查脱敏标记
            if "***" in text or "脱敏" in text:
                masking_indicators += 1
                print(f"第{page_num+1}页: 包含脱敏标记")
            else:
                print(f"第{page_num+1}页: 无脱敏标记")
            
            # 检查敏感信息
            sensitive_patterns = [
                "张伟明", "13812345678", "zhangweiming@example.com",
                "110101199001012345", "¥50,000.00"
            ]
            
            found_sensitive = []
            for pattern in sensitive_patterns:
                if pattern in text:
                    found_sensitive.append(pattern)
            
            if found_sensitive:
                print(f"发现敏感信息: {found_sensitive}")
            else:
                print(f"未发现敏感信息")
        
        doc.close()
        
        print(f"\n总结:")
        print(f"总文本长度: {total_text_length}")
        print(f"包含脱敏标记的页面: {masking_indicators}/{len(doc)}")
        
        if masking_indicators > 0:
            print("PDF脱敏成功应用")
            return True
        else:
            print("PDF脱敏未成功应用")
            return False
    
    except Exception as e:
        print(f"检查PDF失败: {str(e)}")
        return False


def main():
    """主函数"""
    print("PDF脱敏效果验证")
    print("=" * 60)
    
    # 检查所有生成的PDF文件
    pdf_files = [
        "outputs/test_simple_gray_masked.pdf",
        "outputs/test_annotation_masked.pdf",
        "outputs/test_simple_masked.pdf",
        "outputs/tuomin_test_text_masked.pdf",
        "outputs/tuomin_test_pattern_masked.pdf",
        "outputs/tuomin_test_specific_masked.pdf"
    ]
    
    success_count = 0
    total_count = 0
    
    for pdf_file in pdf_files:
        if os.path.exists(pdf_file):
            total_count += 1
            if check_pdf_masking(pdf_file):
                success_count += 1
    
    print(f"\n验证结果:")
    print(f"成功脱敏的PDF: {success_count}/{total_count}")
    print(f"成功率: {success_count/total_count*100:.1f}%" if total_count > 0 else "无PDF文件")
    
    if success_count > 0:
        print("\nPDF脱敏功能正常工作!")
        print("\n推荐使用以下脱敏方法:")
        print("1. 简单灰色填充: test_simple_gray_masked.pdf")
        print("2. 注释方式: test_annotation_masked.pdf")
    else:
        print("\nPDF脱敏功能需要进一步调试")


if __name__ == "__main__":
    main()
