"""
脱敏结果到图像遮挡的转换器
从MaskingResult转换为图像遮挡所需的坐标和实体信息
"""

import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


class MaskingResultToImageConverter:
    """
    脱敏结果到图像遮挡转换器
    负责把DocumentMasker的输出转换为图像遮挡所需的格式
    """

    def __init__(self):
        """初始化转换器"""
        pass

    def convert_masking_result_to_image_items(self, masking_result, original_content_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        将脱敏结果转换为图像遮挡项目列表

        Args:
            masking_result: DocumentMasker的输出结果（MaskingResult对象）
            original_content_list: 原始的content_list（包含坐标信息）

        Returns:
            List[Dict]: 图像后处理需要的遮挡项目列表
        """
        print(f"转换脱敏结果为图像遮挡项目...")

        # 创建block_id到coordinates和完整内容的映射
        block_coordinates = {}
        block_content = {}
        for item in original_content_list:
            if item.get("source_type") == "image" and "coordinates" in item:
                block_id = item["block_id"]
                block_coordinates[block_id] = item["coordinates"]

                # 尝试多个可能的文本字段
                content = item.get("content") or item.get("text") or item.get("text_content") or ""
                block_content[block_id] = content

        print(f"📍找到{len(block_coordinates)}个包含坐标的图像块，其中{sum(1 for c in block_content.values() if c)}个包含文本")

        image_masking_items = []

        # 处理masking_records
        for record in masking_result.masking_records:
            block_id = getattr(record, 'block_id', None)

            # 只处理图像来源的实体
            if block_id and block_id in block_coordinates:
                coordinates = block_coordinates[block_id]
                full_line_text = block_content.get(block_id, "")

                if coordinates and all(key in coordinates for key in ["x", "y", "width", "height"]):
                    masking_item = {
                        "entity_id": record.entity_id,
                        "entity_type": record.entity_type,
                        "original_text": record.original_text,
                        "masked_text": record.masked_text,

                        # 图像遮挡坐标
                        "mask_coordinates": coordinates,

                        # 字符级遮挡所需的完整行文本
                        "full_line_text": full_line_text,

                        # 文本位置信息
                        "text_position": record.text_position or {"start": 0, "end": 0},

                        # 处理信息
                        "confidence": getattr(record, 'confidence', 1.0),
                        "block_id": block_id,

                        # 遮挡样式（统一使用blur）
                        "mask_style": "blur"
                    }

                    image_masking_items.append(masking_item)

                    print(f"块{block_id}: '{full_line_text[:30]}{'...' if len(full_line_text) > 30 else ''}'->遮挡'{record.original_text}'")

        print(f"转换完成:{len(image_masking_items)}个图像遮挡项目")
        return image_masking_items

    def extract_image_blocks_from_content_list(self, content_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        从content_list中提取图像相关的块

        Args:
            content_list: 原始内容列表

        Returns:
            List[Dict]: 图像相关的块
        """
        image_blocks = []
        for item in content_list:
            if item.get("source_type") == "image":
                image_blocks.append(item)

        print(f"提取到{len(image_blocks)}个图像块")
        return image_blocks