"""
PDF文档生成器
"""

import logging
from pathlib import Path

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)


class PDFGenerator(BaseDocumentGenerator):
    """PDF文档生成器"""

    def get_file_extension(self) -> str:
        return '.pdf'

    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs
        ) -> Path:
        """
        生成PDF文档

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            original_filename: 原始文件名
            **kwargs: 其他参数

        Returns:
            生成的PDF文件路径
        """
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.units import inch
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.fonts import addMapping
        import os

        output_file = self.get_output_path(file_id)

        # 注册中文字体
        self._register_chinese_fonts()

        # 创建PDF文档
        doc = SimpleDocTemplate(str(output_file), pagesize = A4)
        story = []

        # 获取样式并修改为支持中文
        styles = getSampleStyleSheet()

        # 确定要使用的字体名称
        font_name = getattr(self, '_chinese_font_name', None)
        bold_font_name = getattr(self, '_chinese_bold_font_name', None)

        if font_name:
            normal_font = font_name
            bold_font = bold_font_name or font_name
        else:
            normal_font = 'Helvetica'
            bold_font = 'Helvetica-Bold'

        print(f"🔍 使用字体: normal={normal_font}, bold={bold_font}")
        logger.info(f"🔍 使用字体: normal={normal_font}, bold={bold_font}")

        # 创建支持中文的样式
        chinese_normal_style = ParagraphStyle(
            'ChineseNormal',
            parent = styles['Normal'],
            fontName = normal_font,
            fontSize=12,
            leading=14,
        )

        chinese_heading_style = ParagraphStyle(
            'ChineseHeading',
            parent = styles['Heading1'],
            fontName = bold_font,
            fontSize=16,
            leading=20,
        )

        # 处理文档块
        for block in masking_result.masked_blocks:
            if not block.masked_content or not block.masked_content.strip():
                continue

            content = self._clean_html_content(block.masked_content)

            if block.block_type == "heading":
                para = Paragraph(content, chinese_heading_style)
                story.append(para)
                story.append(Spacer(1, 12))

            elif block.block_type in ["paragraph", "text"]:
                para = Paragraph(content, chinese_normal_style)
                story.append(para)
                story.append(Spacer(1, 6))

            else:
                para = Paragraph(content, chinese_normal_style)
                story.append(para)
                story.append(Spacer(1, 6))

        # 如果没有内容，添加占位符
        if not story:
            para = Paragraph("文档已完成脱敏处理", chinese_normal_style)
            story.append(para)

        # 生成PDF
        doc.build(story)

        logger.info(f"PDF文档已生成: {output_file}")
        return output_file

    def _clean_html_content(self, content: str) -> str:
        """清理HTML内容，确保ReportLab兼容"""
        import re

        # 简单的HTML清理
        content = re.sub(r'<[^>]+>', '', content)  # 移除HTML标签
        content = content.replace('&amp;', '&')
        content = content.replace('&lt;', '<')
        content = content.replace('&gt;', '>')
        content = content.replace('&quot;', '"')

        return content.strip()

    def _register_chinese_fonts(self):
        """注册中文字体"""
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.fonts import addMapping
        import platform
        import os

        try:
            # 检查是否已经注册过
            if hasattr(self, '_fonts_registered') and self._fonts_registered:
                return

            self._chinese_font_name = None
            self._chinese_bold_font_name = None
            self._chinese_font_available = False

            # 根据操作系统选择字体路径
            system = platform.system()

            if system == "Darwin":  # macOS
                font_paths = [
                    "/System/Library/Fonts/STHeiti Medium.ttc",     # 华文黑体
                    "/System/Library/Fonts/STHeiti Light.ttc",
                    "/System/Library/Fonts/Supplemental/Songti.ttc",
                    "/Library/Fonts/Arial Unicode MS.ttf",
                ]
                # 尝试找到支持中文的字体
                chinese_font_path = None
                for font_path in font_paths:
                    if os.path.exists(font_path):
                        chinese_font_path = font_path
                        print(f"🔍 找到中文字体: {font_path}")
                        logger.info(f"🔍 找到中文字体: {font_path}")
                        break

            elif system == "Linux":
                font_paths = [
                    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
                    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
                    "/usr/share/fonts/truetype/arphic/uming.ttc",
                ]
                chinese_font_path = None
                for font_path in font_paths:
                    if os.path.exists(font_path):
                        chinese_font_path = font_path
                        break

            elif system == "Windows":
                font_paths = [
                    "C:/Windows/Fonts/simsun.ttc",
                    "C:/Windows/Fonts/msyh.ttc",  # 微软雅黑
                ]
                chinese_font_path = None
                for font_path in font_paths:
                    if os.path.exists(font_path):
                        chinese_font_path = font_path
                        break
            else:
                chinese_font_path = None

            if chinese_font_path and os.path.exists(chinese_font_path):
                # 注册中文字体
                try:
                    print(f"🔍 尝试注册中文字体: {chinese_font_path}")
                    logger.info(f"🔍 尝试注册中文字体: {chinese_font_path}")

                    pdfmetrics.registerFont(TTFont('ChineseFont', chinese_font_path))
                    pdfmetrics.registerFont(TTFont('ChineseFont-Bold', chinese_font_path))  # 使用同一字体作为粗体

                    # 添加字体映射
                    addMapping('ChineseFont', 0, 0, 'ChineseFont')  # normal
                    addMapping('ChineseFont', 1, 0, 'ChineseFont-Bold')  # bold

                    print(f"✅ 成功注册中文字体: {chinese_font_path}")
                    logger.info(f"✅ 成功注册中文字体: {chinese_font_path}")
                    self._fonts_registered = True
                    self._chinese_font_available = True
                    self._chinese_font_name = 'ChineseFont'
                    self._chinese_bold_font_name = 'ChineseFont-Bold'
                    return
                except Exception as e:
                    print(f"❌ 注册中文字体失败: {str(e)}")
                    logger.warning(f"注册中文字体失败: {str(e)}")

            from reportlab.pdfbase.cidfonts import UnicodeCIDFont

            pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
            addMapping('STSong-Light', 0, 0, 'STSong-Light')
            addMapping('STSong-Light', 1, 0, 'STSong-Light')

            logger.info("未找到系统中文字体，使用内置 STSong-Light 作为备用")
            self._fonts_registered = True
            self._chinese_font_available = True
            self._chinese_font_name = 'STSong-Light'
            self._chinese_bold_font_name = 'STSong-Light'
            return

        except Exception as e:
            print(f"❌ 字体注册过程出错: {str(e)}")
            logger.error(f"字体注册过程出错: {str(e)}")
            try:
                from reportlab.pdfbase import pdfmetrics
                from reportlab.pdfbase.cidfonts import UnicodeCIDFont
                from reportlab.lib.fonts import addMapping

                pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
                addMapping('STSong-Light', 0, 0, 'STSong-Light')
                addMapping('STSong-Light', 1, 0, 'STSong-Light')
                self._fonts_registered = True
                self._chinese_font_available = True
                self._chinese_font_name = 'STSong-Light'
                self._chinese_bold_font_name = 'STSong-Light'
                logger.info("已回退使用内置 STSong-Light 字体")
            except Exception as inner_exc:
                logger.error(f"备用字体注册失败: {inner_exc}")
                self._fonts_registered = True
                self._chinese_font_available = False
                self._chinese_font_name = None
                self._chinese_bold_font_name = None
