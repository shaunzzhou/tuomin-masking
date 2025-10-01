"""
Word文档生成器
"""

import logging
from pathlib import Path
from typing import Dict, Any

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)


class WordGenerator(BaseDocumentGenerator):
    """Word文档生成器"""

    def get_file_extension(self) -> str:
        return '.docx'

    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs
        ) -> Path:
        """
        生成Word文档

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            original_filename: 原始文件名
            **kwargs: 其他参数

        Returns:
            生成的Word文件路径
        """
        try:
            from docx import Document
            from docx.shared import Inches
        except ImportError:
            logger.error("python-docx未安装，无法生成Word文档")
            raise ImportError("需要安装python-docx: pip install python-docx")

        output_file = self.get_output_path(file_id)

        # 创建Word文档
        doc = Document()

        # 处理文档块
        for block in masking_result.masked_blocks:
            if not block.masked_content or not block.masked_content.strip():
                continue

            content = self._clean_content(block.masked_content)

            if block.block_type == "heading":
                doc.add_heading(content, level=1)

            elif block.block_type in ["paragraph", "text"]:
                doc.add_paragraph(content)

            else:
                doc.add_paragraph(content)

        # 如果没有内容，添加占位符
        if not doc.paragraphs:
            doc.add_paragraph("文档已完成脱敏处理")

        # 保存文档
        doc.save(str(output_file))

        logger.info(f"Word文档已生成:{output_file}")
        return output_file

    def _clean_content(self, content: str) -> str:
        """清理内容"""
        import re

        # 移除HTML标签
        content = re.sub(r'<[^>]+>', '', content)
        content = content.replace('&amp;', '&')
        content = content.replace('&lt;', '<')
        content = content.replace('&gt;', '>')
        content = content.replace('&quot;', '"')

        return content.strip()