"""Centralised application configuration using Pydantic settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Runtime configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field("development", alias="ENVIRONMENT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    log_format: str = Field("json", alias="LOG_FORMAT", description="json or plain")

    file_retention_minutes: int = Field(10, alias="FILE_RETENTION_MINUTES")
    cleanup_interval_seconds: int = Field(60, alias="FILE_CLEANUP_INTERVAL")
    max_file_size: int = Field(50 * 1024 * 1024, alias="MAX_FILE_SIZE")

    upload_dir: Path = Field(Path("data/uploads"), alias="UPLOAD_DIR")
    output_dir: Path = Field(Path("data/outputs"), alias="OUTPUT_DIR")
    ocr_debug_dir: Path = Field(Path("data/ocr"), alias="OCR_DEBUG_DIR")
    debug_dir: Path = Field(Path("data/debug"), alias="DEBUG_DIR")

    confidence_threshold: float = Field(0.8, alias="CONFIDENCE_THRESHOLD")
    preferred_pdf_processor: str = Field("paddle_ocr", alias="PREFERRED_PDF_PROCESSOR")
    force_magic_pdf: bool = Field(False, alias="FORCE_MAGIC_PDF")

    api_keys: List[str] = Field(default_factory=list, alias="API_KEYS")

    docling_api_url: str = Field(
        "https://ai.antalpha.com/api/v1/docling/v1alpha/convert/file", alias="DOCLING_API_URL"
    )
    docling_api_key: str = Field("", alias="DOCLING_API_KEY")

    paddle_ocr_api_url: str = Field(
        "https://api.ai.antalpha.com/v1/paddleOCR/ocr",
        alias="PADDLE_OCR_API_URL",
    )
    paddle_ocr_api_key: str = Field("", alias="PADDLE_OCR_API_KEY")

    ner_model_name: str = Field(
        "iic/nlp_raner_named-entity-recognition_chinese-base-generic", alias="NER_MODEL_NAME"
    )

    metrics_enabled: bool = Field(True, alias="METRICS_ENABLED")

    @field_validator("api_keys", mode="before")
    @classmethod
    def _split_api_keys(cls, value: str | List[str]) -> List[str]:
        if isinstance(value, list):
            return value
        if not value:
            return []
        return [chunk.strip() for chunk in value.split(",") if chunk.strip()]

    @field_validator("preferred_pdf_processor", mode="after")
    @classmethod
    def _normalise_processor(cls, value: str) -> str:
        normalised = value.lower()
        if normalised not in {"paddle_ocr", "docling", "magic_pdf"}:
            return "paddle_ocr"
        return normalised

    @field_validator("log_format", mode="after")
    @classmethod
    def _normalise_log_format(cls, value: str) -> str:
        fmt = value.lower()
        return fmt if fmt in {"json", "plain"} else "json"

    @field_validator("upload_dir", "output_dir", "ocr_debug_dir", "debug_dir", mode="after")
    @classmethod
    def _ensure_path(cls, value: Path) -> Path:
        return value if isinstance(value, Path) else Path(value)

    @field_validator("force_magic_pdf", mode="before")
    @classmethod
    def _coerce_bool(cls, value) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        return str(value).lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return a cached settings instance."""

    return AppSettings()


__all__ = ["AppSettings", "get_settings"]
