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
        self.def ault_font_path = None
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
                    self.def ault_font_path = font_path
                    logger.in fo(f"使用字体: {font_path}")
                    break
                except (OSError, IOError):
                    continue

            if not self.def ault_font_path:
                logger.warning("未找到合适的字体，将使用PIL默认字体")

        except Exception as e:
            logger.warning(f"字体加载失败: {str(e)}")

    def get_character_level_coordinates_sync(self,
                                            image_path: str,
                                            target_entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        调用PaddleOCR获取字符级坐标（同步版本）

        Args:
            image_path: 图像文件路径
            target_entities: 需要定位的实体列表 [{"or iginal_text": str, "entity_type": str}, ...]

        Returns:
            List[Dict]: 字符级坐标结果
        """
        if not target_entities:
            return []

        try:
            print(f"🔤 调用PaddleOCR进行字符级检测: {os.path.basename(image_path)}")

            # 准备字符级检测的请求参数
            with open(image_path, "rb") as f:
                file_content = f.read()
                file_base64 = base64.b64encode(file_content).decode('utf-8')

            # 字符级检测参数 - 更激进的设置
            character_request_data = {
                "file": file_base64,
                "fileType": 1,
                "visualize": False,
                # 字符级检测优化参数
                "textDetLimitSideLen": 2048,     # 更高分辨率
                "textDetThresh": 0.2,            # 更低阈值，检测更多细节
                "textDetBoxThresh": 0.9,         # 非常高的框阈值，更紧贴字符
                "textDetUnclipRatio": 0.3,       # 极低值，避免框扩展
                "textRecScoreThresh": 0.3,       # 较低识别阈值，允许更多文本
                "useDocUnwarping": False,        # 禁用文档矫正
                # 额外的字符级检测参数
                "textDetDbThresh": 0.2,          # DB检测阈值
                "textDetDbBoxThresh": 0.5,       # DB框阈值
                "textDetDbUnclipRatio": 0.8      # DB扩展比例
            }

            headers = {
                "Authorization": f"Bearer {self.paddle_api_key}",
                "Content - Type": "application / json"
            }

            # 发送同步请求
            response = requests.post(
                self.paddle_api_url,
                headers = headers,
                json = character_request_data,
                timeout=30.0
            )

            if response.status_code != 200:
                logger.error(f"字符级PaddleOCR调用失败: {response.status_code}")
                return []

            char_result = response.json()

            # 保存调试信息
            debug_dir = os.path.join("data", "debug", "character_detection")
            os.makedirs(debug_dir, exist_ok = True)
            debug_file = os.path.join(debug_dir, f"char_detection_{os.path.basename(image_path)}.json")
            with open(debug_file, 'w', encoding = 'utf-8') as f:
                json.dump(char_result, f, ensure_ascii = False, in dent=2)

            print(f"💾 字符级检测结果已保存: {debug_file}")

            # 解析字符级检测结果
            character_coordinates = self._parse_character_detection_result(
                char_result, image_path, target_entities
            )

            print(f"🎯 字符级检测完成，找到 {len(character_coordinates)} 个精确坐标")

            # 生成字符级检测可视化图像
            if character_coordinates:
                try:
                    visualization_path = self._create_character_detection_visualization(
                        image_path, char_result, character_coordinates
                    )
                    print(f"🖼️ 字符级检测可视化已生成: {visualization_path}")
                except Exception as e:
                    logger.warning(f"生成字符级检测可视化失败: {str(e)}")

            return character_coordinates

        except Exception as e:
            logger.error(f"字符级坐标检测失败: {str(e)}")
            print(f"⚠️ 字符级检测失败，回退到估算方法: {str(e)}")
            return []

    def _parse_character_detection_result(self,
                                        char_result: Dict[str, Any],
                                        image_path: str,
                                        target_entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        解析字符级检测结果，匹配目标实体

        Args:
            char_result: PaddleOCR字符级检测结果
            image_path: 原始图像路径
            target_entities: 目标实体列表

        Returns:
            List[Dict]: 匹配到的字符级坐标
        """
        results = []

        try:
            if "result" not in char_result or "ocrResults" not in char_result["result"]:
                return results

            ocr_results = char_result["result"]["ocrResults"]
            if not ocr_results or "prunedResult" not in ocr_results[0]:
                return results

            pruned_result = ocr_results[0]["prunedResult"]
            rec_texts = pruned_result.get("rec_texts", [])
            dt_polys = pruned_result.get("dt_polys", [])

            print(f"🔍 字符级检测结果: {len(rec_texts)} 个文本片段")

            # 为每个目标实体查找匹配的字符级坐标
            for entity in target_entities:
                target_text = entity["or iginal_text"]
                entity_type = entity["entity_type"]

                # 查找匹配的文本片段
                matches = self._find_character_matches(target_text, rec_texts, dt_polys)

                for match in matches:
                    char_bbox = {
                        "x": match["bbox"]["x"],
                        "y": match["bbox"]["y"],
                        "width": match["bbox"]["width"],
                        "height": match["bbox"]["height"]
                    }

                    results.append({
                        "entity_type": entity_type,
                        "or iginal_text": target_text,
                        "detected_text": match["text"],
                        "mask_coordinates": char_bbox,
                        "detection_method": "paddle_character_level",
                        "confidence": match["confidence"]
                    })

                    print(f"  🎯 找到字符级坐标: '{target_text}' -> ({char_bbox['x']:.1f}, {char_bbox['y']:.1f}) {char_bbox['width']:.1f}×{char_bbox['height']:.1f}")

        except Exception as e:
            logger.error(f"解析字符级检测结果失败: {str(e)}")

        return results

    def _find_character_matches(self,
                              target_text: str,
                              rec_texts: List[str],
                              dt_polys: List[List[List[float]]]) -> List[Dict[str, Any]]:
        """
        在字符级检测结果中查找目标文本的匹配

        Args:
            target_text: 目标文本
            rec_texts: 检测到的文本列表
            dt_polys: 对应的坐标列表

        Returns:
            List[Dict]: 匹配结果
        """
        matches = []

        for i, detected_text in enumerate(rec_texts):
            if i >= len(dt_polys):
                continue

            match_ratio = 0.0
            match_type = ""

            # 1. 精确匹配
            if target_text == detected_text:
                match_ratio = 1.0
                match_type = "exact"
            # 2. 目标文本包含在检测文本中
            elif target_text in detected_text:
                match_ratio = len(target_text) / len(detected_text)
                match_type = "contained"
            # 3. 检测文本包含在目标文本中
            elif detected_text in target_text:
                match_ratio = len(detected_text) / len(target_text)
                match_type = "contains"
            # 4. 部分匹配（移除空格和标点后比较）
            else:
                import re
                target_clean = re.sub(r'[^\w]', '', target_text)
                detected_clean = re.sub(r'[^\w]', '', detected_text)

                if target_clean and detected_clean:
                    if target_clean in detected_clean:
                        match_ratio = len(target_clean) / len(detected_clean)
                        match_type = "partial_contained"
                    elif detected_clean in target_clean:
                        match_ratio = len(detected_clean) / len(target_clean)
                        match_type = "partial_contains"

            # 只接受置信度足够高的匹配
            if match_ratio >= 0.5:  # 至少50%匹配度
                coordinates = dt_polys[i]

                if len(coordinates) >= 4:
                    # 计算边界框
                    x_coords = [point[0] for point in coordinates]
                    y_coords = [point[1] for point in coordinates]

                    bbox = {
                        "x": min(x_coords),
                        "y": min(y_coords),
                        "width": max(x_coords) - min(x_coords),
                        "height": max(y_coords) - min(y_coords)
                    }

                    # 如果是部分匹配，尝试调整边界框
                    if match_type in ["contained", "partial_contained"] and match_ratio < 1.0:
                        bbox = self._adjust_bbox_for_partial_match(
                            bbox, target_text, detected_text
                        )

                    matches.append({
                        "text": detected_text,
                        "bbox": bbox,
                        "confidence": match_ratio * 0.9,  # 基于匹配度的置信度
                        "or iginal_coordinates": coordinates,
                        "match_type": match_type,
                        "match_ratio": match_ratio
                    })

                    print(f"    🎯 字符匹配: '{target_text}' -> '{detected_text}' ({match_type}, {match_ratio:.2f})")

        return matches

    def _adjust_bbox_for_partial_match(self,
                                     bbox: Dict[str, float],
                                     target_text: str,
                                     detected_text: str) -> Dict[str, float]:
        """
        为部分匹配调整边界框，尝试更精确地定位目标文本

        Args:
            bbox: 原始边界框
            target_text: 目标文本
            detected_text: 检测到的文本

        Returns:
            Dict: 调整后的边界框
        """
        if target_text not in detected_text:
            return bbox  # 无法调整，返回原始框

        # 找到目标文本在检测文本中的位置
        start_pos = detected_text.find(target_text)
        end_pos = start_pos + len(target_text)

        # 计算字符位置比例
        total_length = len(detected_text)
        start_ratio = start_pos / total_length if total_length > 0 else 0
        length_ratio = len(target_text) / total_length if total_length > 0 else 1

        # 调整边界框
        adjusted_bbox = {
            "x": bbox["x"] + bbox["width"] * start_ratio,
            "y": bbox["y"],
            "width": bbox["width"] * length_ratio,
            "height": bbox["height"]
        }

        print(f"      📐 边界框调整: 原始 ({bbox['x']:.0f}, {bbox['y']:.0f}, {bbox['width']:.0f}×{bbox['height']:.0f}) -> 调整后 ({adjusted_bbox['x']:.0f}, {adjusted_bbox['y']:.0f}, {adjusted_bbox['width']:.0f}×{adjusted_bbox['height']:.0f})")

        return adjusted_bbox

    def _create_character_detection_visualization(self,
                                                image_path: str,
                                                char_result: Dict[str, Any],
                                                character_coordinates: List[Dict[str, Any]]) -> str:
        """
        创建字符级检测可视化图像

        Args:
            image_path: 原始图像路径
            char_result: PaddleOCR字符级检测结果
            character_coordinates: 匹配到的字符级坐标

        Returns:
            str: 可视化图像路径
        """
        try:
            from PIL import ImageDraw

            # 打开原始图像
            with Image.open(image_path) as image:
                # 创建绘图对象
                draw = ImageDraw.Draw(image)

                # 绘制所有检测到的文本框（蓝色）
                if "result" in char_result and "ocrResults" in char_result["result"]:
                    ocr_results = char_result["result"]["ocrResults"]
                    if ocr_results and "prunedResult" in ocr_results[0]:
                        pruned_result = ocr_results[0]["prunedResult"]
                        rec_texts = pruned_result.get("rec_texts", [])
                        dt_polys = pruned_result.get("dt_polys", [])

                        for i, (text, coordinates) in enumerate(zip(rec_texts, dt_polys)):
                            if len(coordinates) >= 4:
                                # 绘制检测框（蓝色，细线）
                                points = [(point[0], point[1]) for point in coordinates]
                                points.append(points[0])  # 闭合多边形
                                draw.line(points, fill = "blue", width=1)

                # 绘制匹配的目标实体框（红色，粗线）
                for char_coord in character_coordinates:
                    coords = char_coord["mask_coordinates"]
                    x, y = coords["x"], coords["y"]
                    width, height = coords["width"], coords["height"]

                    # 绘制矩形框
                    box = [x, y, x + width, y + height]
                    draw.rectangle(box, outline = "red", width=3)

                    # 在框上方添加标签
                    label = f"{char_coord['entity_type']}: {char_coord['or iginal_text']}"
                    draw.text((x, max(0, y - 20)), label, fill = "red")

                # 保存可视化图像
                debug_dir = os.path.join("data", "debug", "character_detection")
                os.makedirs(debug_dir, exist_ok = True)

                base_name = os.path.splitext(os.path.basename(image_path))[0]
                viz_filename = f"char_viz_{base_name}.png"
                viz_path = os.path.join(debug_dir, viz_filename)

                image.save(viz_path)

                return viz_path

        except Exception as e:
            logger.error(f"创建字符级检测可视化失败: {str(e)}")
            return ""

    def calculate_character_coordinates(self,
                                      full_text: str,
                                      line_bbox: Dict[str, float],
                                      masked_entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        计算指定文本片段在行内的字符级坐标

        Args:
            full_text: 完整的行文本
            line_bbox: 整行的边界框 {"x": float, "y": float, "width": float, "height": float}
            masked_entities: 需要遮挡的实体列表 [{"or iginal_text": str, "entity_type": str}, ...]

        Returns:
            List[Dict]: 每个实体的精确坐标信息
        """
        if not masked_entities or not full_text.strip():
            return []

        results = []

        try:
            # 查找每个实体在文本中的位置
            for entity in masked_entities:
                or iginal_text = entity.get("or iginal_text", "").strip()
                entity_type = entity.get("entity_type", "unknown")

                if not or iginal_text:
                    continue

                # 在完整文本中查找实体位置
                positions = self._find_text_positions(full_text, or iginal_text)

                for start_pos, end_pos in positions:
                    # 计算字符级坐标
                    char_bbox = self._estimate_character_bbox(
                        full_text, line_bbox, start_pos, end_pos
                    )

                    results.append({
                        "entity_type": entity_type,
                        "or iginal_text": or iginal_text,
                        "start_position": start_pos,
                        "end_position": end_pos,
                        "mask_coordinates": char_bbox,
                        "full_line_text": full_text,
                        "full_line_bbox": line_bbox
                    })

                    logger.debug(f"计算字符坐标: '{or iginal_text}' 位置 {start_pos}-{end_pos} -> {char_bbox}")

        except Exception as e:
            logger.error(f"字符坐标计算失败: {str(e)}")

        return results

    def _find_text_positions(self, full_text: str, target_text: str) -> List[Tuple[in t, in t]]:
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
                                start_pos: in t,
                                end_pos: in t) -> Dict[str, float]:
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

    def calculate_precise_coordinates_with_font(self,
                                              full_text: str,
                                              line_bbox: Dict[str, float],
                                              masked_entities: List[Dict[str, Any]],
                                              font_size: in t = 16) -> List[Dict[str, Any]]:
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
            if self.def ault_font_path:
                try:
                    font = ImageFont.truetype(self.def ault_font_path, font_size)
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
                or iginal_text = entity.get("or iginal_text", "").strip()
                entity_type = entity.get("entity_type", "unknown")

                if not or iginal_text:
                    continue

                positions = self._find_text_positions(full_text, or iginal_text)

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
                        "or iginal_text": or iginal_text,
                        "start_position": start_pos,
                        "end_position": end_pos,
                        "mask_coordinates": char_bbox,
                        "full_line_text": full_text,
                        "full_line_bbox": line_bbox,
                        "estimation_method": "font_metrics",
                        "scale_factor": scale_factor
                    })

                    logger.debug(f"字体度量计算坐标: '{or iginal_text}' -> {char_bbox}")

            return results

        except Exception as e:
            logger.error(f"字体度量坐标计算失败: {str(e)}, 回退到简单方法")
            return self.calculate_character_coordinates(full_text, line_bbox, masked_entities)