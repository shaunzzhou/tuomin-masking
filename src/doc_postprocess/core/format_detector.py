"""
格式检测器 - 决定输出什么格式
"""

import logging
from pathlib import Path
from enum import Enum

logger = logging.getLogger(__name__)


class OutputFormat(Enum):
    """支持的输出格式"""
    PDF = "pdf"
    WORD = "docx"
    IMAGE = "image"
    MARKDOWN = "markdown"
    PPTX = "pptx"


class FormatDetector:
    """输出格式检测器"""

    def __init__(self):
        self.format_rules = {
            # 基于原始文件类型的规则
            'pdf': OutputFormat.PDF,
            'doc': OutputFormat.WORD,
            'docx': OutputFormat.WORD,
            'jpg': OutputFormat.IMAGE,
            'jpeg': OutputFormat.IMAGE,
            'png': OutputFormat.IMAGE,
            'tiff': OutputFormat.IMAGE,
            'pptx': OutputFormat.PPTX,
        }

    def detect_output_format(
        self,
        original_filename: str = None,
        user_preference: str = None,
        processing_method: str = None,
        has_image_content: bool = False
        ) -> OutputFormat:
        """
        检测应该输出什么格式

        Args:
            original_filename: 原始文件名
            user_preference: 用户指定的格式偏好
            processing_method: 处理方法(ocr, text_extraction等)
            has_image_content: 是否包含图像内容

        Returns:
            推荐的输出格式
        """

        # 1. 用户明确指定格式
        if user_preference:
            try:
                return OutputFormat(user_preference.lower())
            except ValueError:
                logger.warning(f"不支持的用户格式偏好:{user_preference}")

        # 2. 基于原始文件扩展名
        if original_filename:
            ext = Path(original_filename).suffix.lower().lstrip('.')
            if ext in self.format_rules:
                # logger.info(f"基于原始文件扩展名{ext}选择格式:{self.format_rules[ext].value}")
                return self.format_rules[ext]

        # 3. 基于处理方法
        if processing_method == 'ocr' or has_image_content:
            # logger.info("检测到图像处理, 选择PDF格式以保持布局")
            return OutputFormat.PDF

        # 4. 默认选择PDF（最通用）
        # logger.info("使用默认格式: PDF")
        return OutputFormat.PDF

    def get_output_extension(self, format_type: OutputFormat) -> str:
        """获取输出文件扩展名"""
        extensions = {
            OutputFormat.PDF: '.pdf',
            OutputFormat.WORD: '.docx',
            OutputFormat.IMAGE: '.png',
            OutputFormat.MARKDOWN: '.md',
            OutputFormat.PPTX: '.pptx'
        }
        return extensions.get(format_type, '.pdf')

    def get_generator_class_name(self, format_type: OutputFormat) -> str:
        """获取对应的生成器类名"""
        generators = {
            OutputFormat.PDF: 'PDFGenerator',
            OutputFormat.WORD: 'DOCXGenerator',
            OutputFormat.IMAGE: 'ImageGenerator',
            OutputFormat.MARKDOWN: 'MarkdownGenerator',
            OutputFormat.PPTX: 'PPTXGenerator'
        }
        return generators.get(format_type, 'PDFGenerator')