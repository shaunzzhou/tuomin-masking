"""
文档后处理模块
负责将脱敏后的内容生成各种格式的文档
"""

from .core.base_generatorimport BaseDocumentGenerator
from .pdf.generatorimport PDFGenerator
from .word.generatorimport WordGenerator
from .image.generatorimport ImageGenerator
from .core.for mat_detectorimport FormatDetector
from .core.output_managerimport OutputManager

__all__ = [
'BaseDocumentGenerator',
'PDFGenerator',
'WordGenerator',
'ImageGenerator',
'FormatDetector',
'OutputManager'
]