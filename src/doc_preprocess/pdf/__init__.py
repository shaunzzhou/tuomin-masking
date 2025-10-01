"""
PDF解析器模块
"""

from .docling import DoclingDocumentParser
from .paddle_ocr import PaddleOCRDocumentParser

__all__ = ['DoclingDocumentParser', 'PaddleOCRDocumentParser']