"""Utility helpers for converting legacy Microsoft Office formats."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, Optional, Tuple

logger = None  # lazy import to avoid circular FastAPI logging setups


class OfficeConversionError(RuntimeError):
    """Raised when legacy Office document conversion fails."""


def _get_logger():
    global logger
    if logger is None:
        import logging

        logger = logging.getLogger(__name__)
    return logger


def _find_libreoffice_executable(candidate_names: Iterable[str] = ("soffice", "libreoffice")) -> Optional[str]:
    """Return the first LibreOffice executable available on PATH."""
    for name in candidate_names:
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return None


def _normalise_format(target_format: str) -> str:
    """Normalise ``--convert-to`` targets (strip leading dots, lower-case)."""
    fmt = target_format.strip().lower()
    if fmt.startswith("."):
        fmt = fmt[1:]
    return fmt


def convert_office_document(
    input_path: Path,
    target_format: str,
    output_dir: Optional[Path] = None,
    timeout_seconds: int = 180,
) -> Tuple[Path, Optional[TemporaryDirectory]]:
    """Convert *input_path* to *target_format* using LibreOffice.

    Args:
        input_path: Path to the source file (e.g. ``.doc``).
        target_format: LibreOffice ``--convert-to`` target (``docx``, ``pptx``, ``doc``...).
        output_dir: Optional directory to place converted artefact. When omitted a temporary
            directory is created and returned so callers can decide on the lifetime.
        timeout_seconds: Subprocess timeout guard.

    Returns:
        Tuple of (converted_path, temp_dir_reference). When *output_dir* is provided, the
        second item will be ``None``; otherwise the caller must keep the temporary directory
        alive for as long as the converted file is needed.
    """

    log = _get_logger()
    input_path = Path(input_path).resolve()
    if not input_path.exists():
        raise OfficeConversionError(f"待转换文件不存在: {input_path}")

    libreoffice_exe = _find_libreoffice_executable()
    if not libreoffice_exe:
        raise OfficeConversionError(
            "未找到 LibreOffice (soffice) 命令，无法转换旧版 Office 文档。"
            "请安装 LibreOffice 并确保命令 `soffice` 或 `libreoffice` 在 PATH 中。"
        )

    target_format = _normalise_format(target_format)
    output_dir_ref: Optional[TemporaryDirectory] = None

    if output_dir is None:
        output_dir_ref = TemporaryDirectory(prefix="office_convert_")
        convert_dir = Path(output_dir_ref.name)
    else:
        convert_dir = Path(output_dir).resolve()
        convert_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        libreoffice_exe,
        "--headless",
        "--convert-to",
        target_format,
        "--outdir",
        str(convert_dir),
        str(input_path),
    ]

    log.debug("调用 LibreOffice 转换: %s", " ".join(cmd))
    process = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout_seconds,
        check=False,
    )

    stdout_text = process.stdout.decode("utf-8", errors="ignore").strip()
    stderr_text = process.stderr.decode("utf-8", errors="ignore").strip()

    if process.returncode != 0:
        message = stderr_text or stdout_text or "未知错误"
        log.error("LibreOffice 转换失败 (%s): %s", process.returncode, message)
        if output_dir_ref is not None:
            output_dir_ref.cleanup()
        raise OfficeConversionError(f"LibreOffice 转换失败 ({process.returncode}): {message}")

    # Determine expected output suffix (LibreOffice ignores dotless extension when comparing).
    suffix = target_format.split(":")[0]
    suffix = _normalise_format(suffix)

    expected_name = f"{input_path.stem}.{suffix}"
    candidate_path = convert_dir / expected_name
    if not candidate_path.exists():
        # fallback search: LibreOffice may append suffixes or alter casing
        matches = list(convert_dir.glob(f"{input_path.stem}*.{suffix}"))
        if not matches:
            log.error("LibreOffice 未生成预期的输出文件: %s", expected_name)
            if output_dir_ref is not None:
                output_dir_ref.cleanup()
            raise OfficeConversionError("LibreOffice 转换后未找到输出文件")
        candidate_path = matches[0]

    log.info("LibreOffice 转换成功: %s -> %s", input_path.name, candidate_path.name)
    return candidate_path, output_dir_ref


def convert_to_docx(input_path: Path, working_dir: Optional[Path] = None) -> Tuple[Path, Optional[TemporaryDirectory]]:
    """Ensure ``.doc`` files are converted to ``.docx``."""
    return convert_office_document(input_path, "docx", output_dir=working_dir)


def convert_to_pptx(input_path: Path, working_dir: Optional[Path] = None) -> Tuple[Path, Optional[TemporaryDirectory]]:
    """Ensure ``.ppt`` files are converted to ``.pptx``."""
    return convert_office_document(input_path, "pptx", output_dir=working_dir)


def convert_docx_to_doc(input_path: Path, output_dir: Path) -> Path:
    """Convert a ``.docx`` artefact back to ``.doc``."""
    converted_path, temp_dir = convert_office_document(input_path, "doc", output_dir=output_dir)
    if temp_dir is not None:
        # When caller supplies output_dir we shouldn't receive a temp dir, but double-check.
        temp_dir.cleanup()
    return converted_path


def convert_pptx_to_ppt(input_path: Path, output_dir: Path) -> Path:
    """Convert a ``.pptx`` artefact back to ``.ppt``."""
    converted_path, temp_dir = convert_office_document(input_path, "ppt", output_dir=output_dir)
    if temp_dir is not None:
        temp_dir.cleanup()
    return converted_path
