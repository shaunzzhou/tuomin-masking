"""
图像生成器 - 集成图像脱敏后处理
"""

import logging
import os
from pathlib import Path
from typing import Dict
from datetime import datetime

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult
from .masking_converter import MaskingResultToImageConverter
from .postprocessor import ImagePostProcessor

logger = logging.getLogger(__name__)


class ImageGenerator(BaseDocumentGenerator):
    """图像生成器 - 集成图像脱敏后处理"""

    def __init__(self, output_base_dir: Path, upload_base_dir: Path):
        """初始化图像生成器"""
        super().__init__(output_base_dir)
        self.masking_converter = MaskingResultToImageConverter()
        self.postprocessor = ImagePostProcessor()
        self.upload_base_dir = Path(upload_base_dir).resolve()

    def get_file_extension(self) -> str:
        return '.jpg'  # 使用jpg而不是png

    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs
        ) -> Dict[str, Path]:
        """
        生成脱敏图像文件 - 返回MD文件和遮挡后的图片

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            original_filename: 原始文件名
            **kwargs: 其他参数

        Returns:
            Dict[str, Path]: 包含markdown和image文件路径的字典
        """
        print("🎨 开始图像后处理生成...")
        logger.info("开始图像后处理生成...")

        try:
            # 1. 查找原始图像文件
            original_image_path = self._find_original_image_file(file_id, original_filename)
            if not original_image_path:
                logger.error("无法找到原始图像文件")
                raise FileNotFoundError("无法找到原始图像文件")

            print(f"📁 找到原始图像: {original_image_path}")

            # 2. 准备图像遮挡数据
            image_masking_items = self._prepare_image_masking_data(masking_result)
            print(f"🎯 准备遮挡项目: {len(image_masking_items)} 个")

            # 3. 执行图像后处理
            output_dir = self.output_dir / file_id  # 每个任务单独目录，避免文件名冲突
            output_dir.mkdir(parents=True, exist_ok=True)
            base_filename = Path(original_filename).stem if original_filename else file_id

            result = self.postprocessor.process_masked_image(
                str(original_image_path),
                image_masking_items,
                str(output_dir),
                base_filename,
            )

            if result.get("success", False):
                # 获取遮挡后的图像文件路径
                masked_image_path = Path(result["output_files"]["masked_image"])
                print(f"✅ 遮挡图像生成完成: {masked_image_path}")

                # 4. 生成MD文件
                md_file_path = self._generate_markdown_file(masking_result, output_dir, base_filename)
                print(f"📝 Markdown文件生成完成: {md_file_path}")

                mask_report = result["output_files"].get("mask_report")
                mask_report_path = Path(mask_report) if mask_report else None

                logger.info(f"图像后处理完成 - 图像: {masked_image_path}, MD: {md_file_path}")

                response = {
                    "image": masked_image_path,
                    "markdown": md_file_path
                }

                if mask_report_path:
                    response["mask_report"] = mask_report_path

                return response
            else:
                error_msg = result.get("error", "图像后处理失败")
                logger.error(f"图像后处理失败: {error_msg}")
                raise RuntimeError(f"图像后处理失败: {error_msg}")

        except Exception as e:
            logger.error(f"图像生成失败: {str(e)}")
            # 降级：创建简单的文本图像和MD文件
            return self._create_fallback_files(masking_result, file_id, original_filename)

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
        with open(md_file_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(md_lines))

        return md_file_path

    def _create_fallback_files(self, masking_result: MaskingResult, file_id: str, original_filename: str | None) -> Dict[str, Path]:
        """创建降级文件（图像 + MD）"""
        print("🔄 使用降级生成方案...")

        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            logger.error("Pillow未安装，无法生成图像")
            raise ImportError("需要安装Pillow: pip in stall Pillow")

        output_dir = self.output_dir / file_id
        output_dir.mkdir(parents=True, exist_ok=True)
        base_filename = Path(original_filename).stem if original_filename else file_id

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

        logger.info(f"降级文件已生成 - 图像: {image_path}, MD: {md_file_path}")

        return {
            "image": image_path,
            "markdown": md_file_path
        }

    def _find_original_image_file(self, file_id: str, original_filename: str = None) -> str:
        """查找原始图像文件"""
        uploads_dir = self.upload_base_dir

        candidate_paths: list[Path] = []

        def add_candidate(path: Path) -> None:
            if path and path not in candidate_paths:
                candidate_paths.append(path)

        # 先尝试直接通过file_id匹配
        add_candidate(uploads_dir / file_id)
        for ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
            add_candidate(uploads_dir / f"{file_id}{ext}")

        # 如果FileManager保存了带扩展名的UUID文件，glob可以直接找到
        for match in uploads_dir.glob(f"{file_id}.*"):
            add_candidate(match)

        if original_filename:
            original_name = Path(original_filename).name
            stem = Path(original_name).stem
            add_candidate(uploads_dir / original_name)
            add_candidate(uploads_dir / stem)
            for ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
                add_candidate(uploads_dir / f"{stem}{ext}")

            for match in uploads_dir.glob(f"{stem}.*"):
                add_candidate(match)

        for candidate in candidate_paths:
            if candidate.exists():
                print(f"🔍 找到原始图像文件: {candidate}")
                return str(candidate)

        print("❌ 无法找到原始图像文件，尝试过的位置:")
        for candidate in candidate_paths:
            print(f"  - {candidate}")
        print(f"📂 上传目录: {uploads_dir}")
        return None

    def _prepare_image_masking_data(self, masking_result: MaskingResult) -> list:
        """准备图像遮挡数据（从 mask_regions 直接提取）"""
        print(f"🔄 准备图像遮挡数据...")

        image_masking_items = []
        
        for block in masking_result.masked_blocks:
            # 检查是否有 mask_regions（新架构）
            if block.mask_regions:
                for region in block.mask_regions:
                    if region.get("type") != "text":
                        continue  # 只处理文本类型的遮挡
                    
                    # 从 mask_regions 提取遮挡信息
                    bboxes = region.get("bboxes", [])
                    if not bboxes:
                        continue
                    
                    # 对于纯图片，每个 bbox 就是一个遮挡区域
                    for bbox in bboxes:
                        if len(bbox) != 4:
                            continue
                        
                        x0, y0, x1, y1 = bbox
                        masking_item = {
                            "entity_id": f"{block.block_id}_{region.get('original', '')}",
                            "entity_type": "text",  # 从 mask_regions 无法获取具体类型
                            "original_text": region.get("original", ""),
                            "masked_text": region.get("replacement", ""),
                            "mask_coordinates": {
                                "x": x0,
                                "y": y0,
                                "width": x1 - x0,
                                "height": y1 - y0,
                            },
                            "full_line_text": block.original_content or "",
                            "text_position": {"start": 0, "end": len(block.original_content or "")},
                            "confidence": 1.0,
                            "block_id": block.block_id,
                            "mask_style": "blur",
                            "use_precise_coordinates": True  # 标记：直接使用这些坐标，不要重新计算
                        }
                        image_masking_items.append(masking_item)
                        
                        print(f"  🎯 遮挡 '{region.get('original', '')[:20]}...' at ({x0:.0f}, {y0:.0f})")
            
        print(f"📄 准备了 {len(image_masking_items)} 个遮挡项目")
        return image_masking_items

    def _clean_content(self, content: str) -> str:
        """清理内容"""
        import re
        content = re.sub(r'<[^>]+>', '', content)
        return content.strip()

    def _wrap_text(self, text: str, width: int):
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
