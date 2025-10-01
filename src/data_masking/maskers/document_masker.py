"""
文档脱敏器
负责文档级别的敏感信息脱敏处理
"""

import os
import logging
from typing import Dict, List, Any, Optional
from src.data_masking.maskers.data_masker import DataMasker

logger = logging.getLogger(__name__)


class DocumentMasker:
    """文档脱敏器类"""
    
    def __init__(self, masking_map_file: str = "masking_map.pkl"):
        """
        初始化文档脱敏器
        
        Args:
            masking_map_file: 脱敏映射表文件路径
        """
        self.data_masker = DataMasker(masking_map_file)
    
    def mask_document(self, content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        对文档内容列表进行脱敏处理（支持双轨处理策略）

        Args:
            content_list: 文档内容列表，每个元素包含：
                - type: 内容类型
                - content: 文本内容
                - processing_type: "text" 或 "image" (双轨处理策略)
                - block_id: 块唯一标识（可选）
                - coordinates: 坐标信息（图像类必需）
                - page: 页码等其他信息

        Returns:
            脱敏处理结果，符合技术文档MaskingResult格式
        """
        if not content_list:
            return {
                'success': False,
                'message': '文档内容为空',
                'masked_content_list': [],
                'masking_info': {}
            }

        masked_content_list = []
        all_masking_info = {}

        try:
            for item in content_list:
                item_type = item.get('type', '')
                content = item.get('content', '')
                processing_type = item.get('processing_type', 'text')  # 默认文本类处理
                block_id = item.get('block_id', f'block_{len(masked_content_list) + 1}')

                if not content or not content.strip():
                    # 空内容直接保留
                    masked_content_list.append(item)
                    continue

                # 根据processing_type选择处理策略
                if processing_type == "text":
                    # 文本类处理：AI识别 → 文本替换
                    masked_item, masking_info = self._process_text_block(item, block_id)
                    masked_content_list.append(masked_item)
                    all_masking_info.update(masking_info)

                elif processing_type == "image":
                    # 图像类处理：AI识别 → 坐标遮挡
                    masked_item, masking_info = self._process_image_block(item, block_id)
                    masked_content_list.append(masked_item)
                    all_masking_info.update(masking_info)

                else:
                    # 未知处理类型，记录警告但不中断处理
                    logger.warning(f"未知的processing_type: {processing_type}，默认使用文本处理")
                    masked_item, masking_info = self._process_text_block(item, block_id)
                    masked_content_list.append(masked_item)
                    all_masking_info.update(masking_info)

            logger.info(f"文档脱敏完成，处理了 {len(all_masking_info)} 个实体")

            return {
                'success': True,
                'message': '文档脱敏成功',
                'masked_content_list': masked_content_list,
                'masking_info': all_masking_info,
                'total_entities': len(all_masking_info)
            }

        except Exception as e:
            logger.error(f"文档脱敏失败: {str(e)}")
            return {
                'success': False,
                'message': f'文档脱敏失败: {str(e)}',
                'masked_content_list': [],
                'masking_info': {}
            }

    def _process_text_block(self, item: Dict[str, Any], block_id: str) -> tuple:
        """
        处理文本类型的块：AI识别 → 文本替换

        Args:
            item: 文档块
            block_id: 块ID

        Returns:
            tuple: (masked_item, masking_info)
        """
        content = item.get('content', '')

        try:
            # 使用核心脱敏器处理文本 - 返回 (masked_text, masking_info_list)
            masked_text, masking_info_list = self.data_masker.mask_text(content)

            # 创建脱敏后的内容项
            masked_item = item.copy()
            masked_item['content'] = masked_text
            masked_item['original_content'] = content
            masked_item['has_sensitive_data'] = len(masking_info_list) > 0
            masked_item['mask_regions'] = []  # 文本类不需要遮挡区域

            # 构建脱敏信息映射 - 转换list为dict格式
            masking_info = {}
            for i, entity in enumerate(masking_info_list):
                entity_id = f'entity_{block_id}_{i+1}'
                masking_info[entity_id] = {
                    'entity_id': entity_id,
                    'entity_type': entity.get('entity_type', ''),
                    'original_text': entity.get('original_text', ''),
                    'masked_text': entity.get('masking_token', ''),
                    'position': entity.get('position', (0, 0)),
                    'confidence': entity.get('confidence', 1.0),
                    'block_id': block_id,
                    'processing_type': 'text'
                }

            return masked_item, masking_info

        except Exception as e:
            # 脱敏失败，保留原内容
            logger.warning(f"文本块脱敏失败: {str(e)}")
            item['has_sensitive_data'] = False
            item['mask_regions'] = []
            return item, {}

    def _process_image_block(self, item: Dict[str, Any], block_id: str) -> tuple:
        """
        处理图像类型的块：AI识别 → 坐标遮挡

        Args:
            item: 文档块
            block_id: 块ID

        Returns:
            tuple: (masked_item, masking_info)
        """
        content = item.get('content', '')
        coordinates = item.get('coordinates', {})

        # 对于图像类型，先进行NER识别获取实体和位置
        # 注意：这里需要扩展data_masker以支持坐标信息
        try:
            # 使用核心脱敏器识别实体（但不替换文本）
            masked_text, masking_info_list = self.data_masker.mask_text(content)

            if masking_info_list:
                # 创建脱敏后的内容项
                masked_item = item.copy()
                masked_item['content'] = content  # 图像类保持原始OCR文本
                masked_item['original_content'] = content
                masked_item['has_sensitive_data'] = True

                # 生成遮挡区域（这里是简化实现，实际需要根据坐标计算）
                mask_regions = []
                masking_info = {}

                for entity in masking_info_list:
                    entity_id = f'entity_{block_id}_{len(masking_info) + 1}'

                    # 简化的遮挡区域计算（实际应根据文本位置和坐标系统计算）
                    mask_region = {
                        'x': coordinates.get('x', 0),
                        'y': coordinates.get('y', 0),
                        'width': coordinates.get('width', 0),
                        'height': coordinates.get('height', 0)
                    }

                    mask_regions.append(mask_region)

                    masking_info[entity_id] = {
                        'entity_id': entity_id,
                        'entity_type': entity.get('entity_type', ''),
                        'original_text': entity.get('original_text', ''),
                        'masked_text': entity.get('masking_token', ''),
                        'position': entity.get('position', (0, 0)),
                        'confidence': entity.get('confidence', 1.0),
                        'block_id': block_id,
                        'processing_type': 'image',
                        'mask_region': mask_region
                    }

                masked_item['mask_regions'] = mask_regions
                return masked_item, masking_info
            else:
                # 没有发现敏感信息
                item['has_sensitive_data'] = False
                item['mask_regions'] = []
                return item, {}

        except Exception as e:
            logger.warning(f"图像块处理失败: {str(e)}")
            item['has_sensitive_data'] = False
            item['mask_regions'] = []
            return item, {}
    
    def unmask_document(self, masked_content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        恢复脱敏文档
        
        Args:
            masked_content_list: 脱敏后的文档内容列表
            
        Returns:
            恢复结果
        """
        if not masked_content_list:
            return {
                'success': False,
                'message': '文档内容为空',
                'unmasked_content_list': []
            }
        
        unmasked_content_list = []
        
        try:
            for item in masked_content_list:
                content = item.get('content', '')
                item_type = item.get('type', '')
                
                if not content or not content.strip():
                    # 空内容直接保留
                    unmasked_content_list.append(item)
                    continue
                
                if item_type in ['title', 'text']:
                    # 对标题和正文进行恢复
                    unmasked_content = self.data_masker.unmask_text(content)
                    
                    # 创建恢复后的内容项
                    unmasked_item = item.copy()
                    unmasked_item['content'] = unmasked_content
                    # 移除脱敏相关信息
                    unmasked_item.pop('original_content', None)
                    unmasked_item.pop('masking_info', None)
                    
                    unmasked_content_list.append(unmasked_item)
                    
                else:
                    # 其他类型的内容直接保留
                    unmasked_content_list.append(item)
            
            logger.info("文档恢复完成")
            
            return {
                'success': True,
                'message': '文档恢复成功',
                'unmasked_content_list': unmasked_content_list
            }
            
        except Exception as e:
            logger.error(f"文档恢复失败: {str(e)}")
            return {
                'success': False,
                'message': f'文档恢复失败: {str(e)}',
                'unmasked_content_list': []
            }
    
    def generate_masked_markdown(self, masked_content_list: List[Dict[str, Any]]) -> str:
        """
        生成脱敏后的Markdown文本
        
        Args:
            masked_content_list: 脱敏后的文档内容列表
            
        Returns:
            Markdown文本
        """
        markdown_lines = []
        
        for item in masked_content_list:
            item_type = item.get('type', '')
            content = item.get('content', '')
            page = item.get('page', '')
            
            if not content or not content.strip():
                continue
            
            if item_type == 'title':
                # 标题
                level = item.get('level', 1)
                prefix = '#' * level
                markdown_lines.append(f"{prefix} {content}")
                
            elif item_type == 'text':
                # 正文
                markdown_lines.append(content)
                
            elif item_type == 'table':
                # 表格
                markdown_lines.append(content)
                
            elif item_type == 'image':
                # 图片
                markdown_lines.append(content)
            
            # 添加页码信息（如果存在）
            if page:
                markdown_lines.append(f"\n*页码: {page}*\n")
        
        return '\n\n'.join(markdown_lines)
    
    def generate_unmasked_markdown(self, unmasked_content_list: List[Dict[str, Any]]) -> str:
        """
        生成恢复后的Markdown文本
        
        Args:
            unmasked_content_list: 恢复后的文档内容列表
            
        Returns:
            Markdown文本
        """
        return self.generate_masked_markdown(unmasked_content_list)
    
    def get_document_statistics(self, content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        获取文档统计信息
        
        Args:
            content_list: 文档内容列表
            
        Returns:
            统计信息
        """
        stats = {
            'total_items': len(content_list),
            'item_types': {},
            'total_text_length': 0,
            'pages': set()
        }
        
        for item in content_list:
            item_type = item.get('type', 'unknown')
            content = item.get('content', '')
            page = item.get('page', '')
            
            # 统计项目类型
            stats['item_types'][item_type] = stats['item_types'].get(item_type, 0) + 1
            
            # 统计文本长度
            if content:
                stats['total_text_length'] += len(content)
            
            # 统计页码
            if page:
                stats['pages'].add(page)
        
        stats['pages'] = sorted(list(stats['pages']))
        return stats
    
    def export_masking_report(self, masking_info: List[Dict[str, Any]], output_file: str):
        """
        导出脱敏报告
        
        Args:
            masking_info: 脱敏信息列表
            output_file: 输出文件路径
        """
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write("脱敏报告\n")
                f.write("=" * 50 + "\n\n")
                
                f.write(f"总脱敏实体数量: {len(masking_info)}\n\n")
                
                # 按实体类型分组
                entity_types = {}
                for info in masking_info:
                    entity_type = info['entity_type']
                    if entity_type not in entity_types:
                        entity_types[entity_type] = []
                    entity_types[entity_type].append(info)
                
                for entity_type, entities in entity_types.items():
                    f.write(f"{entity_type} 类型实体 ({len(entities)} 个):\n")
                    f.write("-" * 30 + "\n")
                    
                    for entity in entities:
                        f.write(f"  原始: {entity['original_text']}\n")
                        f.write(f"  脱敏: {entity['masking_token']}\n")
                        f.write(f"  位置: {entity['position'][0]}-{entity['position'][1]}\n")
                        f.write(f"  置信度: {entity.get('confidence', 1.0):.2f}\n\n")
            
            logger.info(f"脱敏报告已导出到: {output_file}")
        except Exception as e:
            logger.error(f"导出脱敏报告失败: {str(e)}")


    if __name__ == "__main__":
        # 测试代码
        import sys
    
        if len(sys.argv) != 2:
            print("用法: python document_masker.py <content_list_json_file > ")
            sys.exit(1)
    
        import json
    
        content_list_file = sys.argv[1]
    
        try:
            with open(content_list_file, 'r', encoding='utf-8') as f:
                content_list = json.load(f)
        except Exception as e:
            print(f"读取文件失败: {str(e)}")
            sys.exit(1)
    
        # 测试文档脱敏器
        masker = DocumentMasker()
    
        # 脱敏处理
        result = masker.mask_document(content_list)
    
        if result['success']:
            print("文档脱敏成功!")
            print(f"处理了 {result['total_entities']} 个实体")
        
            # 生成脱敏后的Markdown
            masked_markdown = masker.generate_masked_markdown(result['masked_content_list'])
            print(f"脱敏后的Markdown长度: {len(masked_markdown)}")
            
            # 显示统计信息
            stats = masker.get_document_statistics(content_list)
            print(f"文档统计信息: {stats}")
        else:
            print(f"文档脱敏失败: {result['message']}")
