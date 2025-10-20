"""
文档脱敏器
负责文档级别的敏感信息脱敏处理
"""

import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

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
            脱敏处理结果, 符合技术文档MaskingResult格式
        """
        if not content_list:
            return {
                'success': False,
                'message': '文档内容为空',
                'masked_content_list': [],
                'masking_info': {}
            }

        masked_content_list: List[Dict[str, Any]] = []
        all_masking_info: Dict[str, Dict[str, Any]] = {}

        # 预处理块信息，确保每个块有稳定的 block_id
        prepared_content = []
        for index, item in enumerate(content_list, start=1):
            block = item.copy()
            block.setdefault('block_id', block.get('block_id', f'block_{index}'))
            prepared_content.append(block)
        groups = self._group_content_blocks(prepared_content)

        text_groups_for_extraction: List[Tuple[str, str]] = [
            (group['group_id'], group['content'])
            for group in groups
            if group['type'] == 'text'
            and group['content'].strip()
        ]

        batched_entities: Dict[str, List[Dict[str, Any]]] = {}
        if text_groups_for_extraction:
            batched_entities = self.data_masker.entity_extractor.extract_entities_for_blocks(
                text_groups_for_extraction
            )

        masking_map_updated = False

        try:
            for group in groups:
                if group['type'] == 'text':
                    group_entities = batched_entities.get(group['group_id'], [])
                    masked_items, group_masking_info, map_updated = self._process_text_block_group(
                        group,
                        group_entities,
                    )
                    masking_map_updated = masking_map_updated or map_updated
                    masked_content_list.extend(masked_items)
                    all_masking_info.update(group_masking_info)
                else:
                    block = group['blocks'][0]
                    content = block.get('content', '')
                    if not content or not content.strip():
                        masked_content_list.append(block)
                        continue

                    processing_type = block.get('processing_type', 'text')
                    block_id = block['block_id']

                    if processing_type == "image":
                        masked_item, masking_info = self._process_image_block(block, block_id)
                    else:
                        logger.warning(
                            f"未知的processing_type: {processing_type}，默认使用文本处理"
                        )
                        masked_item, masking_info = self._process_text_block(block, block_id)

                    masked_content_list.append(masked_item)
                    all_masking_info.update(masking_info)

            if masking_map_updated:
                self.data_masker._save_masking_map()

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


    def _group_content_blocks(self, prepared_content: List[Dict[str, Any]]):
        groups: List[Dict[str, Any]] = []
        current_blocks: List[Dict[str, Any]] = []
        current_type: Optional[str] = None

        for block in prepared_content:
            block_type = 'text' if block.get('processing_type', 'text') == 'text' else 'other'

            if current_type is None:
                current_type = block_type

            if block_type != current_type:
                groups.append(self._build_group(current_blocks, current_type))
                current_blocks = []
                current_type = block_type

            current_blocks.append(block)

        if current_blocks:
            groups.append(self._build_group(current_blocks, current_type))

        return groups

    def _build_group(self, blocks: List[Dict[str, Any]], group_type: Optional[str]) -> Dict[str, Any]:
        group_type = group_type or 'other'
        first_block_id = blocks[0]['block_id'] if blocks else 'block_0'
        group_id = f"group_{first_block_id}"

        if group_type == 'text':
            content = ''.join(block.get('content', '') for block in blocks)
        else:
            content = ''

        return {
            'group_id': group_id,
            'type': group_type,
            'blocks': blocks,
            'content': content,
        }

    def _process_text_block_group(
        self,
        group: Dict[str, Any],
        entities: Optional[List[Dict[str, Any]]],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], bool]:
        blocks = group.get('blocks', [])
        if not blocks:
            return [], {}, False

        segments: List[Dict[str, Any]] = []
        offset = 0
        for block in blocks:
            content = block.get('content', '') or ''
            block_copy = block.copy()
            segment = {
                'block': block_copy,
                'start': offset,
                'end': offset + len(content),
                'original_content': content,
                'masked_content': content,
                'has_sensitive': False,
            }
            segments.append(segment)
            offset += len(content)

        if not segments:
            return [], {}, False

        entities = entities or []

        masking_info: Dict[str, Dict[str, Any]] = {}
        entity_counters: defaultdict[str, int] = defaultdict(int)
        mask_map_updated = False

        # 从后向前处理，避免索引受替换影响
        for entity in sorted(entities, key=lambda item: int(item.get('start', -1)), reverse=True):
            text = str(entity.get('text', '') or '')
            if not text:
                continue

            start = entity.get('start')
            end = entity.get('end')
            if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end <= start:
                continue

            label = str(entity.get('label', 'other') or 'other')
            confidence = float(entity.get('confidence', 1.0))
            detected_by = entity.get('detected_by', 'unknown')

            expected_token = self.data_masker._generate_masking_token(label, text)
            token = self.data_masker._find_existing_masking_token(text)
            if token != expected_token:
                token = expected_token
                self.data_masker.masking_map[text] = token
                mask_map_updated = True

            first_segment = None
            first_local_start = 0
            first_overlap_len = 0

            for segment in segments:
                seg_start = segment['start']
                seg_end = segment['end']
                if seg_end <= start or seg_start >= end:
                    continue

                content = segment['masked_content']
                local_start = max(start, seg_start) - seg_start
                local_end = min(end, seg_end) - seg_start

                if first_segment is None:
                    prefix = content[:local_start]
                    suffix = content[local_end:]
                    segment['masked_content'] = prefix + token + suffix
                    segment['has_sensitive'] = True
                    first_segment = segment
                    first_local_start = local_start
                    first_overlap_len = local_end - local_start
                else:
                    prefix = content[:local_start]
                    suffix = content[local_end:]
                    segment['masked_content'] = prefix + suffix
                    segment['has_sensitive'] = True

            if first_segment is None:
                continue

            block_id = first_segment['block']['block_id']
            entity_counters[block_id] += 1
            entity_id = f"entity_{block_id}_{entity_counters[block_id]}"

            masking_info[entity_id] = {
                'entity_id': entity_id,
                'entity_type': label,
                'original_text': text,
                'masked_text': token,
                'masking_token': token,
                'position': (first_local_start, first_local_start + first_overlap_len),
                'confidence': confidence,
                'detected_by': detected_by,
                'block_id': block_id,
                'processing_type': 'text',
            }

        masked_items: List[Dict[str, Any]] = []
        for segment in segments:
            block = segment['block']
            block['original_content'] = segment['original_content']
            block['content'] = segment['masked_content']
            block['has_sensitive_data'] = segment['has_sensitive']
            block['mask_regions'] = []
            masked_items.append(block)

        if self.data_masker.change_tracker and masking_info:
            original_combined = ''.join(segment['original_content'] for segment in segments)
            masked_combined = ''.join(segment['masked_content'] for segment in segments)
            self.data_masker.change_tracker.record_masking_changes(
                document_name=group.get('group_id', 'text_group'),
                original_content=original_combined,
                masked_content=masked_combined,
                masking_info=list(masking_info.values()),
            )

        return masked_items, masking_info, mask_map_updated


    def _process_text_block(
        self,
        item: Dict[str, Any],
        block_id: str,
        precomputed_entities: Optional[List[Dict[str, Any]]] = None,
    ) -> tuple:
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
            if precomputed_entities is not None:
                masked_text, masking_info_list = self.data_masker.mask_text_with_entities(
                    content,
                    precomputed_entities,
                )
            else:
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
                    'detected_by': entity.get('detected_by', 'unknown'),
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
        处理图像类型的块：OCR → 实体定位 → 像素遮挡

        Args:
            item: 文档块
            block_id: 块ID

        Returns:
            tuple: (masked_item, masking_info)
        """
        metadata = item.get('metadata') or {}
        content = item.get('content') or metadata.get('ocr_text') or ''
        ocr_segments = metadata.get('ocr_segments') or []
        image_size = metadata.get('ocr_image_size') or {}
        page_index = metadata.get('page_index')
        image_xref = metadata.get('image_xref') or metadata.get('xref')

        if not content and ocr_segments:
            content = ''.join(
                segment.get('text', '')
                + ('\n' if idx < len(ocr_segments) - 1 else '')
                for idx, segment in enumerate(ocr_segments)
            )

        try:
            masked_text, masking_info_list = self.data_masker.mask_text(content)
        except Exception as exc:  # noqa: BLE001
            logger.warning("图像块脱敏失败(%s): %s", block_id, exc)
            item['has_sensitive_data'] = False
            item['mask_regions'] = []
            return item, {}

        masked_item = item.copy()
        masked_item['content'] = masked_text
        masked_item['original_content'] = content
        masked_item['has_sensitive_data'] = len(masking_info_list) > 0
        masked_item['mask_regions'] = []

        if not masking_info_list:
            masked_item['mask_regions'] = []
            return masked_item, {}

        masking_info: Dict[str, Dict[str, Any]] = {}
        fallback_bbox = self._build_full_image_bbox(image_size, ocr_segments)

        for index, entity in enumerate(masking_info_list, start=1):
            entity_id = f'entity_{block_id}_{index}'
            start_pos, end_pos = entity.get('position', (0, 0))
            pixel_bboxes = self._map_entity_to_image_bboxes(ocr_segments, start_pos, end_pos)

            if not pixel_bboxes and fallback_bbox:
                pixel_bboxes = [fallback_bbox]

            mask_region = None
            if pixel_bboxes:
                mask_region = {
                    'type': 'image',
                    'page': page_index,
                    'image_xref': image_xref,
                    'pixel_bboxes': pixel_bboxes,
                    'replacement': entity.get('masking_token', '***'),
                }
                if mask_region['page'] is None:
                    coordinates = item.get('coordinates') or {}
                    mask_region['page'] = coordinates.get('page')
                masked_item['mask_regions'].append(mask_region)

            masking_info[entity_id] = {
                'entity_id': entity_id,
                'entity_type': entity.get('entity_type', ''),
                'original_text': entity.get('original_text', ''),
                'masked_text': entity.get('masking_token', ''),
                'position': entity.get('position', (0, 0)),
                'confidence': entity.get('confidence', 1.0),
                'detected_by': entity.get('detected_by', 'unknown'),
                'block_id': block_id,
                'processing_type': 'image',
                'mask_region': mask_region,
            }

        return masked_item, masking_info
    

    def _map_entity_to_image_bboxes(
        self,
        segments: List[Dict[str, Any]],
        start: int,
        end: int,
    ) -> List[List[float]]:
        pixel_bboxes: List[List[float]] = []

        for segment in segments:
            seg_start = segment.get('start')
            seg_end = segment.get('end')
            if seg_start is None or seg_end is None:
                continue
            if seg_end <= start or seg_start >= end:
                continue

            bbox = segment.get('pixel_bbox')
            if not bbox:
                continue

            text = segment.get('text', '') or ''
            total_chars = len(text)
            if total_chars == 0:
                continue

            entity_local_start = max(start, seg_start) - seg_start
            entity_local_end = min(end, seg_end) - seg_start
            entity_local_start = max(0, min(entity_local_start, total_chars))
            entity_local_end = max(entity_local_start, min(entity_local_end, total_chars))

            span_length = entity_local_end - entity_local_start
            if span_length <= 0:
                continue

            ratio_start, ratio_end = self._compute_relative_ratios(
                text,
                entity_local_start,
                entity_local_end,
            )

            try:
                x0, y0, x1, y1 = map(float, bbox)
            except (TypeError, ValueError):
                continue
            new_x0 = x0 + (x1 - x0) * ratio_start
            new_x1 = x0 + (x1 - x0) * ratio_end
            if new_x1 <= new_x0:
                continue

            pixel_bboxes.append([new_x0, y0, new_x1, y1])

        return pixel_bboxes


    def _compute_relative_ratios(
        self,
        text: str,
        start_index: int,
        end_index: int,
    ) -> Tuple[float, float]:
        weights = [self._character_width_weight(ch) for ch in text]
        cumulative: List[float] = [0.0]
        for weight in weights:
            cumulative.append(cumulative[-1] + weight)

        total_weight = cumulative[-1]
        if total_weight <= 0:
            total_chars = len(text) or 1
            return start_index / total_chars, end_index / total_chars

        start_ratio = cumulative[min(start_index, len(text))] / total_weight
        end_ratio = cumulative[min(end_index, len(text))] / total_weight
        return start_ratio, end_ratio


    @staticmethod
    def _character_width_weight(ch: str) -> float:
        if not ch:
            return 1.0
        if ch.isspace():
            return 0.2
        if ord(ch) < 128:
            return 0.55
        return 1.0


    def _build_full_image_bbox(
        self,
        image_size: Dict[str, Any],
        segments: List[Dict[str, Any]],
    ) -> Optional[List[float]]:
        width = image_size.get('width')
        height = image_size.get('height')
        if isinstance(width, (int, float)) and isinstance(height, (int, float)):
            return [0.0, 0.0, float(width), float(height)]

        for segment in segments:
            bbox = segment.get('pixel_bbox')
            if bbox:
                try:
                    return [
                        float(bbox[0]),
                        float(bbox[1]),
                        float(bbox[2]),
                        float(bbox[3]),
                    ]
                except (TypeError, ValueError):
                    continue
        return None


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
