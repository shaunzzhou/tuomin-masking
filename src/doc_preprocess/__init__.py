"""
Document preprocessing module

This module provides various document parsing and preprocessing capabilities:
- Core routing for different document types
- Specialized parsers for different formats (PDF, images, etc.)
- Image processing and OCR capabilities
- A fallback magic-pdf path when primary parsers are unavailable
"""

from .core.router import ProcessingRouter
from .pdf.paddle_ocr import PaddleOCRDocumentParser
from .pdf.docling import DoclingDocumentParser
from .image.ocr_parser import PaddleOCRImageParser
from .pdf.magic_pdf import process_pdf_file

__all__ = [
    # Core routing
    'ProcessingRouter',

    # PDF parsers
    'PaddleOCRDocumentParser',
    'DoclingDocumentParser',

    # Image processing
    'PaddleOCRImageParser',

    # Fallback magic-pdf support
    'process_pdf_file'
]
