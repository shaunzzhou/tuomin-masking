"""
数据脱敏器
负责文本级别的敏感信息脱敏处理
"""

import re
import uuid
import pickle
import logging
from typing import Dict, List, Any, Optional, Tuple
from src.data_masking.NER_model import CombinedEntityExtractor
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
        # 生成唯一ID
        unique_id = str(uuid.uuid4())[:8]

        # 创建脱敏标记
        masking_token = f"__MASKED_{entity_type}_{unique_id}__"

        return masking_token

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

        # 提取实体
        entities = self.entity_extractor.extract_entities(text)

        # 按位置从后往前排序，避免位置偏移问题
        entities.sort(key=lambda x: x['start'], reverse=True)

        masked_text = text
        masking_info = []

        for entity in entities:
            original_text = entity['text']
            entity_type = entity['label']
            start_pos = entity['start']
            end_pos = entity['end']

            # 检查是否已经存在脱敏标记
            existing_token = self._find_existing_masking_token(original_text)

            if existing_token:
                # 使用已存在的脱敏标记
                masking_token = existing_token
            else:
                # 生成新的脱敏标记
                masking_token = self._generate_masking_token(entity_type, original_text)
                # 保存映射关系
                self.masking_map[original_text] = masking_token

            # 替换文本
            masked_text = masked_text[:start_pos] + masking_token + masked_text[end_pos:]

            # 记录脱敏信息
            masking_info.append({
                'original_text': original_text,
                'masking_token': masking_token,
                'entity_type': entity_type,
                'position': (start_pos, end_pos),
                'confidence': entity.get('confidence', 1.0)
            })

        # 保存映射表
        self._save_masking_map()

        # 记录脱敏更改
        if self.change_tracker and masking_info:
            self.change_tracker.record_masking_changes(
                document_name="text_document",
                original_content=text,
                masked_content=masked_text,
                masking_info=masking_info
            )

        logger.info(f"文本脱敏完成，处理了{len(masking_info)}个实体")
        return masked_text, masking_info

    def unmask_text(self, masked_text: str) -> str:
        """
        恢复脱敏文本

        Args:
            masked_text: 脱敏后的文本

        Returns:
            恢复后的原始文本
        """
        if not masked_text:
            return masked_text

        # 创建反向映射表
        reverse_mapping = {v: k for k, v in self.masking_map.items()}

        # 查找所有脱敏标记
        masking_pattern = r'__MASKED_\w+_\w+__'
        matches = list(re.finditer(masking_pattern, masked_text))

        # 从后往前替换，避免位置偏移问题
        unmasked_text = masked_text
        for match in reversed(matches):
            masking_token = match.group()
            if masking_token in reverse_mapping:
                original_text = reverse_mapping[masking_token]
                unmasked_text = unmasked_text[:match.start()] + original_text + unmasked_text[match.end():]

        logger.info(f"文本恢复完成，处理了{len(matches)}个脱敏标记")
        return unmasked_text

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

        # 恢复文本
        unmasked_text = masker.unmask_text(masked_text)
        print(f"恢复文本: {unmasked_text}")

        # 显示统计信息
        stats = masker.get_masking_statistics()
        print(f"统计信息: {stats}")