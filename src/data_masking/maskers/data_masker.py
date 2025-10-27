"""
数据脱敏器
负责文本级别的敏感信息脱敏处理
"""

import logging
from typing import Dict, List, Any, Optional, Tuple
from src.data_masking.entity_extractors import CombinedEntityExtractor
from .change_tracker import MaskingChangeTracker

logger = logging.getLogger(__name__)


class DataMasker:
    """数据脱敏器类"""

    def __init__(self, masking_map_file: Optional[str] = None, enable_change_tracking: bool = True):
        """
        初始化数据脱敏器

        Args:
            masking_map_file: 历史参数，保留以兼容旧调用；当前逻辑已不使用
            enable_change_tracking: 是否启用更改跟踪
        """
        _ = masking_map_file
        self.entity_extractor = CombinedEntityExtractor()
        self.change_tracker = MaskingChangeTracker() if enable_change_tracking else None

    def _generate_masking_token(self, entity_type: str, original_text: str) -> str:
        """
        生成脱敏标记

        Args:
            entity_type: 实体类型
            original_text: 原始文本

        Returns:
            脱敏标记
        """
        text = original_text or ""
        if not text:
            return "***"

        masked_chars = ["*" if not char.isspace() else char for char in text]
        return "".join(masked_chars)

    def mask_text(self, text: str) -> Tuple[str, List[Dict[str, Any]]]:
        """
        对文本进行脱敏处理

        Args:
            text: 输入文本

        Returns:
            (脱敏后的文本, 脱敏信息列表)
        """
        if not text or not text.strip():
            return text, []

        entities = self.entity_extractor.extract_entities(text)
        return self.mask_text_with_entities(text, entities)

    def mask_text_with_entities(
        self, text: str, entities: Optional[List[Dict[str, Any]]]
    ) -> Tuple[str, List[Dict[str, Any]]]:
        if not text or not text.strip():
            return text, []

        entities = entities or []
        # 按位置从后往前排序，避免位置偏移问题
        filtered_entities = [
            entity
            for entity in entities
            if isinstance(entity.get('start'), int)
            and isinstance(entity.get('end'), int)
            and entity['start'] >= 0
            and entity['end'] > entity['start']
        ]
        filtered_entities.sort(key=lambda x: x['start'], reverse=True)

        masked_text = text
        masking_info = []

        for entity in filtered_entities:
            original_text = entity['text']
            entity_type = entity['label']
            start_pos = entity['start']
            end_pos = entity['end']
            masking_token = self._generate_masking_token(entity_type, original_text)

            masked_text = masked_text[:start_pos] + masking_token + masked_text[end_pos:]

            masking_info.append({
                'original_text': original_text,
                'masking_token': masking_token,
                'entity_type': entity_type,
                'position': (start_pos, end_pos),
                'confidence': float(entity.get('confidence', 1.0)),
                'detected_by': entity.get('detected_by', 'unknown')
            })

        if self.change_tracker and masking_info:
            self.change_tracker.record_masking_changes(
                document_name="text_document",
                original_content=text,
                masked_content=masked_text,
                masking_info=masking_info
            )

        logger.info(f"文本脱敏完成，处理了{len(masking_info)}个实体")
        return masked_text, masking_info



    def get_masking_statistics(self) -> Dict[str, Any]:
        """
        获取脱敏统计信息

        Returns:
            统计信息字典
        """
        return {
            'total_entities': 0,
            'entity_types': {},
            'mapping_file': None
        }

    if __name__ == "__main__":
        # 测试代码
        import sys

        if len(sys.argv) != 2:
            print("用法: python data_masker.py <text>")
            sys.exit(1)

        text = sys.argv[1]

        # 测试数据脱敏器
        masker = DataMasker()

        # 脱敏处理
        masked_text, masking_info = masker.mask_text(text)

        print(f"原始文本: {text}")
        print(f"脱敏文本: {masked_text}")
        print(f"脱敏信息:")
        for info in masking_info:
            print(f"  {info['original_text']} -> {info['masking_token']} ({info['entity_type']})")


        # 显示统计信息
        stats = masker.get_masking_statistics()
        print(f"统计信息: {stats}")
