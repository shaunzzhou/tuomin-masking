"""Centralised application configuration using Pydantic settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Union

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
    preferred_pdf_processor: str = Field("layout_pdf", alias="PREFERRED_PDF_PROCESSOR")

    # api_keys: List[str] = Field(default_factory=list, alias="API_KEYS")
    # 【修改点 1】：类型注解增加 Union[List[str], str]
    # 这样 Pydantic 如果 JSON 解析失败，会回退到将其视为普通字符串，而不是直接报错
    api_keys: Union[List[str], str] = Field(default_factory=list, alias="API_KEYS")

    docling_api_url: str = Field(
        "https://ai.antalpha.com/api/v1/docling/v1alpha/convert/file", alias="DOCLING_API_URL"
    )
    docling_api_key: str = Field("", alias="DOCLING_API_KEY")

    paddle_ocr_api_url: str = Field(
        "https://api.ai.antalpha.com/v1/paddleOCR/ocr",
        alias="PADDLE_OCR_API_URL",
    )
    paddle_ocr_api_key: str = Field("", alias="PADDLE_OCR_API_KEY")

    metrics_enabled: bool = Field(True, alias="METRICS_ENABLED")

    # 【修改点 2】：增强验证器逻辑，处理带有方括号和引号的字符串
    @field_validator("api_keys", mode="before")
    @classmethod
    def _split_api_keys(cls, value: Union[str, List[str]]) -> List[str]:
        if isinstance(value, list):
            return value

        if not value:
            return []

        if isinstance(value, str):
            # 1. 去除首尾空白
            value = value.strip()

            # 2. 如果字符串看起来像 Python 列表 "['key']"，去除方括号
            if value.startswith("[") and value.endswith("]"):
                value = value[1:-1]

            # 3. 按逗号分割，并清洗每一项的引号（单引号和双引号）和空格
            return [
                chunk.strip().strip("'").strip('"')
                for chunk in value.split(",")
                if chunk.strip()
            ]

        return []

    @field_validator("preferred_pdf_processor", mode="after")
    @classmethod
    def _normalise_processor(cls, value: str) -> str:
        normalised = value.lower()
        if normalised not in {"layout_pdf", "paddle_ocr", "docling"}:
            return "layout_pdf"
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


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return a cached settings instance."""

    return AppSettings()


__all__ = ["AppSettings", "get_settings"]
