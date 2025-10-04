"""
文件生命周期管理模块
提供10分钟TTL文件自动清理功能
"""

import os
import asyncio
import logging
import time
import uuid
from datetime import datetime
from typing import Dict, Any, Optional
from pathlib import Path
from dataclasses import dataclass

from src.core.metrics import record_cleanup_run, update_active_files

logger = logging.getLogger(__name__)

@dataclass
class FileMetadata:
    """文件元数据"""
    file_id: str
    file_path: str
    upload_time: float
    expires_at: float
    status: str  # "processing", "completed", "failed"
    original_filename: str
    file_size: int

class FileManager:
    """文件生命周期管理器"""

    def __init__(self, ttl_minutes: int = 10, cleanup_interval: int = 60):
        """
        初始化文件管理器

        Args:
            ttl_minutes: 文件生存时间(分钟)
            cleanup_interval: 清理检查间隔(秒)
        """
        self.ttl_seconds = ttl_minutes * 60
        self.cleanup_interval = cleanup_interval
        self.file_metadata: Dict[str, FileMetadata] = {}
        self._cleanup_task: Optional[asyncio.Task] = None
        self._running = False



    async def save_file_with_ttl(self, file_content: bytes, original_filename: str,
                                upload_dir: Path) -> tuple[str, Path]:
        """
        保存文件并设置TTL

        Args:
            file_content: 文件内容
            original_filename: 原始文件名
            upload_dir: 上传目录

        Returns:
            tuple: (file_id, file_path)
        """
        # 生成唯一文件ID
        file_id = str(uuid.uuid4())

        # 保持原始文件扩展名
        file_suffix = Path(original_filename).suffix
        saved_filename = f"{file_id}{file_suffix}"
        file_path = upload_dir / saved_filename

        # 确保目录存在
        upload_dir.mkdir(parents = True, exist_ok = True)

        # 保存文件
        with open(file_path, "wb") as f:
            f.write(file_content)

        # 记录文件元数据
        current_time = datetime.now().timestamp()
        metadata = FileMetadata(
            file_id = file_id,
            file_path = str(file_path),
            upload_time = current_time,
            expires_at = current_time + self.ttl_seconds,
            status = "processing",
            original_filename = original_filename,
            file_size = len(file_content)
        )

        self.file_metadata[file_id] = metadata
        update_active_files(len(self.file_metadata))

        logger.info(f"文件保存成功:{original_filename}->{file_id}, TTL:{self.ttl_seconds}秒")

        return file_id, file_path



    async def update_file_status(self, file_id: str, status: str):
        """更新文件状态"""
        if file_id in self.file_metadata:
            self.file_metadata[file_id].status = status
            logger.debug(f"文件状态更新:{file_id}->{status}")



    async def get_file_info(self, file_id: str) -> Optional[Dict[str, Any]]:
        """获取文件信息"""
        if file_id not in self.file_metadata:
            return None

        metadata = self.file_metadata[file_id]
        current_time = datetime.now().timestamp()

        return {
            "file_id": file_id,
            "original_filename": metadata.original_filename,
            "file_size": metadata.file_size,
            "status": metadata.status,
            "upload_time": datetime.fromtimestamp(metadata.upload_time).isoformat(),
            "expires_at": datetime.fromtimestamp(metadata.expires_at).isoformat(),
            "expires_in_seconds": max(0, int(metadata.expires_at - current_time)),
            "is_expired": current_time > metadata.expires_at
        }



    async def start_cleanup_scheduler(self):
        """启动定时清理任务"""
        if self._cleanup_task and not self._cleanup_task.done():
            logger.warning("清理任务已经在运行")
            return

        self._running = True
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        logger.info(f"文件清理调度器启动，清理间隔:{self.cleanup_interval}秒, TTL:{self.ttl_seconds}秒")



    async def _cleanup_loop(self):
        """清理循环"""
        while self._running:
            try:
                await self.cleanup_expired_files()
                await asyncio.sleep(self.cleanup_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"清理任务异常:{str(e)}")
                await asyncio.sleep(self.cleanup_interval)



    async def cleanup_expired_files(self):
        """清理过期文件"""
        sweep_started = time.perf_counter()
        current_time = datetime.now().timestamp()
        expired_files = []

        # 查找过期文件
        for file_id, metadata in self.file_metadata.items():
            if current_time > metadata.expires_at:
                expired_files.append(file_id)

        if not expired_files:
            duration = time.perf_counter() - sweep_started
            record_cleanup_run(0, 0, duration)
            update_active_files(len(self.file_metadata))
            return

        logger.info(f"发现{len(expired_files)}个过期文件，开始清理")

        # 清理过期文件
        cleanup_stats = {
            "total_files": len(expired_files),
            "deleted_files": 0,
            "failed_files": 0,
            "errors": []
        }

        for file_id in expired_files:
            try:
                await self.secure_delete_file(file_id)
                cleanup_stats["deleted_files"] += 1
            except Exception as e:
                cleanup_stats["failed_files"] += 1
                cleanup_stats["errors"].append(f"{file_id}:{str(e)}")
                logger.error(f"清理文件失败{file_id}:{str(e)}")

        record_cleanup_run(
            files_deleted=cleanup_stats["deleted_files"],
            files_failed=cleanup_stats["failed_files"],
            duration_seconds=time.perf_counter() - sweep_started,
        )
        update_active_files(len(self.file_metadata))

        logger.info(
            f"清理完成:成功{cleanup_stats['deleted_files']}个, "
            f"失败{cleanup_stats['failed_files']}个"
        )



    async def secure_delete_file(self, file_id: str):
        """安全删除文件"""
        if file_id not in self.file_metadata:
            logger.warning(f"文件ID不存在:{file_id}")
            return

        metadata = self.file_metadata[file_id]
        file_path = Path(metadata.file_path)

        # 检查文件是否存在
        if not file_path.exists():
            logger.warning(f"文件不存在，跳过删除:{file_path}")
            del self.file_metadata[file_id]
            return

        try:
            # 安全删除：用随机数据覆盖文件内容
            file_size = file_path.stat().st_size
            if file_size > 0:
                with open(file_path, "r+b") as f:
                    # 覆盖3次
                    for _ in range(3):
                        f.seek(0)
                        f.write(os.urandom(file_size))
                        f.flush()
                        os.fsync(f.fileno())

            # 删除文件
            file_path.unlink()

            # 删除同名输出文件
            await self._cleanup_related_files(metadata.original_filename)

            # 从元数据中删除
            del self.file_metadata[file_id]
            update_active_files(len(self.file_metadata))

            logger.info(f"文件安全删除成功:{file_id}({metadata.original_filename})")

        except Exception as e:
            logger.error(f"文件删除失败{file_id}:{str(e)}")
            raise



    async def _cleanup_related_files(self, original_filename: str):
        """清理相关的输出文件"""
        try:
            # 获取项目根目录
            project_root = Path(__file__).parent.parent.parent
            output_dir = project_root / "data" / "outputs"

            if not output_dir.exists():
                return

            base_name = Path(original_filename).stem
            patterns = [
                f"{base_name}_masked.md",
                f"{base_name}_masking_info.json",
                f"{base_name}_masking_report.txt",
            ]

            for pattern in patterns:
                file_path = output_dir / pattern
                if file_path.exists():
                    file_path.unlink()
                    logger.debug(f"清理相关文件:{pattern}")

        except Exception as e:
            logger.warning(f"清理相关文件失败:{str(e)}")



    async def immediate_cleanup(self, file_id: str):
        """立即清理文件（用于处理失败时）"""
        logger.info(f"立即清理文件:{file_id}")
        await self.secure_delete_file(file_id)



    def get_cleanup_statistics(self) -> Dict[str, Any]:
        """获取清理统计信息"""
        current_time = datetime.now().timestamp()
        total_files = len(self.file_metadata)
        expired_files = sum(1 for m in self.file_metadata.values() if current_time > m.expires_at)

        return {
            "total_files": total_files,
            "active_files": total_files - expired_files,
            "expired_files": expired_files,
            "ttl_seconds": self.ttl_seconds,
            "cleanup_interval": self.cleanup_interval,
            "scheduler_running": self._running
        }