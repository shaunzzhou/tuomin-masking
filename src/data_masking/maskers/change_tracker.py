"""
脱敏信息更改跟踪器
用于生成脱敏信息更改文件和跟踪脱敏历史
"""

import json
import os
import logging
from datetime import datetime
from typing import Dict, List, Any, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class MaskingChangeTracker:
    """脱敏信息更改跟踪器"""

    def __init__(self, change_log_file: str = "masking_changes.json"):
        """
        初始化更改跟踪器

        Args:
            change_log_file: 更改日志文件路径
        """
        self.change_log_file = change_log_file
        self.changes = self._load_changes()

    def _load_changes(self) -> List[Dict[str, Any]]:
        """加载更改历史"""
        try:
            if os.path.exists(self.change_log_file):
                with open(self.change_log_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return []
        except Exception as e:
            logger.error(f"加载更改历史失败:{str(e)}")
            return []

    def _save_changes(self):
        """保存更改历史"""
        try:
            with open(self.change_log_file, 'w', encoding='utf-8') as f:
                json.dump(self.changes, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存更改历史失败:{str(e)}")

    def record_masking_changes(self, document_name: str, original_content: str,
                              masked_content: str, masking_info: List[Dict[str, Any]],
                              change_type: str = "masking") -> str:
        """
        记录脱敏更改

        Args:
            document_name: 文档名称
            original_content: 原始内容
            masked_content: 脱敏后内容
            masking_info: 脱敏信息
            change_type: 更改类型

        Returns:
            更改记录ID
        """
        change_id = f"change_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self.changes)}"

        change_record = {
            'change_id': change_id,
            'timestamp': datetime.now().isoformat(),
            'document_name': document_name,
            'change_type': change_type,
            'original_content': original_content,
            'masked_content': masked_content,
            'masking_info': masking_info,
            'statistics': self._calculate_statistics(masking_info)
        }

        self.changes.append(change_record)
        self._save_changes()

        logger.info(f"记录脱敏更改:{change_id}")
        return change_id

    def record_unmasking_changes(self, document_name: str, masked_content: str,
                                unmasked_content: str, change_id: str) -> str:
        """
        记录恢复更改

        Args:
            document_name: 文档名称
            masked_content: 脱敏后内容
            unmasked_content: 恢复后内容
            change_id: 原始更改ID

        Returns:
            恢复记录ID
        """
        unmask_id = f"unmask_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self.changes)}"

        change_record = {
            'change_id': unmask_id,
            'timestamp': datetime.now().isoformat(),
            'document_name': document_name,
            'change_type': 'unmasking',
            'original_change_id': change_id,
            'masked_content': masked_content,
            'unmasked_content': unmasked_content
        }

        self.changes.append(change_record)
        self._save_changes()

        logger.info(f"记录恢复更改:{unmask_id}")
        return unmask_id

    def _calculate_statistics(self, masking_info: List[Dict[str, Any]]) -> Dict[str, Any]:
        """计算脱敏统计信息"""
        stats = {
            'total_entities': len(masking_info),
            'entity_types': {},
            'confidence_distribution': {'high': 0, 'medium': 0, 'low': 0}
        }

        for info in masking_info:
            entity_type = info.get('entity_type', 'unknown')
            stats['entity_types'][entity_type] = stats['entity_types'].get(entity_type, 0) + 1

            confidence = info.get('confidence', 1.0)
            if confidence >= 0.8:
                stats['confidence_distribution']['high'] += 1
            elif confidence >= 0.5:
                stats['confidence_distribution']['medium'] += 1
            else:
                stats['confidence_distribution']['low'] += 1

        return stats

    def generate_change_report(self, change_id: str, output_file: str = None) -> str:
        """
        生成更改报告

        Args:
            change_id: 更改ID
            output_file: 输出文件路径

        Returns:
            报告文件路径
        """
        # 查找更改记录
        change_record = None
        for change in self.changes:
            if change['change_id'] == change_id:
                change_record = change
                break

        if not change_record:
            raise ValueError(f"未找到更改记录:{change_id}")

        if not output_file:
            output_file = f"change_report_{change_id}.txt"

        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write("脱敏信息更改报告\n")
                f.write("=" * 50 + "\n\n")

                f.write(f"更改ID:{change_record['change_id']}\n")
                f.write(f"时间戳:{change_record['timestamp']}\n")
                f.write(f"文档名称:{change_record['document_name']}\n")
                f.write(f"更改类型:{change_record['change_type']}\n\n")

                if change_record['change_type'] == 'masking':
                    f.write("脱敏统计信息:\n")
                    f.write("-" * 30 + "\n")
                    stats = change_record['statistics']
                    f.write(f"总实体数:{stats['total_entities']}\n")
                    f.write(f"实体类型分布:\n")
                    for entity_type, count in stats['entity_types'].items():
                        f.write(f"  {entity_type}:{count}\n")
                    f.write(f"置信度分布:\n")
                    f.write(f"  高置信度(≥0.8):{stats['confidence_distribution']['high']}\n")
                    f.write(f"  中置信度(0.5-0.8):{stats['confidence_distribution']['medium']}\n")
                    f.write(f"  低置信度(<0.5):{stats['confidence_distribution']['low']}\n\n")

                    f.write("脱敏详情:\n")
                    f.write("-" * 30 + "\n")
                    for i, info in enumerate(change_record['masking_info'], 1):
                        f.write(f"{i}. 原始:{info['original_text']}\n")
                        f.write(f"   脱敏:{info['masking_token']}\n")
                        f.write(f"   类型:{info['entity_type']}\n")
                        f.write(f"   位置:{info['position'][0]}-{info['position'][1]}\n")
                        f.write(f"   置信度:{info.get('confidence', 1.0):.2f}\n\n")

                elif change_record['change_type'] == 'unmasking':
                    f.write("恢复详情:\n")
                    f.write("-" * 30 + "\n")
                    f.write(f"原始更改ID:{change_record['original_change_id']}\n")
                    f.write("此记录记录了从脱敏状态恢复到原始状态的过程。\n\n")

                f.write("内容对比:\n")
                f.write("-" * 30 + "\n")
                if change_record['change_type'] == 'masking':
                    f.write("原始内容:\n")
                    f.write(change_record['original_content'][:500] + "...\n\n")
                    f.write("脱敏内容:\n")
                    f.write(change_record['masked_content'][:500] + "...\n")
                else:
                    f.write("脱敏内容:\n")
                    f.write(change_record['masked_content'][:500] + "...\n\n")
                    f.write("恢复内容:\n")
                    f.write(change_record['unmasked_content'][:500] + "...\n")

            logger.info(f"更改报告已生成:{output_file}")
            return output_file

        except Exception as e:
            logger.error(f"生成更改报告失败:{str(e)}")
            raise

    def get_change_history(self, document_name: str = None) -> List[Dict[str, Any]]:
        """
        获取更改历史

        Args:
            document_name: 文档名称，如果为None则返回所有更改

        Returns:
            更改历史列表
        """
        if document_name:
            return [change for change in self.changes if change['document_name'] == document_name]
        return self.changes

    def export_change_log(self, output_file: str = None) -> str:
        """
        导出更改日志

        Args:
            output_file: 输出文件路径

        Returns:
            导出文件路径
        """
        if not output_file:
            output_file = f"masking_changes_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(self.changes, f, ensure_ascii=False, indent=2)

            logger.info(f"更改日志已导出:{output_file}")
            return output_file

        except Exception as e:
            logger.error(f"导出更改日志失败:{str(e)}")
            raise


    if __name__ == "__main__":
        # 测试代码
        tracker = MaskingChangeTracker()

        # 模拟脱敏更改
        test_masking_info = [
        {
            'original_text': '张伟明',
            'masking_token': '__MASKED_name_123456__',
            'entity_type': 'name',
            'position': (10, 13),
            'confidence': 1.0
        },
        {
            'original_text': '13812345678',
            'masking_token': '__MASKED_phone_789012__',
            'entity_type': 'phone',
            'position': (20, 31),
            'confidence': 1.0
        }
        ]

        change_id = tracker.record_masking_changes(
        "test_document.pdf",
        "原始内容：张伟明13812345678",
        "脱敏内容：__MASKED_name_123456____MASKED_phone_789012__",
        test_masking_info
        )

        print(f"记录更改:{change_id}")

        # 生成报告
        report_file = tracker.generate_change_report(change_id)
        print(f"生成报告:{report_file}")