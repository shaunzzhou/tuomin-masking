#!/usr/bin/env python3
"""
OCR测试脚本
测试PDF的OCR识别效果
"""

import fitz
import pytesseract
from PIL import Image, ImageEnhance
import io


def test_ocr(pdf_path):
    """测试OCR识别"""
    print(f"测试PDF文件: {pdf_path}")
    
    doc = fitz.open(pdf_path)
    print(f"PDF页数: {len(doc)}")
    
    for page_num in range(len(doc)):
        page = doc[page_num]
        print(f"\n===第{page_num+1}页===")
        
        # 首先尝试直接提取文本
        text = page.get_text()
        print(f"直接提取文本长度: {len(text)}")
        if text.strip():
            print(f"直接提取文本: {text[:200]}...")
            continue
        
        # 尝试OCR
        try:
            # 将页面转换为图像
            mat = fitz.Matrix(3.0, 3.0)  # 放大3倍
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img_data = pix.tobytes("png")
            
            # 使用PIL打开图像
            image = Image.open(io.BytesIO(img_data))
            print(f"图像尺寸: {image.size}")
            
            # 图像预处理
            if image.mode != 'L':
                image = image.convert('L')
            
            # 调整对比度
            enhancer = ImageEnhance.Contrast(image)
            image = enhancer.enhance(2.0)
            
            # 保存预处理后的图像用于调试
            image.save(f"debug_page_{page_num+1}.png")
            print(f"已保存调试图像: debug_page_{page_num+1}.png")
            
            # 尝试不同的OCR配置
            configs = [
                ('chi_sim+eng', '--psm6'),
                ('chi_sim', '--psm6'),
                ('eng', '--psm6'),
                ('chi_sim+eng', '--psm3'),
                ('chi_sim', '--psm3'),
            ]
            
            for lang, psm in configs:
                try:
                    text = pytesseract.image_to_string(image, lang=lang, config=psm)
                    print(f"OCR结果({lang}, {psm}): {len(text)}字符")
                    if text.strip():
                        print(f"OCR文本: {text[:200]}...")
                        break
                except Exception as e:
                    print(f"OCR失败({lang}, {psm}): {e}")
                    continue
        
        except Exception as e:
            print(f"OCR处理失败: {e}")
    
    doc.close()


if __name__ == "__main__":
    test_ocr("tuomin_test.docx.pdf")
