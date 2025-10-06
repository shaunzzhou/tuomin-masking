"""
文档后处理模块
负责将脱敏后的内容生成各种格式的文档
"""

from .core.base_generator import BaseDocumentGenerator
from .pdf.generator import PDFGenerator
from .word.generator import WordGenerator
from .image.generator import ImageGenerator
from .pptx.generator import PPTXGenerator
from .core.format_detector import FormatDetector
from .core.output_manager import OutputManager

__all__ = [
    'BaseDocumentGenerator',
    'PDFGenerator',
    'WordGenerator',
    'ImageGenerator',
    'PPTXGenerator',
    'FormatDetector',
    'OutputManager'
]