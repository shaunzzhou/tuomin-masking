"""
文档后处理核心模块
"""

from .output_managerimport OutputManager
from .for mat_detectorimport FormatDetector, OutputFormat
from .base_generatorimport BaseDocumentGenerator

__all__ = ['OutputManager', 'FormatDetector', 'OutputFormat', 'BaseDocumentGenerator']