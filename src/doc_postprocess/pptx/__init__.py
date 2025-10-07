"""
PPTX输出生成器
"""

from .generator import PPTXGenerator
from .native_writer import PptxNativeWriter

__all__ = ['PPTXGenerator', 'PptxNativeWriter']