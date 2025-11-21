# syntax=docker/dockerfile:1

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# System dependencies required by OCR, PDF parsing, and native libraries used in the service
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    poppler-utils \
    tesseract-ocr \
    libmagic1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    libreoffice \
    curl \
  && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip

# Install Python dependencies; cache the download wheel directory between builds
COPY requirements.txt pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt

# Copy application source
COPY . .

# Ensure in-repo modules are importable without installing the package
ENV PYTHONPATH=/app

EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
