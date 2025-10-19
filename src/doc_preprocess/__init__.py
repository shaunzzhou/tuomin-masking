"""
Document preprocessing module

This module provides various document parsing and preprocessing capabilities:
- Core routing for different document types
- Specialized parsers for different formats (PDF, images, etc.)
- Image processing and OCR capabilities
"""

from .core.router import ProcessingRouter
from .pdf.layout_pdf import LayoutPDFParser
from .pdf.paddle_ocr import PaddleOCRDocumentParser
from .pdf.docling import DoclingDocumentParser
from .image.ocr_parser import PaddleOCRImageParser

__all__ = [
    # Core routing
    'ProcessingRouter',
    'LayoutPDFParser',

    # PDF parsers
    'PaddleOCRDocumentParser',
    'DoclingDocumentParser',

    # Image processing
    'PaddleOCRImageParser',
]
