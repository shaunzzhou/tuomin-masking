"""
文档脱敏器
负责文档级别的敏感信息脱敏处理
"""

import logging
import os
import re
import time
from typing import List, Dict, Any
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

from src.data_masking.maskers.data_masker import DataMasker

logger = logging.getLogger(__name__)


class DocumentMasker:
    """文档脱敏器类"""

    def __init__(self, masking_map_file: Optional[str] = None):
        """
        初始化文档脱敏器

        Args:
            masking_map_file: 历史参数，保留以兼容旧代码；当前逻辑已不依赖持久化映射
        """
        _ = masking_map_file
        self.data_masker = DataMasker()
        self.max_workers = int(os.getenv("MASKING_CONCURRENT_BLOCKS", "4"))
        self.max_llm_length = int(os.getenv("MASKING_LLM_MAX_LENGTH", "4000"))

    def mask_document(self, content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        新的两阶段脱敏处理：regex -> LLM -> 返回entities

        Args:
            content_list: 文档内容列表，每个元素包含：
                - content: 文本内容
                - block_id: 块唯一标识
                - processing_type: "text" 或 "image"
                - postprocess_data: 格式特定数据

        Returns:
            脱敏处理结果，包含原始内容和检测到的实体
        """
        if not content_list:
            return {
                'success': False,
                'message': '文档内容为空',
                'content_with_entities': [],
                'total_entities': 0
            }

        content_with_entities = []
        total_entities = 0

        try:
            # 分离需要处理的items和可以跳过的items
            items_to_process = []
            items_to_skip = []

            for i, item in enumerate(content_list):
                # block_id = item.get('block_id', f'block_{i + 1}')
                block_id = item.get('block_id')
                content = item.get('content', '')
                processing_type = item.get('processing_type', 'text')
                postprocess_data = item.get('postprocess_data', {})

                base_item = {
                    'block_id': block_id,
                    'content': content,
                    'processing_type': processing_type,
                    'postprocess_data': postprocess_data,
                    'block_type': item.get('block_type', 'paragraph'),
                    'index': i  # 保持原始顺序
                }

                # 跳过没有文本内容的 block
                # 注意：即使 processing_type 是 'image'，如果有 OCR 文本（content 不为空），也要进行实体检测
                if not content or not content.strip():
                    base_item['detected_entities'] = []
                    items_to_skip.append(base_item)
                else:
                    items_to_process.append(base_item)

            # 并发处理需要实体检测的items
            if items_to_process:
                max_workers = min(len(items_to_process), self.max_workers)

                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交任务
                    future_to_item = {
                        executor.submit(self._process_single_item, item): item
                        for item in items_to_process
                    }

                    # 收集结果
                    for future in as_completed(future_to_item):
                        item = future_to_item[future]
                        try:
                            detected_entities = future.result()
                            item['detected_entities'] = detected_entities
                            total_entities += len(detected_entities)
                        except Exception as e:
                            logger.error(f"处理block {item['block_id']} 时出错: {e}")
                            item['detected_entities'] = []

            # 合并所有结果并按原始顺序排序
            all_items = items_to_process + items_to_skip
            all_items.sort(key=lambda x: x['index'])

            # 移除index字段并构建最终结果
            for item in all_items:
                del item['index']
                content_with_entities.append(item)

            return {
                'success': True,
                'message': '实体检测成功',
                'content_with_entities': content_with_entities,
                'total_entities': total_entities
            }

        except Exception as e:
            logger.error(f"实体检测失败: {str(e)}")
            return {
                'success': False,
                'message': f'实体检测失败: {str(e)}',
                'content_with_entities': [],
                'total_entities': 0
            }

    def _process_single_item(self, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        处理单个item的实体检测（用于并发处理）
        """
        block_id = item['block_id']
        content = item['content']

        return self._two_stage_entity_detection(
            content,
            block_id,
            item.get('block_type', 'paragraph')
        )

    def _two_stage_entity_detection(self, content: str, block_id: str, block_type: str) -> List[Dict[str, Any]]:
        """
        两阶段实体检测：regex -> LLM
        
        Args:
            content: 文本内容
            block_id: 块ID
            
        Returns:
            检测到的实体列表
        """
        # 1. 记录原文
        # logger.debug(
        #     "entity.detection.start",
        #     extra={
        #         "payload": {
        #             "block_id": block_id,
        #             "step": "1_original_content",
        #             "original_content": content,
        #             "content_length": len(content),
        #         }
        #     },
        # )
        # logger.debug(f"entity.detection.original_content: \n{content}\n")

        all_entities = []

        # 阶段1: Regex检测
        regex_entities = self.data_masker.entity_extractor.regex_extractor.extract_entities(content)
        for entity in regex_entities:
            entity['detected_by'] = 'regex'
            entity['block_id'] = block_id
            all_entities.append(entity)
        
        # 2. 记录Regex检测结果
        # logger.debug(
        #     "entity.detection.regex_complete",
        #     extra={
        #         "payload": {
        #             "block_id": block_id,
        #             "step": "2_regex_detection",
        #             "regex_entities_count": len(regex_entities),
        #             "regex_entities": [
        #                 {
        #                     "text": entity.get('text'),
        #                     "label": entity.get('label'),
        #                     "start": entity.get('start'),
        #                     "end": entity.get('end'),
        #                     "confidence": entity.get('confidence'),
        #                 }
        #                 for entity in regex_entities
        #             ]
        #         }
        #     },
        # )
        
        # 阶段2: 准备LLM输入（用***替换regex实体）
        masked_for_llm = self._mask_regex_entities_for_llm(content, regex_entities)
        llm_input_content = self._prepare_llm_input(masked_for_llm, block_type)

        # 3. 记录LLM输入内容
        # logger.debug(
        #     "entity.detection.llm_input",
        #     extra={
        #         "payload": {
        #             "block_id": block_id,
        #             "step": "3_llm_input_content",
        #             "llm_input_content": llm_input_content,
        #             "masked_entities_count": len(regex_entities),
        #         }
        #     },
        # )
        # logger.debug(f"entity.detection.llm_input_content: \n{llm_input_content}\n")

        original_llm_entities = []
        # LLM检测 - 直接处理，不分段
        if llm_input_content.strip():  # 只有在还有内容时才调用LLM
            llm_entities = self._extract_entities_direct_llm(llm_input_content)

            # 4. 记录LLM原始输出
            # logger.debug(
            #     "entity.detection.llm_raw_output",
            #     extra={
            #         "payload": {
            #             "block_id": block_id,
            #             "step": "4_llm_raw_output",
            #             "llm_raw_entities": [
            #                 {
            #                     "text": entity.get('text'),
            #                     "label": entity.get('label'),
            #                     "start": entity.get('start'),
            #                     "end": entity.get('end'),
            #                     "confidence": entity.get('confidence'),
            #                 }
            #                 for entity in llm_entities
            #             ]
            #         }
            #     },
            # )

            # 将LLM实体的位置映射回原始文本
            original_llm_entities = self._map_llm_entities_to_original(
                content, llm_input_content, llm_entities, regex_entities
                # content, llm_input_content, llm_entities, []
            )

            # original_llm_entities = llm_entities

            # 5. 记录LLM映射后的结果
            # logger.debug(
            #     "entity.detection.llm_mapped",
            #     extra={
            #         "payload": {
            #             "block_id": block_id,
            #             "step": "5_llm_mapped_entities",
            #             "llm_mapped_entities": [
            #                 {
            #                     "text": entity.get('text'),
            #                     "label": entity.get('label'),
            #                     "start": entity.get('start'),
            #                     "end": entity.get('end'),
            #                     "confidence": entity.get('confidence'),
            #                 }
            #                 for entity in original_llm_entities
            #             ]
            #         }
            #     },
            # )

            for entity in original_llm_entities:
                entity['detected_by'] = 'llm'
                entity['block_id'] = block_id
                all_entities.append(entity)

        # logger.debug(f"_two_stage_entity_detection not deduplicate all_entities: \n{all_entities}\n")
        # 去重和排序
        all_entities = self._deduplicate_entities(all_entities)
        all_entities = self._filter_invalid_entities(all_entities)
        all_entities.sort(key=lambda x: x.get('start', 0))
        # logger.debug(f"_two_stage_entity_detection deduplicate all_entities: \n{all_entities}\n")

        # 6. 记录最终结果汇总（INFO级别 - 生产环境需要）
        # logger.info(
        #     "entity.detection.summary",
        #     extra={
        #         "payload": {
        #             "block_id": block_id,
        #             "total_entities": len(all_entities),
        #             "entities_by_source": {
        #                 "regex": len([e for e in all_entities if e.get('detected_by') == 'regex']),
        #                 "llm": len([e for e in all_entities if e.get('detected_by') == 'llm']),
        #             },
        #             "entities_by_type": {
        #                 label: len([e for e in all_entities if e.get('label') == label])
        #                 for label in set(entity.get('label', 'unknown') for entity in all_entities)
        #             } if all_entities else {}
        #         }
        #     },
        # )

        # 记录详细实体信息（DEBUG级别 - 调试时需要）
        # if all_entities:
        #     logger.info(
        #         "entity.detection.final_details",
        #         extra={
        #             "payload": {
        #                 "block_id": block_id,
        #                 "step": "6_final_entities",
        #                 "final_entities": [
        #                     {
        #                         "text": entity.get('text'),
        #                         "label": entity.get('label'),
        #                         "start": entity.get('start'),
        #                         "end": entity.get('end'),
        #                         "confidence": entity.get('confidence'),
        #                         "detected_by": entity.get('detected_by'),
        #                     }
        #                     for entity in all_entities
        #                 ]
        #             }
        #         },
        #     )

        return all_entities

    def _filter_invalid_entities(self, entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        过滤掉明显无效的实体（例如仅包含表头文字的金额字段）
        """
        if not entities:
            return entities

        filtered: List[Dict[str, Any]] = []
        currency_symbols = {'$', '¥', '￥', '£', '€', '₩', '₹', '₽'}

        for entity in entities:
            label = entity.get('label')
            text = (entity.get('text') or '').strip()

            if not text:
                continue

            if label == 'amount':
                has_digit = any(ch.isdigit() for ch in text)
                has_currency = any(ch in currency_symbols for ch in text)
                chinese_numeric_chars = set("零壹贰叁肆伍陆柒捌玖拾佰仟万億亿兆角分厘毫元圆圓块塊整")
                has_chinese_numeric = any(ch in chinese_numeric_chars for ch in text)
                lower_text = text.lower()
                currency_keywords = (
                    "rmb", "renminbi", "usd", "sgd", "hkd", "cny", "aud", "cad", "eur",
                    "gbp", "jpy", "myr", "thb", "inr", "idr", "vnd", "php", "dollars",
                    "dollar", "yuan", "yen", "pounds", "euro", "ringgit"
                )
                english_number_words = {
                    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
                    "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty",
                    "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
                    "billion", "trillion", "only", "and"
                }
                tokens = re.findall(r"[a-zA-Z]+", lower_text)
                has_currency_keyword = any(keyword in lower_text for keyword in currency_keywords)
                has_english_number_word = any(token in english_number_words for token in tokens)
                if not (has_digit or has_currency or has_chinese_numeric or (has_currency_keyword and has_english_number_word)):
                    logger.debug(
                        "filter.entity.skipped",
                        extra={
                            "payload": {
                                "reason": "amount_without_numeric",
                                "text": text,
                                "label": label,
                            }
                        },
                    )
                    continue

            if label == 'email':
                lower_text = text.lower()
                if '@' not in text or lower_text in {'email', 'e-mail'}:
                    logger.debug(
                        "filter.entity.skipped",
                        extra={
                            "payload": {
                                "reason": "email_without_address",
                                "text": text,
                                "label": label,
                            }
                        },
                    )
                    continue

            if label in {'address', 'wallet_address'}:
                if not self._looks_like_address(text, label):
                    logger.debug(
                        "filter.entity.skipped",
                        extra={
                            "payload": {
                                "reason": "address_not_structured",
                                "text": text,
                                "label": label,
                            }
                        },
                    )
                    continue

            filtered.append(entity)

        return filtered

    def _looks_like_address(self, text: str, label: str) -> bool:
        """
        判断文本是否像真实的地址/钱包地址，避免将纯标签误判为实体
        """
        if not text:
            return False

        stripped = text.replace("\n", " ").strip()
        if len(stripped) < 8:
            return False

        has_digit = any(ch.isdigit() for ch in stripped)
        has_letter = any(ch.isalpha() for ch in stripped)
        has_delimiter = any(ch in {',', ';', '#', '-', '/', '\\'} for ch in stripped)

        if label == 'wallet_address':
            alnum_ratio = sum(ch.isalnum() for ch in stripped) / len(stripped)
            return has_letter and has_digit and alnum_ratio > 0.6 and len(stripped.replace(' ', '')) >= 12

        return (has_digit and has_letter) or has_delimiter

    def _mask_regex_entities_for_llm(self, content: str, regex_entities: List[Dict[str, Any]]) -> str:
        """
        用***替换regex检测到的实体，为LLM准备输入
        """
        masked_content = content
        for entity in regex_entities:
            original_text = entity.get('text', '')
            if original_text:
                mask_token = '*' * len(original_text)
                masked_content = masked_content.replace(original_text, mask_token)

        return masked_content

    def _prepare_llm_input(self, content: str, block_type: str) -> str:
        """
        根据块类型准备要送入 LLM 的文本
        """
        if not content:
            return content

        normalized = content.replace("\r\n", "\n")
        normalized = self._compact_field_separators(normalized)
        if block_type == "table":
            return normalized

        return normalized.replace("\n", " <BR> ")

    def _compact_field_separators(self, text: str) -> str:
        """将换行拆开的字段名与值重新合并，便于 LLM 识别。"""
        if not text:
            return text

        # 例如 "Registered Address\n: ..." -> "Registered Address: ..."
        text = re.sub(r"([^\s:：,，]{2,50})\s*(?:\r?\n)+\s*([:：,，])\s*", r"\1\2 ", text)

        # 例如 "Registered Address:\nvalue" -> "Registered Address: value"
        text = re.sub(r"([:：,，])\s*(?:\r?\n)+\s*", r"\1 ", text)

        return text

    def _map_llm_entities_to_original(self, original_content: str, llm_input: str,
                                      llm_entities: List[Dict[str, Any]],
                                      regex_entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        将LLM在masked文本中检测到的实体位置映射回原始文本。
        支持同一实体文本在原始文档中出现多次的情况。
        """
        original_entities = []

        # 预处理：将 regex 实体按位置排序，方便后续二分查找或快速判断重叠（可选优化）
        # 这里为了简单清晰，维持原有的遍历判断

        # 预先计算一个 normalized_content 用于方法2的匹配
        # 假设 LLM 输出的文本把 \n 变成了空格，我们也把原文这么变，长度保持一致
        normalized_original_content = original_content.replace('\n', ' ')

        for llm_entity in llm_entities:
            llm_text = llm_entity.get('text', '')
            if not llm_text:
                continue

            # 处理 LLM 可能返回的特殊换行标记
            search_text = llm_text.replace('<BR>', '\n')

            # 用于存储当前 llm_entity 对应的所有匹配位置 (start, end, actual_text)
            found_positions = []

            # === 策略 1: 直接在原始内容中查找 ===
            start_idx = 0
            while True:
                idx = original_content.find(search_text, start_idx)
                if idx == -1:
                    break

                # 记录匹配
                found_positions.append((idx, idx + len(search_text), original_content[idx:idx + len(search_text)]))
                # 移动指针，继续查找下一个
                start_idx = idx + len(search_text)

            # === 策略 2: 如果策略1没找到，尝试在 normalized 内容中查找 ===
            # (处理跨行实体被 LLM 识别为单行的情况)
            if not found_positions:
                search_text_normalized = search_text.replace('\n', ' ')
                start_idx = 0
                while True:
                    idx = normalized_original_content.find(search_text_normalized, start_idx)
                    if idx == -1:
                        break

                    # 注意：因为只是 \n 替换为空格，长度不变，索引是通用的
                    # 我们可以直接用 idx 去原始字符串里截取，得到包含 \n 的原始文本
                    actual_text = original_content[idx: idx + len(search_text_normalized)]

                    found_positions.append((idx, idx + len(search_text_normalized), actual_text))
                    start_idx = idx + len(search_text_normalized)

            # === 将找到的所有位置转换为实体对象 ===
            for start, end, actual_text in found_positions:
                # 检查重叠
                overlaps = False
                for regex_entity in regex_entities:
                    regex_start = regex_entity.get('start', 0)
                    regex_end = regex_entity.get('end', 0)
                    # 判断区间重叠: max(start1, start2) < min(end1, end2)
                    if max(start, regex_start) < min(end, regex_end):
                        overlaps = True
                        break

                if not overlaps:
                    # 构造新实体
                    mapped_entity = llm_entity.copy()
                    mapped_entity['start'] = start
                    mapped_entity['end'] = end
                    mapped_entity['text'] = actual_text  # 使用包含原始换行符的文本

                    # 避免重复添加完全相同的实体 (位置和类型都一样)
                    # 这是一个简单的去重检查
                    is_duplicate = False
                    for existing in original_entities:
                        if (existing['start'] == start and
                                existing['end'] == end and
                                existing.get('label') == mapped_entity.get('label')):
                            is_duplicate = True
                            break

                    if not is_duplicate:
                        original_entities.append(mapped_entity)

        return original_entities

    def _deduplicate_entities(self, entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        去除重复的实体
        """
        seen = set()
        unique_entities = []

        for entity in entities:
            # 使用(start, end, text)作为唯一标识
            key = (entity.get('start'), entity.get('end'), entity.get('text'))
            if key not in seen:
                seen.add(key)
                unique_entities.append(entity)

        return unique_entities


    # 假设 logger 已经在外部定义

    def _extract_entities_direct_llm(self, content: str) -> List[Dict[str, Any]]:
        """
        直接调用LLM提取实体，不分段处理
        增加重试机制：失败后最多重试3次
        """
        llm_content = content

        # 1. 内容预处理
        if len(llm_content) > self.max_llm_length:
            llm_content = llm_content[:self.max_llm_length]
            logger.warning(f"Content truncated to {self.max_llm_length} characters for LLM processing")

        llm_extractor = self.data_masker.entity_extractor.llm_extractor
        # logger.debug(f"_extract_entities_direct_llm llm_content: \n{llm_content}\n")

        # 2. 构建 Prompt (只需构建一次)
        prompt = llm_extractor.prompt_template.format(
            text=llm_content,
            # segment_id="direct_call",
            # label_options=", ".join(llm_extractor.label_options)
        )
        # logger.debug(f"_extract_entities_direct_llm prompt: \n{prompt}\n")

        # 3. 定义重试参数
        max_retries = 3
        retry_delay = 30  # 初始等待时间(秒)

        # 4. 循环重试逻辑
        for attempt in range(1, max_retries + 1):
            try:
                # 调用 LLM
                raw_entities = llm_extractor._call_llm(prompt)
                logger.info(f"Raw entities: \n{raw_entities}\n")

                # 标准化实体
                normalized_entities = []
                for entity in raw_entities:
                    normalized = llm_extractor._normalise_llm_entity(entity, llm_content, 0)
                    if normalized:
                        normalized_entities.extend(normalized)

                # # 记录日志并返回结果
                # if normalized_entities:
                #     logger.debug(
                #         "llm.direct.entities",
                #         extra={
                #             "payload": {
                #                 "entities": normalized_entities,
                #                 "preview": llm_content[:120],
                #             }
                #         },
                #     )

                # 成功获取结果，直接返回
                return normalized_entities
            except Exception as e:
                logger.warning(f"Direct LLM call failed (Attempt {attempt}/{max_retries}): {e}")

                # 如果不是最后一次尝试，则等待一段时间后重试
                if attempt < max_retries:
                    time.sleep(retry_delay)
                    retry_delay *= 2  # 指数退避：等待时间翻倍 (1s -> 2s -> 4s)
                else:
                    # 最后一次尝试也失败，记录错误日志
                    logger.error(f"Direct LLM call failed after {max_retries} attempts. Giving up.")

        # 所有重试均失败，返回空列表
        return []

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
