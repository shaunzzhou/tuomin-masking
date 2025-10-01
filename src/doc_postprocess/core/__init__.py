"""
文档后处理核心模块
"""

from .output_manager import OutputManager
from .format_detector import FormatDetector, OutputFormat
from .base_generator import BaseDocumentGenerator

__all__ = ['OutputManager', 'FormatDetector', 'OutputFormat', 'BaseDocumentGenerator']