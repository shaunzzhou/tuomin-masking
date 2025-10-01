"""
基础文档生成器抽象类
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Any
from src.core.schemas import MaskingResult


class BaseDocumentGenerator(ABC):
    """文档生成器基类"""

    def __init__(self, output_dir: Path):
        """
        初始化生成器

        Args:
            output_dir: 输出目录
        """
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs
        ) -> Path:
        """
        生成文档

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            original_filename: 原始文件名
            **kwargs: 其他参数

        Returns:
            生成的文件路径
        """
        pass

    @abstractmethod
    def get_file_extension(self) -> str:
        """获取文件扩展名"""
        pass

    def get_output_path(self, file_id: str, suffix: str = None) -> Path:
        """
        生成输出文件路径

        Args:
            file_id: 文件ID
            suffix: 文件后缀（可选）

        Returns:
            输出文件路径
        """
        if suffix:
            filename = f"{file_id}_{suffix}{self.get_file_extension()}"
        else:
            filename = f"{file_id}_masked{self.get_file_extension()}"

        return self.output_dir / filename