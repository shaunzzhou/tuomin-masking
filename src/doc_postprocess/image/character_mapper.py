"""
字符级坐标映射器
用于将整行文本的坐标细分为单个字符或词语的坐标
"""

import re
import os
import base64
import logging
import json
import requests
from typing import Dict, List, Tuple, Any, Optional
from PIL import Image, ImageFont

logger = logging.getLogger(__name__)


class CharacterCoordinateMapper:
    """字符级坐标映射器"""

    def __init__(self, paddle_api_url: str = None, paddle_api_key: str = None):
        self.default_font_path = None
        self.paddle_api_url = paddle_api_url or os.getenv("PADDLE_OCR_API_URL", "http://localhost:8866/predict / ocr_system")
        self.paddle_api_key = paddle_api_key or os.getenv("PADDLE_OCR_API_KEY", "")
        self._load_default_font()

    def _load_default_font(self):
        """尝试加载默认中文字体"""
        try:
            # 尝试常见的中文字体路径
            font_paths = [
                "/System / Library / Fonts / PingFang.ttc",  # macOS
                "/System / Library / Fonts / Helvetica.ttc",  # macOS fallback
                "/usr / share / fonts / truetype / dejavu / DejaVuSans.ttf",  # Linux
                "C:/Windows / Fonts / simsun.ttc",  # Windows
                "C:/Windows / Fonts / arial.ttf",  # Windows fallback
            ]

            for font_path in font_paths:
                try:
                    ImageFont.truetype(font_path, 16)
                    self.default_font_path = font_path
                    logger.info(f"使用字体: {font_path}")
                    break
                except (OSError, IOError):
                    continue

            if not self.default_font_path:
                logger.warning("未找到合适的字体，将使用PIL默认字体")

        except Exception as e:
            logger.warning(f"字体加载失败: {str(e)}")

    def calculate_character_coordinates(
            self,
            full_text: str,
            line_bbox: Dict[str, float],
            masked_entities: List[Dict[str, Any]]
        ) -> List[Dict[str, Any]]:
        """
        计算指定文本片段在行内的字符级坐标

        Args:
            full_text: 完整的行文本
            line_bbox: 整行的边界框 {"x": float, "y": float, "width": float, "height": float}
            masked_entities: 需要遮挡的实体列表 [{"original_text": str, "entity_type": str}, ...]

        Returns:
            List[Dict]: 每个实体的精确坐标信息
        """
        if not masked_entities or not full_text.strip():
            return []

        results = []

        try:
            # 查找每个实体在文本中的位置
            for entity in masked_entities:
                original_text = entity.get("original_text", "").strip()
                entity_type = entity.get("entity_type", "unknown")

                if not original_text:
                    continue

                # 在完整文本中查找实体位置
                positions = self._find_text_positions(full_text, original_text)

                for start_pos, end_pos in positions:
                    # 计算字符级坐标
                    char_bbox = self._estimate_character_bbox(
                        full_text, line_bbox, start_pos, end_pos
                    )

                    results.append({
                        "entity_type": entity_type,
                        "original_text": original_text,
                        "start_position": start_pos,
                        "end_position": end_pos,
                        "mask_coordinates": char_bbox,
                        "full_line_text": full_text,
                        "full_line_bbox": line_bbox
                    })

                    logger.debug(f"计算字符坐标: '{original_text}' 位置 {start_pos}-{end_pos} -> {char_bbox}")

        except Exception as e:
            logger.error(f"字符坐标计算失败: {str(e)}")

        return results

    def _find_text_positions(self, full_text: str, target_text: str) -> List[Tuple[int, int]]:
        """
        在完整文本中查找目标文本的所有位置

        Args:
            full_text: 完整文本
            target_text: 目标文本

        Returns:
            List[Tuple]: [(start_pos, end_pos), ...]
        """
        positions = []
        start = 0

        while True:
            pos = full_text.find(target_text, start)
            if pos == -1:
                break

            positions.append((pos, pos + len(target_text)))
            start = pos + 1  # 继续查找下一个匹配

        return positions

    def _estimate_character_bbox(self,
                                full_text: str,
                                line_bbox: Dict[str, float],
                                start_pos: int,
                                end_pos: int) -> Dict[str, float]:
        """
        估算字符级边界框坐标

        Args:
            full_text: 完整文本
            line_bbox: 整行边界框
            start_pos: 开始位置
            end_pos: 结束位置

        Returns:
            Dict: 字符级边界框
        """
        text_length = len(full_text)
        if text_length == 0:
            return line_bbox.copy()

        # 估算字符宽度（简单均匀分布）
        estimated_char_width = line_bbox["width"] / text_length

        # 计算字符级坐标
        char_x_start = line_bbox["x"] + start_pos * estimated_char_width
        char_width = (end_pos - start_pos) * estimated_char_width

        # 添加一些边距以确保完全覆盖
        margin = estimated_char_width * 0.1  # 10% 边距

        return {
            "x": max(0, char_x_start - margin),
            "y": line_bbox["y"],
            "width": char_width + 2 * margin,
            "height": line_bbox["height"]
        }

    def calculate_precise_coordinates_with_font(
            self,
            full_text: str,
            line_bbox: Dict[str, float],
            masked_entities: List[Dict[str, Any]],
            font_size: int = 16
        ) -> List[Dict[str, Any]]:
        """
        使用字体度量计算更精确的字符坐标

        Args:
            full_text: 完整的行文本
            line_bbox: 整行的边界框
            masked_entities: 需要遮挡的实体列表
            font_size: 估算字体大小

        Returns:
            List[Dict]: 每个实体的精确坐标信息
        """
        try:
            # 尝试使用字体度量
            font = None
            if self.default_font_path:
                try:
                    font = ImageFont.truetype(self.default_font_path, font_size)
                except Exception:
                    font = ImageFont.load_default()
            else:
                font = ImageFont.load_default()

            # 计算每个字符的宽度
            char_widths = []
            for char in full_text:
                try:
                    if hasattr(font, 'getbbox'):
                        bbox = font.getbbox(char)
                        char_width = bbox[2] - bbox[0]
                    else:
                        char_width = font.getsize(char)[0]
                    char_widths.append(char_width)
                except Exception:
                    # 如果字体度量失败，使用平均宽度
                    avg_width = line_bbox["width"] / len(full_text)
                    char_widths.append(avg_width)

            # 计算缩放因子
            total_estimated_width = sum(char_widths)
            scale_factor = line_bbox["width"] / total_estimated_width if total_estimated_width > 0 else 1.0

            # 计算累积位置
            cumulative_positions = [0]
            for width in char_widths:
                cumulative_positions.append(cumulative_positions[-1] + width * scale_factor)

            # 为每个实体计算精确坐标
            results = []
            for entity in masked_entities:
                original_text = entity.get("original_text", "").strip()
                entity_type = entity.get("entity_type", "unknown")

                if not original_text:
                    continue

                positions = self._find_text_positions(full_text, original_text)

                for start_pos, end_pos in positions:
                    if start_pos >= len(cumulative_positions) or end_pos >= len(cumulative_positions):
                        continue

                    char_x_start = line_bbox["x"] + cumulative_positions[start_pos]
                    char_x_end = line_bbox["x"] + cumulative_positions[end_pos]
                    char_width = char_x_end - char_x_start

                    margin = char_width * 0.05  # 5% 边距

                    char_bbox = {
                        "x": max(0, char_x_start - margin),
                        "y": line_bbox["y"],
                        "width": char_width + 2 * margin,
                        "height": line_bbox["height"]
                    }

                    results.append({
                        "entity_type": entity_type,
                        "original_text": original_text,
                        "start_position": start_pos,
                        "end_position": end_pos,
                        "mask_coordinates": char_bbox,
                        "full_line_text": full_text,
                        "full_line_bbox": line_bbox,
                        "estimation_method": "font_metrics",
                        "scale_factor": scale_factor
                    })

                    logger.debug(f"字体度量计算坐标: '{original_text}' -> {char_bbox}")

            return results

        except Exception as e:
            logger.error(f"字体度量坐标计算失败: {str(e)}, 回退到简单方法")
            return self.calculate_character_coordinates(full_text, line_bbox, masked_entities)