"""
数据脱敏器
负责文本级别的敏感信息脱敏处理
"""

import re
import pickle
import logging
from typing import Dict, List, Any, Optional, Tuple
from src.data_masking.entity_extractors import CombinedEntityExtractor
from .change_tracker import MaskingChangeTracker

logger = logging.getLogger(__name__)


class DataMasker:
    """数据脱敏器类"""

    def __init__(self, masking_map_file: str = "masking_map.pkl", enable_change_tracking: bool = True):
        """
        初始化数据脱敏器

        Args:
            masking_map_file: 脱敏映射表文件路径
            enable_change_tracking: 是否启用更改跟踪
        """
        self.masking_map_file = masking_map_file
        self.masking_map = self._load_masking_map()
        self.entity_extractor = CombinedEntityExtractor()
        self.change_tracker = MaskingChangeTracker() if enable_change_tracking else None

    def _load_masking_map(self) -> Dict[str, str]:
        """
        加载脱敏映射表

        Returns:
            脱敏映射表字典
        """
        try:
            with open(self.masking_map_file, 'rb') as f:
                mapping = pickle.load(f)
                logger.info(f"成功加载脱敏映射表，包含{len(mapping)}个映射")
                return mapping
        except FileNotFoundError:
            logger.info("脱敏映射表文件不存在，创建新的映射表")
            return {}
        except Exception as e:
            logger.error(f"加载脱敏映射表失败: {str(e)}")
            return {}

    def _save_masking_map(self):
        """保存脱敏映射表"""
        try:
            with open(self.masking_map_file, 'wb') as f:
                pickle.dump(self.masking_map, f)
                logger.info(f"成功保存脱敏映射表，包含{len(self.masking_map)}个映射")
        except Exception as e:
            logger.error(f"保存脱敏映射表失败: {str(e)}")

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

        entity_label = (entity_type or "").lower()
        if entity_label == "email":
            masked_chars = []
            for char in text:
                if char == "@":
                    masked_chars.append(char)
                elif char.isspace():
                    masked_chars.append(char)
                else:
                    masked_chars.append("*")
            return "".join(masked_chars)

        masked_chars = ["*" if not char.isspace() else char for char in text]
        return "".join(masked_chars)

    def _find_existing_masking_token(self, original_text: str) -> Optional[str]:
        """
        查找已存在的脱敏标记

        Args:
            original_text: 原始文本

        Returns:
            已存在的脱敏标记，如果没有则返回None
        """
        return self.masking_map.get(original_text)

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

            expected_token = self._generate_masking_token(entity_type, original_text)
            existing_token = self._find_existing_masking_token(original_text)

            if existing_token == expected_token:
                masking_token = existing_token
            else:
                masking_token = expected_token
                self.masking_map[original_text] = masking_token

            masked_text = masked_text[:start_pos] + masking_token + masked_text[end_pos:]

            masking_info.append({
                'original_text': original_text,
                'masking_token': masking_token,
                'entity_type': entity_type,
                'position': (start_pos, end_pos),
                'confidence': float(entity.get('confidence', 1.0)),
                'detected_by': entity.get('detected_by', 'unknown')
            })

        self._save_masking_map()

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
        entity_types = {}
        total_entities = len(self.masking_map)

        for original_text, masking_token in self.masking_map.items():
            # 从脱敏标记中提取实体类型
            match = re.search(r'__MASKED_(\w+)_\w+__', masking_token)
            if match:
                entity_type = match.group(1)
                entity_types[entity_type] = entity_types.get(entity_type, 0) + 1

        return {
            'total_entities': total_entities,
            'entity_types': entity_types,
            'mapping_file': self.masking_map_file
        }

    def clear_masking_map(self):
        """清空脱敏映射表"""
        self.masking_map.clear()
        self._save_masking_map()
        logger.info("脱敏映射表已清空")

    def export_masking_map(self, export_file: str):
        """
        导出脱敏映射表

        Args:
            export_file: 导出文件路径
        """
        try:
            with open(export_file, 'w', encoding='utf-8') as f:
                f.write("原始文本,脱敏标记,实体类型\n")
                for original_text, masking_token in self.masking_map.items():
                    # 从脱敏标记中提取实体类型
                    match = re.search(r'__MASKED_(\w+)_\w+__', masking_token)
                    entity_type = match.group(1) if match else "UNKNOWN"
                    f.write(f'"{original_text}", "{masking_token}", "{entity_type}"\n')

            logger.info(f"脱敏映射表已导出到: {export_file}")
        except Exception as e:
            logger.error(f"导出脱敏映射表失败: {str(e)}")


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
