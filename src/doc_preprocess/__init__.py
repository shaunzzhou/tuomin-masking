"""
Document preprocessing module

This module provides various document parsing and preprocessing capabilities:
- Core routing for different document types
- Specialized parsers for different for mats (PDF, images, etc.)
- Image processing and OCR capabilities
- Legacy support for existing functionality
"""

from .core.router import ProcessingRouter
from .pdf.paddle_ocr import PaddleOCRDocumentParser
from .pdf.docling import DoclingDocumentParser
from .image.ocr_parser import PaddleOCRImageParser
from .legacy.pdf2md import process_pdf_file

__all__ = [
    # Core routing
    'ProcessingRouter',

    # PDF parsers
    'PaddleOCRDocumentParser',
    'DoclingDocumentParser',

    # Image processing
    'PaddleOCRImageParser',

    # Legacy support
    'process_pdf_file'
]