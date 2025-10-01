"""
PDF到Markdown转换模块
使用magic_pdf库处理PDF文件，支持文本型和扫描版PDF
"""

import os
import io
import logging
from typing import Dict, List, Tuple, Any
import fitz  # PyMuPDF
try:
    import pytesseract
    from PIL import Image
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False

logger = logging.getLogger(__name__)


def pdf_to_markdown_converter(pdf_path: str, output_dir: str = None) -> Dict[str, Any]:
    """
    将PDF文件转换为Markdown格式

    Args:
        pdf_path: PDF文件路径
        output_dir: 输出目录，如果为None则使用PDF文件所在目录

    Returns:
        包含md_content和content_list_content的字典
    """
    try:
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")

        # 设置输出目录
        if output_dir is None:
            output_dir = os.path.dirname(pdf_path)

        os.makedirs(output_dir, exist_ok=True)

        # 使用PyMuPDF进行转换
        doc = fitz.open(pdf_path)
        md_content = ""
        content_list_content = []

        for page_num in range(len(doc)):
            page = doc[page_num]

            # 首先尝试直接提取文本
            text = page.get_text()

            # 如果没有文本内容，尝试OCR
            if not text.strip() and OCR_AVAILABLE:
                try:
                    # 将页面转换为图像，使用更高的分辨率
                    mat = fitz.Matrix(3.0, 3.0)  # 放大3倍提高OCR精度
                    pix = page.get_pixmap(matrix=mat, alpha=False)
                    img_data = pix.tobytes("png")

                    # 使用PIL打开图像
                    image = Image.open(io.BytesIO(img_data))

                    # 图像预处理
                    # 转换为灰度图
                    if image.mode != 'L':
                        image = image.convert('L')

                    # 调整对比度
                    from PIL import ImageEnhance
                    enhancer = ImageEnhance.Contrast(image)
                    image = enhancer.enhance(2.0)

                    # 使用OCR提取文本，尝试多种语言配置
                    try:
                        # 首先尝试中英文混合识别
                        text = pytesseract.image_to_string(image, lang='chi_sim+eng', config='--psm 6')
                    except:
                        try:
                            # 如果失败，尝试纯中文识别
                            text = pytesseract.image_to_string(image, lang='chi_sim', config='--psm 6')
                        except:
                            # 最后尝试英文识别
                            text = pytesseract.image_to_string(image, lang='eng', config='--psm 6')

                    logger.info(f"第{page_num+1}页使用OCR提取文本，长度: {len(text)}")

                    # 输出OCR原始结果供调试
                    logger.info(f"第{page_num+1}页OCR原始结果:")
                    logger.info("=" * 50)
                    logger.info(text[:500] + "..." if len(text) > 500 else text)
                    logger.info("=" * 50)

                    # 保存OCR原始结果到项目目录
                    try:
                        # 如果没有指定output_dir，使用项目的data/ocr目录
                        if not output_dir:
                            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
                            ocr_output_dir = os.path.join(project_root, "data", "ocr")
                        else:
                            ocr_output_dir = output_dir

                        os.makedirs(ocr_output_dir, exist_ok=True)
                        ocr_debug_file = os.path.join(ocr_output_dir, f"ocr_raw_page_{page_num+1}.txt")
                        with open(ocr_debug_file, 'w', encoding='utf-8') as f:
                            f.write(f"PDF文件: {pdf_path}\n")
                            f.write(f"页码: {page_num+1}\n")
                            f.write(f"OCR时间: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                            f.write(f"文本长度: {len(text)}\n")
                            f.write("=" * 50 + "\n")
                            f.write(text)
                            f.write("\n" + "=" * 50 + "\n")
                        logger.info(f"OCR原始结果已保存: {ocr_debug_file}")
                    except Exception as e:
                        logger.warning(f"保存OCR调试文件失败: {str(e)}")

                except Exception as e:
                    logger.warning(f"第{page_num+1}页OCR失败: {str(e)}")
                    text = ""

            if text.strip():
                # 简单的文本块处理
                content_list_content.append({
                    'type': 'text',
                    'content': text.strip(),
                    'page': page_num + 1,
                    'level': 1
                })

                # 添加到Markdown内容
                md_content += f"\n\n{text.strip()}\n\n"

        doc.close()

        logger.info(f"PDF转换成功: {pdf_path}")
        logger.info(f"Markdown内容长度: {len(md_content)}")
        logger.info(f"内容块数量: {len(content_list_content)}")

        return {
            'md_content': md_content,
            'content_list_content': content_list_content,
            'success': True,
            'message': 'PDF转换成功'
        }

    except Exception as e:
        logger.error(f"PDF转换失败: {str(e)}")
        return {
            'md_content': '',
            'content_list_content': [],
            'success': False,
            'message': f'PDF转换失败: {str(e)}'
        }


def process_pdf_file(pdf_path: str, output_dir: str = None) -> Dict[str, Any]:
    """
    处理PDF文件的完整流程

    Args:
        pdf_path: PDF文件路径
        output_dir: 输出目录

    Returns:
        处理结果字典
    """
    # 验证文件类型
    if not pdf_path.lower().endswith('.pdf'):
        return {
            'success': False,
            'message': '文件必须是PDF格式'
        }

    # 转换PDF
    result = pdf_to_markdown_converter(pdf_path, output_dir)

    if result['success']:
        # 保存Markdown文件
        base_name = os.path.splitext(os.path.basename(pdf_path))[0]
        md_file_path = os.path.join(output_dir or os.path.dirname(pdf_path), f"{base_name}.md")

        try:
            with open(md_file_path, 'w', encoding='utf-8') as f:
                f.write(result['md_content'])

            result['md_file_path'] = md_file_path
            result['message'] = f'PDF转换成功，Markdown文件已保存到: {md_file_path}'

        except Exception as e:
            result['success'] = False
            result['message'] = f'保存Markdown文件失败: {str(e)}'

    return result


if __name__ == "__main__":
    # 测试代码
    import sys

    if len(sys.argv) != 2:
        print("用法: python pdf2md.py <pdf_file_path>")
        sys.exit(1)

    pdf_file = sys.argv[1]
    result = process_pdf_file(pdf_file)

    if result['success']:
        print("转换成功!")
        print(f"Markdown文件: {result.get('md_file_path', 'N/A')}")
        print(f"内容块数量: {len(result['content_list_content'])}")
    else:
        print(f"转换失败: {result['message']}")