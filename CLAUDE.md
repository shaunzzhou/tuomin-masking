# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Chinese document masking tool (文档脱敏工具) that uses AI to identify and mask sensitive information in documents. The system currently supports PDF files and provides both command-line and web interfaces.

## Core Architecture

### Main Components

- **Document Preprocessing** (`src/doc_preprocess/`): Converts PDFs to markdown format
- **Data Masking** (`src/data_masking/`): Core masking logic with NER models and various maskers
- **Web Application** (`src/web_app.py`): FastAPI-based web interface
- **CLI Interface** (`src/main.py`): Command-line interface for batch processing

### Key Modules

- `src/data_masking/maskers/document_masker.py`: Main document masking orchestrator
- `src/data_masking/NER_model.py`: Named Entity Recognition model integration
- `src/data_masking/maskers/data_masker.py`: Core masking/unmasking functionality
- `src/doc_preprocess/pdf2md.py`: PDF to markdown conversion

## Development Commands

### Environment Setup
```bash
# Install dependencies and setup environment
./scripts/install.sh

# Start web server
./scripts/start.sh
```

### Package Management
```bash
# Install dependencies (uses uv package manager)
uv pip install -e .

# Install development dependencies
uv pip install -e .[dev]
```

### Running the Application

#### Web Interface
```bash
# Start web server
uv run python src/main.py web --host 0.0.0.0 --port 8000

# Or use start script
./scripts/start.sh
```

#### Command Line Interface
```bash
# Process single file
uv run python src/main.py file input.pdf -o output_dir

# Batch process files
uv run python src/main.py batch input_dir -o output_dir

# Unmask document
uv run python src/main.py file input.pdf -a unmask
```

### Testing
```bash
# Run project tests
uv run python tests/test_project.py

# Run specific test modules
uv run python tests/test_pdf_text_masking.py
uv run python tests/test_image_masking.py
uv run python tests/test_system.py
```

### Code Quality
```bash
# Format code
uv run black src/ tests/

# Sort imports
uv run isort src/ tests/

# Lint code
uv run flake8 src/ tests/
```

## Key Design Patterns

### Masking Process Flow
1. Document Upload → PDF Processing → Text Extraction
2. NER Model → Entity Detection → Masking Token Generation
3. Content Replacement → Masked Document Generation
4. Metadata Storage (masking info + report)

### Output Files Generated
- `*_masked.md`: Masked document content
- `*_masking_info.json`: Mapping between original and masked entities (for restoration)
- `*_masking_report.txt`: Human-readable processing report

### Technology Stack
- **Backend**: FastAPI, Python 3.9+
- **PDF Processing**: magic-pdf, PyMuPDF
- **AI/ML**: transformers, torch, modelscope
- **Package Manager**: uv (preferred over pip)
- **Templates**: Jinja2 for web interface

## File Structure Patterns

- Web uploads go to `data/uploads/`
- Processed outputs go to `data/outputs/`
- Templates in `templates/`
- Static files in `static/`

## Environment Configuration

Copy `env.example` to `.env` and configure:
- Model paths and configurations
- Server settings (host, port)
- Debug flags

## Extension Points

The codebase is designed to support additional file formats beyond PDF. See `如何扩展文件格式支持.md` for detailed extension guidance.