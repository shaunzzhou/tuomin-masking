"""
结构化日志系统
提供请求级别追踪和性能监控
"""

import logging
import json
import time
from datetime import datetime
from typing import Dict, Optional
from pathlib import Path
import uuid


class RequestLogger:
    """请求级别的日志记录器"""

    def __init__(self, request_id: Optional[str] = None):
        """
        初始化请求日志记录器

        Args:
            request_id: 请求ID, 如果不提供则自动生成
        """
        self.request_id = request_id or str(uuid.uuid4())
        self.logger = logging.getLogger('masking_service')
        self.start_time = time.time()
        self.stage_times: Dict[str, float] = {}



    def log_stage(self, stage: str, status: str = "start", **kwargs):
        """
        记录处理环节

        Args:
            stage: 处理阶段名称
            status: 状态("start", "end", "failed")
            **kwargs: 额外的日志数据
        """
        current_time = time.time()
        timestamp = datetime.now().isoformat()

        # 计算阶段耗时
        stage_key = f"{stage}_start"
        if status == "end" and stage_key in self.stage_times:
            duration = current_time - self.stage_times[stage_key]
            kwargs["duration"] = round(duration, 3)

        # 记录阶段开始时间
        if status == "start":
            self.stage_times[stage_key] = current_time

        # 构建日志数据
        log_data = {
            "request_id": self.request_id,
            "timestamp": timestamp,
            "stage": stage,
            "status": status,
            **kwargs
        }

        # 根据状态选择日志级别
        event = f"{stage}_{status}"
        if status == "failed":
            self.logger.error(f"{event}:{json.dumps(log_data, ensure_ascii=False)}")
        else:
            self.logger.info(f"{event}:{json.dumps(log_data, ensure_ascii=False)}")



    def log_request_start(self, client_ip: str, file_name: str, file_size: int, **kwargs):
        """记录请求开始"""
        self.log_stage(
            "request",
            "start",
            client_ip=client_ip,
            file_name=file_name,
            file_size=file_size,
            **kwargs
        )



    def log_request_end(self, status: str, **kwargs):
        """记录请求结束"""
        total_duration = time.time() - self.start_time
        self.log_stage(
            "request",
            "end",
            total_duration=round(total_duration, 3),
            final_status=status,
            **kwargs
        )



    def log_docling_parsing(self, status: str, **kwargs):
        """记录Docling解析"""
        self.log_stage("docling_parsing", status, **kwargs)



    def log_ai_masking(self, status: str, **kwargs):
        """记录AI脱敏"""
        self.log_stage("ai_masking", status, **kwargs)



    def log_result_generation(self, status: str, **kwargs):
        """记录结果生成"""
        self.log_stage("result_generation", status, **kwargs)



    def log_error(self, error_code: str, error_msg: str, component: str = "", **kwargs):
        """记录错误信息"""
        self.log_stage(
            "error",
            "failed",
            error_code=error_code,
            error_message=error_msg,
            component=component,
            **kwargs
        )


class FileCleanupLogger:
    """文件清理日志记录器"""

    def __init__(self):
        self.logger = logging.getLogger('file_cleanup')



    def log_cleanup_task(self, files_scanned: int, files_expired: int,
                        files_deleted: int, cleanup_duration: float, errors: int = 0):
        """记录清理任务"""
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "files_scanned": files_scanned,
            "files_expired": files_expired,
            "files_deleted": files_deleted,
            "cleanup_duration": round(cleanup_duration, 3),
            "errors": errors
        }
        self.logger.info(f"cleanup_task:{json.dumps(log_data, ensure_ascii=False)}")



    def log_file_deleted(self, file_id: str, reason: str, file_age: int):
        """记录文件删除"""
        log_data = {
            "file_id": file_id,
            "timestamp": datetime.now().isoformat(),
            "reason": reason,  # "expired", "failed", "immediate"
            "file_age": file_age  # 秒
        }
        self.logger.info(f"file_deleted:{json.dumps(log_data, ensure_ascii=False)}")



    def log_cleanup_error(self, file_id: str, error_msg: str):
        """记录清理错误"""
        log_data = {
            "file_id": file_id,
            "timestamp": datetime.now().isoformat(),
            "error_message": error_msg
        }
        self.logger.error(f"cleanup_error:{json.dumps(log_data, ensure_ascii=False)}")


class SecurityLogger:
    """安全相关日志记录器"""

    def __init__(self):
        self.logger = logging.getLogger('security')



    def log_suspicious_activity(self, client_ip: str, reason: str, details: str, action: str):
        """记录可疑活动"""
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "reason": reason,  # "rate_limit_exceeded", "invalid_file_type", "oversized_file"
            "details": details,
            "action": action  # "blocked", "throttled"
        }
        self.logger.warning(f"suspicious_activity:{json.dumps(log_data, ensure_ascii=False)}")



    def log_auth_failure(self, client_ip: str, api_key_prefix: str, reason: str):
        """记录认证失败"""
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "api_key_prefix": api_key_prefix,
            "reason": reason  # "invalid_key", "missing_key", "expired_key"
        }
        self.logger.warning(f"auth_failure:{json.dumps(log_data, ensure_ascii=False)}")



    def log_auth_success(self, client_ip: str, api_key_prefix: str):
        """记录认证成功"""
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "client_ip": client_ip,
            "api_key_prefix": api_key_prefix
        }
        self.logger.info(f"auth_success:{json.dumps(log_data, ensure_ascii=False)}")



def setup_logging(log_level: str = "INFO", log_file: Optional[str] = None):
    """
    设置日志配置

    Args:
        log_level: 日志级别
        log_file: 日志文件路径（可选）
    """
    # 设置日志格式
    log_format = "%(asctime)s-%(name)s-%(levelname)s-%(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    # 配置根日志记录器
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format=log_format,
        datefmt=date_format
    )

    # 如果指定了日志文件，添加文件处理器
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(getattr(logging, log_level.upper()))
        file_handler.setFormatter(logging.Formatter(log_format, date_format))

        # 为所有相关的日志记录器添加文件处理器
        loggers = ['masking_service', 'file_cleanup', 'security']
        for logger_name in loggers:
            logger = logging.getLogger(logger_name)
            logger.addHandler(file_handler)

    # 设置第三方库的日志级别
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('uvicorn').setLevel(logging.INFO)

    print(f"日志系统已配置，级别:{log_level}, 文件:{log_file or '控制台'}")



def create_request_logger(request_id: Optional[str] = None) -> RequestLogger:
    """创建请求日志记录器的工厂函数"""
    return RequestLogger(request_id)



def create_cleanup_logger() -> FileCleanupLogger:
    """创建文件清理日志记录器的工厂函数"""
    return FileCleanupLogger()



def create_security_logger() -> SecurityLogger:
    """创建安全日志记录器的工厂函数"""
    return SecurityLogger()



# 全局日志记录器实例
cleanup_logger = FileCleanupLogger()
security_logger = SecurityLogger()