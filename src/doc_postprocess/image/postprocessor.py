"""
图像脱敏后处理模块
根据坐标信息在原图上生成各种样式的遮挡
"""

import os
import logging
from typing import List, Dict, Any, Tuple, Optional
from pathlib import Path
from PIL import Image, ImageFilter
import numpy as np

from .character_mapper import CharacterCoordinateMapper

logger = logging.getLogger(__name__)


class ImageMaskGenerator:
    """图像遮挡生成器"""

    def __init__(self):
        """初始化遮挡生成器"""
        self.supported_formats = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp'}
        self.default_blur_radius = 15

        # 初始化字符级坐标映射器，传递PaddleOCR配置
        paddle_api_url = os.getenv("PADDLE_OCR_API_URL", "http://localhost:8866/predict / ocr_system")
        paddle_api_key = os.getenv("PADDLE_OCR_API_KEY", "")
        self.character_mapper = CharacterCoordinateMapper(paddle_api_url, paddle_api_key)

    def apply_masks_to_image(self,
                           image_path: str,
                           mask_items: List[Dict[str, Any]],
                           output_path: str,
                           mask_style: str = "blur",
                           enable_character_level: bool = True) -> Dict[str, Any]:
        """
        在图像上应用遮挡

        Args:
            image_path: 原始图像路径
            mask_items: 遮挡项目列表（来自ImageToMaskingConverter）
            output_path: 输出图像路径
            mask_style: 默认遮挡样式
            enable_character_level: 是否启用字符级精确遮挡

        Returns:
            Dict: 处理结果
        """
        try:
            # 验证输入
            if not os.path.exists(image_path):
                raise FileNotFoundError(f"图像文件不存在: {image_path}")

            if not mask_items:
                logger.warning("没有遮挡项目，复制原图")
                return self._copy_original_image(image_path, output_path)

            # 打开原始图像
            with Image.open(image_path) as image:
                # 转换为RGB模式（确保兼容性）
                if image.mode != 'RGB':
                    image = image.convert('RGB')

                print(f"🖼️ 处理图像: {os.path.basename(image_path)}")
                print(f"📐 图像尺寸: {image.size[0]}×{image.size[1]}")
                print(f"🎨 遮挡项目: {len(mask_items)} 个")
                print(f"🔤 字符级遮挡: {'启用' if enable_character_level else '禁用'}")

                # 根据设置选择遮挡方式
                if enable_character_level:
                    masked_image = self._apply_character_level_masks(image, mask_items, mask_style)
                else:
                    masked_image = self._apply_masks(image, mask_items, mask_style)

                # 确保输出目录存在
                output_dir = os.path.dirname(output_path)
                os.makedirs(output_dir, exist_ok = True)

                # 保存结果
                masked_image.save(output_path, quality=95)

                return {
                    "success": True,
                    "output_path": output_path,
                    "original_size": image.size,
                    "masks_applied": len(mask_items),
                    "mask_style": mask_style
                }

        except Exception as e:
            logger.error(f"图像遮挡处理失败: {str(e)}")
            return {
                "success": False,
                "error": str(e),
                "masks_applied": 0
            }

    def _apply_character_level_masks(self,
                                   image: Image.Image,
                                   mask_items: List[Dict[str, Any]],
                                   default_style: str) -> Image.Image:
        """
        应用字符级精确遮挡 - 使用基于文本长度的估算方法

        Args:
            image: 原始图像
            mask_items: 遮挡项目列表
            default_style: 默认遮挡样式

        Returns:
            Image.Image: 遮挡后的图像
        """
        result_image = image.copy()

        print(f"🔤 执行字符级遮挡: {len(mask_items)} 个项目")

        # 按行分组遮挡项目
        line_groups = self._group_masks_by_line(mask_items)

        for line_bbox, items in line_groups.items():
            print(f"📏 处理行: {len(items)} 个实体")

            # 获取完整行文本
            full_line_text = ""
            for item in items:
                if item.get("full_line_text"):
                    full_line_text = item["full_line_text"]
                    break

            if not full_line_text:
                print("⚠️ 缺少完整行文本，回退到行级遮挡")
                # 回退到行级遮挡
                for item in items:
                    coords = item.get('mask_coordinates', {})
                    if coords:
                        x, y = coords.get('x', 0), coords.get('y', 0)
                        width, height = coords.get('width', 0), coords.get('height', 0)
                        result_image = self._apply_single_mask(
                            result_image, x, y, width, height, default_style
                        )
                continue

            # 构建行边界框
            x, y, width, height = line_bbox
            line_bbox_dict = {
                "x": float(x),
                "y": float(y),
                "width": float(width),
                "height": float(height)
            }

            # 准备需要遮挡的实体列表
            masked_entities = []
            for item in items:
                masked_entities.append({
                    "original_text": item.get("original_text", ""),
                    "entity_type": item.get("entity_type", "unknown")
                })

            # 使用字体度量计算精确坐标
            character_coordinates = self.character_mapper.calculate_precise_coordinates_with_font(
                full_line_text, line_bbox_dict, masked_entities
            )

            if character_coordinates:
                print(f"🎯 使用字体度量计算字符级坐标: {len(character_coordinates)} 个")

                # 应用字符级遮挡
                for char_coord in character_coordinates:
                    coords = char_coord["mask_coordinates"]
                    x, y = coords["x"], coords["y"]
                    width, height = coords["width"], coords["height"]

                    result_image = self._apply_single_mask(
                        result_image, x, y, width, height, default_style
                    )

                    print(f"    🎯 精确遮挡 '{char_coord['original_text']}' 在 ({x:.0f}, {y:.0f}) 尺寸 {width:.0f}×{height:.0f}")

            else:
                print("⚠️ 字符级坐标计算失败，回退到行级遮挡")
                # 回退到行级遮挡
                for item in items:
                    coords = item.get('mask_coordinates', {})
                    if coords:
                        x, y = coords.get('x', 0), coords.get('y', 0)
                        width, height = coords.get('width', 0), coords.get('height', 0)
                        result_image = self._apply_single_mask(
                            result_image, x, y, width, height, default_style
                        )

        return result_image

    def _save_temp_image(self, image: Image.Image) -> str:
        """保存临时图像文件用于PaddleOCR处理"""
        import tempfile
        import uuid

        temp_dir = os.path.join("data", "temp")
        os.makedirs(temp_dir, exist_ok = True)

        temp_filename = f"temp_char_detection_{uuid.uuid4().hex[:8]}.png"
        temp_path = os.path.join(temp_dir, temp_filename)

        image.save(temp_path)
        return temp_path

    def _apply_fallback_line_masking(self,
                                   image: Image.Image,
                                   mask_items: List[Dict[str, Any]],
                                   default_style: str) -> Image.Image:
        """回退到行级遮挡的方法"""
        result_image = image.copy()

        print("🔄 执行行级遮挡（回退方案）")

        for item in mask_items:
            coords = item.get('mask_coordinates', {})
            if coords:
                x, y = coords.get('x', 0), coords.get('y', 0)
                width, height = coords.get('width', 0), coords.get('height', 0)
                result_image = self._apply_single_mask(
                    result_image, x, y, width, height, default_style
                )

                print(f"  🎨 行级遮挡 '{item.get('original_text', '')}' 在 ({x:.0f}, {y:.0f}) 尺寸 {width:.0f}×{height:.0f}")

        return result_image

    def _group_masks_by_line(self, mask_items: List[Dict[str, Any]]) -> Dict[Tuple[int, int, int, int], List[Dict]]:
        """
        按行分组遮挡项目（具有相似y坐标的项目归为一行）

        Returns:
            Dict: {(x, y, width, height): [mask_items]}，key是行的边界框
        """
        line_groups = {}
        line_tolerance = 10  # y坐标容差

        for item in mask_items:
            coords = item.get('mask_coordinates', {})
            if not coords:
                continue

            x = int(round(coords.get('x', 0)))
            y = int(round(coords.get('y', 0)))
            width = int(round(coords.get('width', 0)))
            height = int(round(coords.get('height', 0)))

            # 查找是否已有相近的行
            found_line = None
            for line_bbox in line_groups.keys():
                if abs(line_bbox[1] - y) <= line_tolerance:  # y坐标相近
                    found_line = line_bbox
                    break

            if found_line:
                # 添加到现有行
                line_groups[found_line].append(item)
            else:
                # 创建新行（使用当前项目的坐标作为行坐标）
                line_bbox = (x, y, width, height)
                line_groups[line_bbox] = [item]

        return line_groups

    def _apply_masks(self, image: Image.Image, mask_items: List[Dict[str, Any]],
                    default_style: str) -> Image.Image:
        """在图像上应用所有遮挡"""

        # 创建图像副本
        result_image = image.copy()

        # 按坐标分组遮挡项目（避免重复处理相同区域）
        grouped_masks = self._group_masks_by_coordinates(mask_items)

        print(f"📋 遮挡区域分组: {len(grouped_masks)} 个区域")

        for i, (coords, items) in enumerate(grouped_masks.items()):
            x, y, width, height = coords

            # 验证坐标
            if not self._validate_coordinates(x, y, width, height, image.size):
                logger.warning(f"跳过无效坐标: ({x}, {y}, {width}, {height})")
                continue

            # 获取遮挡样式（统一使用blur）
            style = "blur"

            # 应用遮挡
            result_image = self._apply_single_mask(
                result_image, x, y, width, height, style
            )

            # 显示处理进度
            entity_types = list(set(item.get('entity_type', 'unknown') for item in items))
            print(f"  遮挡 {i+1}: {entity_types} 在 ({x:.0f}, {y:.0f}) 尺寸 {width:.0f}×{height:.0f}")

        return result_image

    def _group_masks_by_coordinates(self, mask_items: List[Dict[str, Any]]) -> Dict[Tuple[int, int, int, int], List[Dict]]:
        """按坐标分组遮挡项目"""
        groups = {}

        for item in mask_items:
            coords = item.get('mask_coordinates', {})
            if not coords:
                continue

            # 提取并四舍五入坐标
            x = int(round(coords.get('x', 0)))
            y = int(round(coords.get('y', 0)))
            width = int(round(coords.get('width', 0)))
            height = int(round(coords.get('height', 0)))

            coord_key = (x, y, width, height)

            if coord_key not in groups:
                groups[coord_key] = []
            groups[coord_key].append(item)

        return groups

    def _validate_coordinates(self, x: float, y: float, width: float, height: float,
                            image_size: Tuple[int, int]) -> bool:
        """验证坐标是否有效"""
        img_width, img_height = image_size

        # 检查坐标是否在图像范围内
        if x < 0 or y < 0 or x >= img_width or y >= img_height:
            return False

        # 检查尺寸是否有效
        if width <= 0 or height <= 0:
            return False

        # 检查区域是否超出图像边界
        if x + width > img_width or y + height > img_height:
            # 允许适当的边界调整
            return True

        return True

    def _apply_single_mask(self, image: Image.Image, x: float, y: float,
                          width: float, height: float, style: str) -> Image.Image:
        """应用单个遮挡"""

        # 确保坐标在图像范围内
        img_width, img_height = image.size
        x = max(0, min(x, img_width - 1))
        y = max(0, min(y, img_height - 1))
        width = min(width, img_width - x)
        height = min(height, img_height - y)

        # 统一使用blur遮挡
        return self._apply_blur_mask(image, x, y, width, height)

    def _apply_blur_mask(self, image: Image.Image, x: float, y: float,
                        width: float, height: float) -> Image.Image:
        """应用模糊遮挡"""
        result = image.copy()

        # 提取需要模糊的区域
        box = (int(x), int(y), int(x + width), int(y + height))
        region = result.crop(box)

        # 应用高斯模糊
        blurred_region = region.filter(ImageFilter.GaussianBlur(radius = self.default_blur_radius))

        # 将模糊区域粘贴回原图
        result.paste(blurred_region, box)

        return result

    def _copy_original_image(self, input_path: str, output_path: str) -> Dict[str, Any]:
        """复制原始图像（无遮挡时）"""
        try:
            with Image.open(input_path) as image:
                output_dir = os.path.dirname(output_path)
                os.makedirs(output_dir, exist_ok = True)
                image.save(output_path, quality=95)

            return {
                "success": True,
                "output_path": output_path,
                "original_size": image.size,
                "masks_applied": 0,
                "message": "无敏感信息，复制原图"
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "masks_applied": 0
            }

    def generate_mask_report(self, mask_items: List[Dict[str, Any]],
                           output_path: str) -> str:
        """生成遮挡报告"""

        report_lines = [
            "# 图像脱敏遮挡报告",
            f"生成时间: {os.path.basename(output_path)}",
            f"遮挡项目总数: {len(mask_items)}",
            ""
        ]

        # 按实体类型统计
        entity_stats = {}
        for item in mask_items:
            entity_type = item.get('entity_type', 'unknown')
            entity_stats[entity_type] = entity_stats.get(entity_type, 0) + 1

        report_lines.append("## 实体类型统计")
        for entity_type, count in sorted(entity_stats.items()):
            report_lines.append(f"- {entity_type}: {count} 个")
        report_lines.append("")

        # 详细遮挡信息
        report_lines.append("## 详细遮挡信息")
        for i, item in enumerate(mask_items, 1):
            coords = item.get('mask_coordinates', {})
            report_lines.extend([
                f"### 遮挡 {i}",
                f"- 实体类型: {item.get('entity_type', 'unknown')}",
                f"- 原始文本: {item.get('original_text', '')}",
                f"- 遮挡位置: ({coords.get('x', 0):.0f}, {coords.get('y', 0):.0f})",
                f"- 遮挡尺寸: {coords.get('width', 0):.0f} × {coords.get('height', 0):.0f}",
                f"- 遮挡样式: blur",
                ""
            ])

        return "\n".join(report_lines)


class ImagePostProcessor:
    """图像后处理器 - 整合遮挡生成和文件管理"""

    def __init__(self):
        """初始化后处理器"""
        self.mask_generator = ImageMaskGenerator()

    def process_masked_image(self,
                             source_image_path: str,
                             mask_items: List[Dict[str, Any]],
                             output_dir: str,
                             base_filename: Optional[str] = None,
                             enable_character_level: bool = True) -> Dict[str, Any]:
        """
        处理脱敏图像的完整流程

        Args:
            source_image_path: 原始图像路径
            mask_items: 遮挡项目列表
            output_dir: 输出目录
            base_filename: 基础文件名（可选）

        Returns:
            Dict: 处理结果
        """
        try:
            # 准备输出文件名
            if not base_filename:
                base_filename = Path(source_image_path).stem

            output_files = {
                "masked_image": os.path.join(output_dir, f"{base_filename}_masked.jpg"),
                "mask_report": os.path.join(output_dir, f"{base_filename}_mask_report.md")
            }

            # 确保输出目录存在
            os.makedirs(output_dir, exist_ok = True)

            print(f"🎨 开始图像后处理")
            print(f"📁 输入图像: {os.path.basename(source_image_path)}")
            print(f"📁 输出目录: {output_dir}")

            # 生成脱敏图像
            mask_result = self.mask_generator.apply_masks_to_image(
                source_image_path,
                mask_items,
                output_files["masked_image"],
                enable_character_level=enable_character_level
            )

            if not mask_result.get("success", False):
                return {
                    "success": False,
                    "error": mask_result.get("error", "图像遮挡失败"),
                    "output_files": {}
                }

            # 生成遮挡报告
            report_content = self.mask_generator.generate_mask_report(
                mask_items,
                output_files["masked_image"]
            )

            with open(output_files["mask_report"], 'w', encoding='utf-8') as f:
                f.write(report_content)

            print(f"✅ 图像后处理完成")
            print(f"📄 脱敏图像: {output_files['masked_image']}")
            print(f"📄 遮挡报告: {output_files['mask_report']}")

            return {
                "success": True,
                "output_files": output_files,
                "processing_stats": {
                    "masks_applied": len(mask_items),
                    "original_size": mask_result.get("original_size"),
                    "mask_style": mask_result.get("mask_style", "mixed")
                }
            }

        except Exception as e:
            logger.error(f"图像后处理失败: {str(e)}")
            return {
                "success": False,
                "error": str(e),
                "output_files": {}
            }
