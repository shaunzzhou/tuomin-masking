"""文件生命周期管理模块."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from src.core.metrics import record_cleanup_run, update_active_files

logger = logging.getLogger(__name__)


@dataclass
class FileMetadata:
    file_id: str
    file_path: str
    upload_time: float
    expires_at: float
    status: str
    original_filename: str
    file_size: int


class FileManager:
    """管理上传文件的保存与生命周期."""

    def __init__(self, ttl_minutes: int = 10, cleanup_interval: int = 60):
        self.ttl_seconds = ttl_minutes * 60
        self.cleanup_interval = cleanup_interval
        self.file_metadata: Dict[str, FileMetadata] = {}
        self._cleanup_task: Optional[asyncio.Task] = None
        self._running = False

    async def save_file_with_ttl(self, file_content: bytes, original_filename: str, upload_dir: Path) -> tuple[str, Path]:
        file_id = str(uuid.uuid4())
        upload_dir.mkdir(parents=True, exist_ok=True)

        file_suffix = Path(original_filename).suffix
        saved_filename = f"{file_id}{file_suffix}"
        file_path = upload_dir / saved_filename

        with open(file_path, "wb") as handle:
            handle.write(file_content)

        current_time = datetime.now().timestamp()
        metadata = FileMetadata(
            file_id=file_id,
            file_path=str(file_path),
            upload_time=current_time,
            expires_at=current_time + self.ttl_seconds,
            status="processing",
            original_filename=original_filename,
            file_size=len(file_content),
        )
        self.file_metadata[file_id] = metadata
        update_active_files(len(self.file_metadata))
        logger.info("文件保存成功:%s->%s, TTL:%s秒", original_filename, file_id, self.ttl_seconds)
        return file_id, file_path

    async def update_file_status(self, file_id: str, status: str) -> None:
        if file_id in self.file_metadata:
            self.file_metadata[file_id].status = status
            logger.debug("文件状态更新:%s->%s", file_id, status)

    async def get_file_info(self, file_id: str) -> Optional[Dict[str, Any]]:
        metadata = self.file_metadata.get(file_id)
        if not metadata:
            return None
        current_time = datetime.now().timestamp()
        return {
            "file_id": file_id,
            "original_filename": metadata.original_filename,
            "file_size": metadata.file_size,
            "status": metadata.status,
            "upload_time": datetime.fromtimestamp(metadata.upload_time).isoformat(),
            "expires_at": datetime.fromtimestamp(metadata.expires_at).isoformat(),
            "expires_in_seconds": max(0, int(metadata.expires_at - current_time)),
            "is_expired": current_time > metadata.expires_at,
        }

    async def start_cleanup_scheduler(self) -> None:
        if self._cleanup_task and not self._cleanup_task.done():
            logger.warning("清理任务已经在运行")
            return
        self._running = True
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        logger.info("文件清理调度器启动，清理间隔:%s秒, TTL:%s秒", self.cleanup_interval, self.ttl_seconds)

    async def stop_cleanup_scheduler(self) -> None:
        self._running = False
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            finally:
                self._cleanup_task = None
        logger.info("文件清理调度器已停止")

    async def _cleanup_loop(self) -> None:
        while self._running:
            try:
                await self.cleanup_expired_files()
                await asyncio.sleep(self.cleanup_interval)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                logger.error("清理任务异常:%s", exc)
                await asyncio.sleep(self.cleanup_interval)

    async def cleanup_expired_files(self) -> None:
        sweep_started = time.perf_counter()
        current_time = datetime.now().timestamp()
        expired_files = [fid for fid, meta in self.file_metadata.items() if current_time > meta.expires_at]

        if not expired_files:
            duration = time.perf_counter() - sweep_started
            record_cleanup_run(0, 0, duration)
            update_active_files(len(self.file_metadata))
            return

        logger.info("发现%s个过期文件，开始清理", len(expired_files))
        deleted = failed = 0

        for file_id in expired_files:
            try:
                await self.secure_delete_file(file_id)
                deleted += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                logger.error("清理文件失败%s:%s", file_id, exc)

        duration = time.perf_counter() - sweep_started
        record_cleanup_run(deleted, failed, duration)
        update_active_files(len(self.file_metadata))
        logger.info("清理完成:成功%s个, 失败%s个", deleted, failed)

    async def secure_delete_file(self, file_id: str) -> None:
        metadata = self.file_metadata.get(file_id)
        if not metadata:
            logger.warning("文件ID不存在:%s", file_id)
            return

        file_path = Path(metadata.file_path)
        if not file_path.exists():
            logger.warning("文件不存在，跳过删除:%s", file_path)
            del self.file_metadata[file_id]
            update_active_files(len(self.file_metadata))
            return

        try:
            file_size = file_path.stat().st_size
            if file_size > 0:
                with open(file_path, "r+b") as handle:
                    for _ in range(3):
                        handle.seek(0)
                        handle.write(os.urandom(file_size))
                        handle.flush()
                        os.fsync(handle.fileno())

            file_path.unlink()
            await self._cleanup_related_files(metadata.original_filename, file_id)
            del self.file_metadata[file_id]
            update_active_files(len(self.file_metadata))
            logger.info("文件安全删除成功:%s(%s)", file_id, metadata.original_filename)
        except Exception as exc:  # noqa: BLE001
            logger.error("文件删除失败%s:%s", file_id, exc)
            raise

    async def _cleanup_related_files(self, original_filename: str, file_id: str) -> None:
        try:
            project_root = Path(__file__).parent.parent.parent
            output_dir = project_root / "data" / "outputs"
            if output_dir.exists():
                base_name = Path(original_filename).stem
                patterns = [
                    f"{base_name}_masked.md",
                    f"{base_name}_masking_info.json",
                    f"{base_name}_mask_report.md",
                    f"{base_name}_unmasked.md",
                ]
                for pattern in patterns:
                    candidate = output_dir / pattern
                    if candidate.exists():
                        candidate.unlink()
                        logger.debug("清理相关文件:%s", candidate)

                file_dir = output_dir / file_id
                if file_dir.exists() and file_dir.is_dir():
                    shutil.rmtree(file_dir, ignore_errors=True)
                    logger.debug("清理输出目录:%s", file_dir)
        except Exception as exc:  # noqa: BLE001
            logger.warning("清理相关文件失败:%s", exc)

    async def immediate_cleanup(self, file_id: str) -> None:
        logger.info("立即清理文件:%s", file_id)
        await self.secure_delete_file(file_id)

    def get_cleanup_statistics(self) -> Dict[str, Any]:
        current_time = datetime.now().timestamp()
        total_files = len(self.file_metadata)
        expired_files = sum(1 for meta in self.file_metadata.values() if current_time > meta.expires_at)
        return {
            "total_files": total_files,
            "active_files": total_files - expired_files,
            "expired_files": expired_files,
            "ttl_seconds": self.ttl_seconds,
            "cleanup_interval": self.cleanup_interval,
            "scheduler_running": self._running,
        }
