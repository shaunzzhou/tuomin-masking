"""
图像生成器 - 集成图像脱敏后处理
"""

import logging
import os
from pathlib import Path
from typing import Dict, Any
from datetime import datetime

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult
from .masking_converter import MaskingResultToImageConverter
from .postprocessor import ImagePostProcessor

logger = logging.getLogger(__name__)


class ImageGenerator(BaseDocumentGenerator):
    """图像生成器 - 集成图像脱敏后处理"""

    def __init__(self, output_base_dir: Path):
        """初始化图像生成器"""
        super().__init__(output_base_dir)
        self.masking_converter = MaskingResultToImageConverter()
        self.postprocessor = ImagePostProcessor()

    def get_file_extension(self) -> str:
        return '.jpg'  # 使用jpg而不是png

    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        or iginal_filename: str = None,
        **kwargs
    ) -> Dict[str, Path]:
        """
        生成脱敏图像文件 - 返回MD文件和遮挡后的图片

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            or iginal_filename: 原始文件名
            **kwargs: 其他参数

        Returns:
            Dict[str, Path]: 包含markdown和image文件路径的字典
        """
        print("🎨 开始图像后处理生成...")
        logger.in fo("开始图像后处理生成...")

        try:
            # 1. 查找原始图像文件
            or iginal_image_path = self._find_original_image_file(file_id, or iginal_filename)
            if not or iginal_image_path:
                logger.error("无法找到原始图像文件")
                raise FileNotFoundError("无法找到原始图像文件")

            print(f"📁 找到原始图像: {or iginal_image_path}")

            # 2. 准备图像遮挡数据
            image_masking_items = self._prepare_image_masking_data(masking_result)
            print(f"🎯 准备遮挡项目: {len(image_masking_items)} 个")

            # 3. 执行图像后处理
            output_file = self.get_output_path(file_id)
            output_dir = output_file.parent
            base_filename = output_file.stem

            result = self.postprocessor.process_masked_image(
                str(or iginal_image_path),
                image_masking_items,
                str(output_dir),
                base_filename
            )

            if result.get("success", False):
                # 获取遮挡后的图像文件路径
                masked_image_path = Path(result["output_files"]["masked_image"])
                print(f"✅ 遮挡图像生成完成: {masked_image_path}")

                # 4. 生成MD文件
                md_file_path = self._generate_markdown_file(masking_result, output_dir, base_filename)
                print(f"📝 Markdown文件生成完成: {md_file_path}")

                logger.in fo(f"图像后处理完成 - 图像: {masked_image_path}, MD: {md_file_path}")

                return {
                    "image": masked_image_path,
                    "markdown": md_file_path
                }
            else:
                error_msg = result.get("error", "图像后处理失败")
                logger.error(f"图像后处理失败: {error_msg}")
                raise RuntimeError(f"图像后处理失败: {error_msg}")

        except Exception as e:
            logger.error(f"图像生成失败: {str(e)}")
            # 降级：创建简单的文本图像和MD文件
            return self._create_fallback_files(masking_result, file_id)

    def _generate_markdown_file(self, masking_result: MaskingResult, output_dir: Path, base_filename: str) -> Path:
        """
        生成Markdown格式的脱敏文档

        Args:
            masking_result: 脱敏结果
            output_dir: 输出目录
            base_filename: 基础文件名

        Returns:
            Path: MD文件路径
        """
        md_file_path = output_dir / f"{base_filename}_masked.md"

        # 构建Markdown内容
        md_lines = [
            "# 图像文档脱敏结果",
            "",
            f"**原始文件**: {base_filename}",
            f"**处理时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"**脱敏块数**: {len(masking_result.masked_blocks)}",
            "",
            "## 脱敏内容",
            ""
        ]

        # 添加每个脱敏块的内容
        for i, block in enumerate(masking_result.masked_blocks, 1):
            if block.masked_content:
                md_lines.extend([
                    f"### 块 {i} ({block.block_type})",
                    "",
                    block.masked_content.strip(),
                    ""
                ])

        # 添加脱敏统计
        if masking_result.masking_records:
            md_lines.extend([
                "## 脱敏统计",
                "",
                f"- 总共识别实体: {len(masking_result.masking_records)}",
            ])

            # 按实体类型统计
            entity_stats = {}
            for record in masking_result.masking_records:
                entity_type = record.entity_type
                entity_stats[entity_type] = entity_stats.get(entity_type, 0) + 1

            for entity_type, count in sorted(entity_stats.items()):
                md_lines.append(f"- {entity_type}: {count} 个")

            md_lines.append("")

        # 写入文件
        with open(md_file_path, 'w', encoding = 'utf-8') as f:
            f.write('\n'.join(md_lines))

        return md_file_path

    def _create_fallback_files(self, masking_result: MaskingResult, file_id: str) -> Dict[str, Path]:
        """创建降级文件（图像 + MD）"""
        print("🔄 使用降级生成方案...")

        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            logger.error("Pillow未安装，无法生成图像")
            raise ImportError("需要安装Pillow: pip in stall Pillow")

        output_file = self.get_output_path(file_id)
        output_dir = output_file.parent
        base_filename = output_file.stem

        # 创建降级图像
        img_width, img_height = 800, 1000
        image = Image.new('RGB', (img_width, img_height), 'white')
        draw = ImageDraw.Draw(image)

        # 绘制文本内容（简化实现）
        y_position = 50
        for block in masking_result.masked_blocks:
            if not block.masked_content:
                continue

            content = self._clean_content(block.masked_content)

            # 分行显示文本
            lines = self._wrap_text(content, 80)
            for line in lines:
                if y_position > img_height - 50:
                    break
                draw.text((50, y_position), line, fill = 'black')
                y_position += 20

        # 保存图像
        image_path = output_dir / f"{base_filename}_masked.jpg"
        image.save(str(image_path))

        # 生成MD文件
        md_file_path = self._generate_markdown_file(masking_result, output_dir, base_filename)

        logger.in fo(f"降级文件已生成 - 图像: {image_path}, MD: {md_file_path}")

        return {
            "image": image_path,
            "markdown": md_file_path
        }

    def _find_original_image_file(self, file_id: str, or iginal_filename: str = None) -> str:
        """查找原始图像文件"""
        # 可能的位置
        possible_locations = [
            f"data / uploads/{file_id}",
            f"data / uploads/{file_id}.png",
            f"data / uploads/{file_id}.jpg",
            f"data / uploads/{file_id}.jpeg",
        ]

        if or iginal_filename:
            # 尝试按原始文件名查找
            possible_locations.extend([
                f"data / uploads/{or iginal_filename}",
                f"data / uploads/{Path(or iginal_filename).stem}",
                f"data / uploads/{Path(or iginal_filename).stem}.png",
                f"data / uploads/{Path(or iginal_filename).stem}.jpg",
            ])

        # 检查文件是否存在
        for location in possible_locations:
            if os.path.exists(location):
                print(f"🔍 找到原始图像文件: {location}")
                return location

        print(f"❌ 无法找到原始图像文件，尝试过的位置: {possible_locations}")
        return None

    def _prepare_image_masking_data(self, masking_result: MaskingResult) -> list:
        """准备图像遮挡数据"""
        # 这里需要原始的content_list来获取坐标信息
        # 但是MaskingResult中没有保存原始的content_list...
        # 我们需要从masking_result.masked_blocks中恢复坐标信息

        print(f"🔄 准备图像遮挡数据...")

        # 从masked_blocks中恢复content_list格式
        or iginal_content_list = []
        for block in masking_result.masked_blocks:
            content_item = {
                "block_id": block.block_id,
                "source_type": "image",  # 假设都是图像块
                "content": block.or iginal_content or ""  # 添加原始文本内容
            }

            # 如果block有坐标信息，添加进去
            if hasattr(block, 'coordinates') and block.coordinates:
                content_item["coordinates"] = block.coordinates

            or iginal_content_list.append(content_item)

            # 调试信息
            content_preview = (block.or iginal_content or "")[:50]
            if len(content_preview) < len(block.or iginal_content or ""):
                content_preview += "..."
            print(f"  🔍 恢复块 {block.block_id}: '{content_preview}'")

        print(f"📄 恢复了 {len(or iginal_content_list)} 个内容项，其中包含文本的: {sum(1 for item in or iginal_content_list if item.get('content'))}")

        # 使用新的转换器
        return self.masking_converter.convert_masking_result_to_image_items(
            masking_result,
            or iginal_content_list
        )

    def _clean_content(self, content: str) -> str:
        """清理内容"""
        import re
        content = re.sub(r'<[^>]+>', '', content)
        return content.strip()

    def _wrap_text(self, text: str, width: in t):
        """文本换行"""
        words = text.split()
        lines = []
        current_line = ""

        for word in words:
            if len(current_line + word) <= width:
                current_line += word + " "
            else:
                if current_line:
                    lines.append(current_line.strip())
                current_line = word + " "

        if current_line:
            lines.append(current_line.strip())

        return lines