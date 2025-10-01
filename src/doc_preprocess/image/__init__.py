"""
Imageprocessingmodule-预处理阶段
只负责图像解析，不包含后处理功能
"""

from .ocr_parser import PaddleOCRImageParser

__all__ = ['PaddleOCRImageParser']