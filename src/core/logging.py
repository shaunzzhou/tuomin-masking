"""
结构化日志系统
提供请求级别追踪和性能监控
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional


class RequestLogger:
    """请求级别的日志记录器"""

    def __init__(self, request_id: Optional[str] = None):
        self.request_id = request_id or str(uuid.uuid4())
        self.logger = logging.getLogger('masking_service.requests')
        self.start_time = time.time()
        self.stage_times: Dict[str, float] = {}

    def log_stage(self, stage: str, status: str = "start", **kwargs):
        current_time = time.time()
        timestamp = datetime.now().isoformat()

        stage_key = f"{stage}_start"
        if status == "end" and stage_key in self.stage_times:
            duration = current_time - self.stage_times[stage_key]
            kwargs["duration"] = round(duration, 3)

        if status == "start":
            self.stage_times[stage_key] = current_time

        payload = {
            "request_id": self.request_id,
            "timestamp": timestamp,
            "stage": stage,
            "status": status,
            **kwargs,
        }

        event = f"{stage}.{status}"
        self.logger.log(
            logging.ERROR if status == "failed" else logging.INFO,
            event,
            extra={"payload": payload},
        )

    def log_request_start(self, client_ip: str, file_name: str, file_size: int, **kwargs):
        self.log_stage(
            "request",
            "start",
            client_ip=client_ip,
            file_name=file_name,
            file_size=file_size,
            **kwargs,
        )

    def log_request_end(self, status: str, **kwargs):
        total_duration = time.time() - self.start_time
        self.log_stage(
            "request",
            "end",
            total_duration=round(total_duration, 3),
            final_status=status,
            **kwargs,
        )

    def log_parsing(self, status: str, **kwargs):
        self.log_stage("parsing", status, **kwargs)

    def log_ai_masking(self, status: str, **kwargs):
        self.log_stage("ai_masking", status, **kwargs)

    def log_result_generation(self, status: str, **kwargs):
        self.log_stage("result_generation", status, **kwargs)

    def log_error(self, error_code: str, error_msg: str, component: str = "", **kwargs):
        self.log_stage(
            "error",
            "failed",
            error_code=error_code,
            error_message=error_msg,
            component=component,
            **kwargs,
        )


class FileCleanupLogger:
    """文件清理日志记录器"""

    def __init__(self):
        self.logger = logging.getLogger('masking_service.file_cleanup')

    def log_cleanup_task(
            self,
            files_scanned: int,
            files_expired: int,
            files_deleted: int,
            cleanup_duration: float,
            errors: int = 0,
    ):
        payload = {
            "timestamp": datetime.now().isoformat(),
            "files_scanned": files_scanned,
            "files_expired": files_expired,
            "files_deleted": files_deleted,
            "cleanup_duration": round(cleanup_duration, 3),
            "errors": errors,
        }
        self.logger.info("cleanup.task", extra={"payload": payload})

    def log_file_deleted(self, file_id: str, reason: str, file_age: int):
        payload = {
            "file_id": file_id,
            "timestamp": datetime.now().isoformat(),
            "reason": reason,
            "file_age": file_age,
        }
        self.logger.info("cleanup.file_deleted", extra={"payload": payload})

    def log_cleanup_error(self, file_id: str, error_msg: str):
        payload = {
            "file_id": file_id,
            "timestamp": datetime.now().isoformat(),
            "error_message": error_msg,
        }
        self.logger.error("cleanup.error", extra={"payload": payload})


class SecurityLogger:
    """安全相关日志记录器"""

    def __init__(self):
        self.logger = logging.getLogger('masking_service.security')

    def log_suspicious_activity(self, client_ip: str, reason: str, details: str, action: str):
        payload = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "reason": reason,
            "details": details,
            "action": action,
        }
        self.logger.warning("security.suspicious_activity", extra={"payload": payload})

    def log_auth_failure(self, client_ip: str, api_key_prefix: str, reason: str):
        payload = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "api_key_prefix": api_key_prefix,
            "reason": reason,
        }
        self.logger.warning("security.auth_failure", extra={"payload": payload})

    def log_auth_success(self, client_ip: str, api_key_prefix: str):
        payload = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "api_key_prefix": api_key_prefix,
        }
        self.logger.info("security.auth_success", extra={"payload": payload})


class JsonFormatter(logging.Formatter):
    """结构化JSON日志格式化器."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        extra_payload = getattr(record, "payload", None)
        if isinstance(extra_payload, dict):
            payload.update(extra_payload)

        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def setup_logging(log_level: str = "INFO", log_format: str = "json", log_file: Optional[str] = None):
    """Configure structured logging for the service."""

    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(level)

    plain_format = "%(asctime)s - %(levelname)s %(filename)s:%(lineno)d - %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"
    formatter: logging.Formatter

    if log_format.lower() == "json":
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(plain_format, date_format)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    for logger_name in (
            "masking_service",
            "masking_service.requests",
            "masking_service.file_cleanup",
            "masking_service.security",
    ):
        logging.getLogger(logger_name).setLevel(level)

    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    logging.getLogger('uvicorn').setLevel(logging.INFO)

    logging.getLogger("masking_service.startup").info(
        "logging.initialised",
        extra={
            "payload": {
                "level": log_level.upper(),
                "format": log_format,
                "log_file": str(log_file) if log_file else None,
            }
        },
    )


def create_request_logger(request_id: Optional[str] = None) -> RequestLogger:
    return RequestLogger(request_id)


def create_cleanup_logger() -> FileCleanupLogger:
    return FileCleanupLogger()


def create_security_logger() -> SecurityLogger:
    return SecurityLogger()


cleanup_logger = FileCleanupLogger()
security_logger = SecurityLogger()
