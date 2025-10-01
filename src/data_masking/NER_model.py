"""
命名实体识别模块
使用ModelScope平台的NER模型识别中文文本中的敏感信息
"""

import logging
import re
from typing import List, Dict, Any, Tuple
from modelscope import AutoTokenizer, AutoModelForTokenClassification
from modelscope.pipelines import pipeline
from modelscope.utils.constant import Tasks
import torch

logger = logging.getLogger(__name__)


class NERModel:
    """命名实体识别模型类"""
    
    def __init__(self, model_name: str = "iic/nlp_raner_named_entity_recognition_chinese_base_generic"):
        """
        初始化NER模型

        Args:
            model_name: 模型名称
        """
        self.model_name = model_name
        self.model = None
        self.tokenizer = None
        self.nlp_pipeline = None
        self._load_model()
    
    def _load_model(self):
        """加载NER模型（带容错处理）"""
        try:
            logger.info(f"正在加载NER模型: {self.model_name}")

            # 设备选择逻辑 - ModelScope支持的设备参数
            import os
            force_device = os.getenv("TORCH_DEVICE", "auto").lower()

            # 调试当前系统设备支持情况
            print(f"🔍 设备检测: ")
            print(f"🔍 torch.backends.mps.is_available(): {torch.backends.mps.is_available()}")
            print(f"🔍 torch.cuda.is_available(): {torch.cuda.is_available()}")
            print(f"🔍 TORCH_DEVICE环境变量: {force_device}")
            logger.info(f"🔍 设备检测: ")
            logger.info(f"🔍 torch.backends.mps.is_available(): {torch.backends.mps.is_available()}")
            logger.info(f"🔍 torch.cuda.is_available(): {torch.cuda.is_available()}")
            logger.info(f"🔍 TORCH_DEVICE环境变量: {force_device}")

            # 根据ModelScope文档，支持的设备参数：cpu, cuda, gpu, gpu: X, cuda: X
            if force_device == "cpu":
                device = "cpu"
                print("强制使用CPU运行")
                logger.info("强制使用CPU运行")
            elif force_device in ["mps", "gpu"]:
                if torch.backends.mps.is_available():
                    # ModelScope使用"gpu"表示GPU加速，会自动选择可用的GPU
                    device = "gpu"
                    print("强制使用Apple Silicon GPU (MPS)加速 - 使用device = gpu")
                    logger.info("强制使用Apple Silicon GPU (MPS)加速 - 使用device = gpu")
                else:
                    device = "cpu"
                    print("MPS不可用，回退到CPU")
                    logger.warning("MPS不可用，回退到CPU")
            elif force_device == "cuda" and torch.cuda.is_available():
                device = "cuda"
                print("强制使用CUDA GPU加速")
                logger.info("强制使用CUDA GPU加速")
            else:
                # 自动选择最佳设备
                if torch.backends.mps.is_available():
                    device = "gpu"  # ModelScope用gpu表示GPU加速
                    print("自动选择: 使用Apple Silicon GPU (MPS)加速")
                    logger.info("自动选择: 使用Apple Silicon GPU (MPS)加速")
                elif torch.cuda.is_available():
                    device = "cuda"
                    print("自动选择: 使用CUDA GPU加速")
                    logger.info("自动选择: 使用CUDA GPU加速")
                else:
                    device = "cpu"
                    print("自动选择: 使用CPU运行")
                    logger.info("自动选择: 使用CPU运行")

            # 使用ModelScope的pipeline加载NER模型
            print(f"🔍 尝试创建ModelScope pipeline，设备: {device}")
            logger.info(f"🔍 尝试创建ModelScope pipeline，设备: {device}")

            self.nlp_pipeline = pipeline(
                Tasks.named_entity_recognition,
                self.model_name,
                device = device
            )

            print(f"✅ NER模型加载成功，使用设备: {device}")
            logger.info(f"✅ NER模型加载成功，使用设备: {device}")

        except Exception as e:
            logger.error(f"NER模型加载失败: {str(e)}")
            logger.warning("将使用规则匹配作为备用方案")
            self.model = None
            self.tokenizer = None
            self.nlp_pipeline = None
    
    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        """
        从文本中提取命名实体

        Args:
            text: 输入文本

        Returns:
            实体列表，每个实体包含text、label、start、end等信息
        """
        if not text or not text.strip():
            return []

        # 如果NER模型未加载，返回空列表（将由正则表达式处理）
        if self.nlp_pipeline is None:
            logger.info("NER模型未可用，跳过NER实体识别")
            return []

        try:
            # 对长文本进行分块处理
            max_length = 512
            entities = []

            # 按句子分割文本
            sentences = self._split_text(text, max_length)

            current_pos = 0
            for sentence in sentences:
                if not sentence.strip():
                    current_pos += len(sentence) + 1
                    continue

                # 使用NER模型识别实体
                sentence_entities = self.nlp_pipeline(sentence)

                # 处理ModelScope NER模型的输出
                print(f"🔍 === NER模型输出处理 ===")
                print(f"输入: {sentence}")
                print(f"原始返回: {sentence_entities}")

                # ModelScope输出格式处理
                processed_entities = self._process_modelscope_output(sentence_entities, sentence)

                print(f"处理后实体: {processed_entities}")
                print("=" * 50)

                # 调整实体位置
                for entity in processed_entities:
                    entity['start'] += current_pos
                    entity['end'] += current_pos
                    entities.append(entity)

                current_pos += len(sentence) + 1

            # 去重
            entities = self._deduplicate_entities(entities)

            logger.info(f"从文本中识别出 {len(entities)} 个实体")
            return entities

        except Exception as e:
            logger.error(f"实体识别失败: {str(e)}")
            return []
    
    def _split_text(self, text: str, max_length: int) -> List[str]:
        """
        将长文本分割为较短的句子
        
        Args:
            text: 输入文本
            max_length: 最大长度
            
        Returns:
            分割后的句子列表
        """
        # 按标点符号分割
        sentences = re.split(r'[。！？；\n]', text)
        
        result = []
        current_sentence = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            # 如果当前句子加上新句子超过最大长度，先保存当前句子
            if len(current_sentence) + len(sentence) > max_length and current_sentence:
                result.append(current_sentence)
                current_sentence = sentence
            else:
                current_sentence += sentence + "。"
        
        # 添加最后一个句子
        if current_sentence:
            result.append(current_sentence)
        
        return result

    def _process_modelscope_output(self, model_output, original_text: str) -> List[Dict[str, Any]]:
        """
        处理ModelScope NER模型的输出格式

        Args:
            model_output: ModelScope模型的原始输出
            original_text: 原始输入文本

        Returns:
            标准化的实体列表
        """
        entities = []

        try:
            # ModelScope输出通常是字典格式，包含'output'字段
            if is_instance(model_output, dict) and 'output' in model_output:
                output_data = model_output['output']
            else:
                output_data = model_output

            # 处理不同的输出格式
            if is_instance(output_data, list):
                for item in output_data:
                    if is_instance(item, dict):
                        entity = self._normalize_entity_format(item, original_text)
                        if entity and self._is_valid_entity(entity, original_text):
                            entities.append(entity)
            elif is_instance(output_data, dict):
                # 如果输出是单个字典，尝试提取实体信息
                entity = self._normalize_entity_format(output_data, original_text)
                if entity and self._is_valid_entity(entity, original_text):
                    entities.append(entity)

        except Exception as e:
            logger.warning(f"处理ModelScope输出时出错: {str(e)}")

        return entities

    def _normalize_entity_format(self, entity_data: Dict, original_text: str) -> Dict[str, Any]:
        """
        标准化实体格式

        Args:
            entity_data: 原始实体数据
            original_text: 原始文本

        Returns:
            标准化的实体字典
        """
        # 提取实体文本
        text = (entity_data.get('span') or
               entity_data.get('word') or
               entity_data.get('text') or
               entity_data.get('entity', ''))

        # 提取实体类型
        label = (entity_data.get('type') or
                entity_data.get('label') or
                entity_data.get('entity_group') or
                entity_data.get('entity_type', 'UNKNOWN'))

        # 提取位置信息
        start = entity_data.get('start', -1)
        end = entity_data.get('end', -1)

        # 如果没有位置信息，尝试在原文中查找
        if start == -1 or end == -1:
            if text and text in original_text:
                start = original_text.find(text)
                end = start + len(text)

        # 提取置信度
        score = entity_data.get('score', entity_data.get('confidence', 0.0))

        return {
            'text': str(text).strip(),
            'label': str(label),
            'start': start,
            'end': end,
            'confidence': float(score) if score is not None else 0.0
        }

    def _is_valid_entity(self, entity: Dict[str, Any], original_text: str) -> bool:
        """
        验证实体是否有效

        Args:
            entity: 实体字典
            original_text: 原始文本

        Returns:
            是否为有效实体
        """
        text = entity.get('text', '')

        # 基本验证
        if not text or len(text.strip()) == 0:
            return False

        # 过滤单字符（除非是有意义的单字符）
        if len(text) == 1 and text in '，。：；！？、()（）[]【】{}｛｝""\'\'':
            return False

        # 过滤低置信度
        if entity.get('confidence', 0) < 0.3:
            return False

        # 验证位置信息
        start = entity.get('start', -1)
        end = entity.get('end', -1)
        if start >= 0 and end > start and end <= len(original_text):
            # 验证提取的文本是否与原文匹配
            extracted_text = original_text[start: end]
            if extracted_text.strip() == text.strip():
                return True

        return False
    
    def _deduplicate_entities(self, entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        去重实体，保留位置最靠前的实体
        
        Args:
            entities: 实体列表
            
        Returns:
            去重后的实体列表
        """
        seen_entities = set()
        unique_entities = []
        
        # 按位置排序
        entities.sort(key = lambda x: x['start'])
        
        for entity in entities:
            # 创建实体的唯一标识
            entity_key = (entity['text'], entity['label'])
            
            if entity_key not in seen_entities:
                seen_entities.add(entity_key)
                unique_entities.append(entity)

        return unique_entities

    def _save_ner_debug_info(self, sentence: str, entities: List[Dict[str, Any]]):
        """
        保存NER调试信息到文件

        Args:
            sentence: 输入句子
            entities: 识别到的实体列表
        """
        import os
        import json
        from datetime import datetime

        try:
            # 创建调试目录
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            debug_dir = os.path.join(project_root, "data", "debug")
            os.makedirs(debug_dir, exist_ok = True)

            # 生成调试文件名（按时间命名避免覆盖）
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            debug_file = os.path.join(debug_dir, f"ner_debug_{timestamp}.json")

            # 清理和转换实体数据，确保可序列化
            cleaned_entities = []
            problematic_entities = []

            for entity in entities:
                # 清理实体数据
                cleaned_entity = {}
                for key, value in entity.items():
                    if value is None:
                        cleaned_entity[key] = None
                    elif is_instance(value, (int, float)):
                        # 处理可能的NaN或inf值
                        if str(value) in ['nan', 'in f', '-in f']:
                            cleaned_entity[key] = str(value)
                        else:
                            cleaned_entity[key] = float(value)
                    else:
                        cleaned_entity[key] = str(value)

                cleaned_entities.append(cleaned_entity)

                # 检查是否是问题实体
                text = str(entity.get('entity', entity.get('word', entity.get('text', ''))))
                score = entity.get('score', 1.0)

                if (len(text) <= 1 or  # 单字符
                    text in '，。：；！？、' or  # 标点符号
                    (score is not None and score < 0.5)):  # 低置信度
                    problematic_entities.append(cleaned_entity)

            # 构建调试数据
            debug_data = {
                "timestamp": datetime.now().isoformat(),
                "in put_sentence": sentence,
                "sentence_length": len(sentence),
                "entities_count": len(entities),
                "raw_model_output": cleaned_entities,
                "problematic_entities": problematic_entities,
                "analysis": {
                    "single_char_entities": [e for e in cleaned_entities if len(str(e.get('entity', e.get('word', e.get('text', ''))))) <= 1],
                    "punctuation_entities": [e for e in cleaned_entities if str(e.get('entity', e.get('word', e.get('text', '')))) in '，。：；！？、'],
                    "low_confidence_entities": [e for e in cleaned_entities if e.get('score') is not None and float(str(e.get('score', 1.0)).replace('nan', '0')) < 0.5]
                }
            }

            # 保存到文件
            with open(debug_file, 'w', encoding='utf-8') as f:
                json.dump(debug_data, f, ensure_ascii=False, indent=2)

            # 控制台提示
            if problematic_entities:
                print(f"⚠️  发现 {len(problematic_entities)} 个可疑实体，详情见: {debug_file}")
            else:
                print(f"📝 NER调试信息已保存: {debug_file}")

        except Exception as e:
            logger.warning(f"保存NER调试信息失败: {str(e)}")
            # 备用方案：直接打印到控制台
            print(f"🔍 NER原始输出: {entities}")

    def get_entity_types(self) -> List[str]:
        """
        获取支持的实体类型
        
        Returns:
            实体类型列表
        """
        # 根据模型文档，这个模型支持以下实体类型
        return [
            'PERSON',      # 人名
            'ORG',         # 机构名
            'LOC',         # 地名
            'GPE',         # 地理政治实体
            'MISC',        # 其他
        ]


class RegexEntityExtractor:
    """基于正则表达式的实体提取器"""
    
    def __init__(self):
        """初始化正则表达式模式"""
        self.patterns = {
            # 基础敏感信息
            'phone': re.compile(r'1[3-9]\d{9}'),  # 手机号
            'landline': re.compile(r'0\d{2,3}-?\d{7,8}'),  # 座机号
            'id_card': re.compile(r'\d{17}[\dXx]'),  # 身份证号
            'bank_card': re.compile(r'\d{16,19}'),  # 银行卡号
            'email': re.compile(r'[a - zA - Z0-9._%+-]+@[a - zA - Z0-9.-]+\.[a - zA - Z]{2,}'),  # 邮箱
            'ipv4': re.compile(r'\b(?: [0-9]{1,3}\.){3}[0-9]{1,3}\b'),  # IPv4地址
            'date': re.compile(r'\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日]?'),  # 日期
            'time': re.compile(r'\d{1,2}:\d{2}(:\d{2})?'),  # 时间
            'money': re.compile(r'[¥$]\d + (?:,\d{3}) * (?:\.\d{2})?'),  # 金额

            # 扩展敏感信息
            'name': re.compile(r'姓名[:：]\s * ([^\s（(]+)'),  # 姓名
            'address': re.compile(r'[住址地址][:：]\s * ([^，,。\n]+)'),  # 地址
            'company': re.compile(r'[公司企业][:：]\s * ([^（(]+)'),  # 公司名称
            'job_number': re.compile(r'[工号员工编号][:：]\s * ([A - Za - z0-9]+)'),  # 工号
            'patient_id': re.compile(r'[患者ID][:：]\s * ([A - Za - z0-9]+)'),  # 患者ID
            'medical_record': re.compile(r'[病历号][:：]\s * ([A - Za - z0-9]+)'),  # 病历号
            'contract_number': re.compile(r'[合同编号][:：]\s * ([A - Za - z0-9-]+)'),  # 合同编号
            'transaction_number': re.compile(r'[交易单号][:：]\s * ([A - Za - z0-9]+)'),  # 交易单号
            'social_credit_code': re.compile(r'[统一社会信用代码][:：]\s * ([A - Za - z0-9]+)'),  # 统一社会信用代码
            'diagnosis': re.compile(r'[诊断结果][:：]\s * ([^（(]+)'),  # 诊断结果
            'allergy': re.compile(r'[过敏史][:：]\s * ([^（(]+)'),  # 过敏史
            'position': re.compile(r'[职位][:：]\s * ([^（(]+)'),  # 职位
            'salary': re.compile(r'[薪资][:：]\s * ([^（(]+)'),  # 薪资
            'emergency_contact': re.compile(r'[紧急联系人][:：]\s * ([^（(]+)'),  # 紧急联系人
            'relationship': re.compile(r'[关系][:：]\s * ([^，,。\n]+)'),  # 关系
            'doctor': re.compile(r'[主治医生][:：]\s * ([^（(]+)'),  # 主治医生
            'legal_person': re.compile(r'[法人][:：]\s * ([^，,。\n]+)'),  # 法人
            'project_name': re.compile(r'[项目][A - Za - z0-9] + '),  # 项目名称
            'building_address': re.compile(r'[号楼单元室][0-9] + '),  # 具体地址信息
        }
    
    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        """
        使用正则表达式提取实体

        Args:
            text: 输入文本

        Returns:
            实体列表
        """
        entities = []

        for entity_type, pattern in self.patterns.items():
            matches = list(pattern.finditer(text))
            if matches:
                print(f"🔍 正则 {entity_type} 匹配到 {len(matches)} 个: {[m.group() for m in matches]}")

            for match in matches:
                # 对于带标签的实体，提取括号内的内容
                if entity_type in ['name', 'address', 'company', 'diagnosis', 'allergy',
                                 'position', 'salary', 'emergency_contact', 'relationship',
                                 'doctor', 'legal_person']:
                    # 提取括号内的内容
                    if match.groups():
                        entity_text = match.group(1).strip()
                        if entity_text:
                            entities.append({
                                'text': entity_text,
                                'label': entity_type,
                                'start': match.start() + match.group().find(entity_text),
                                'end': match.start() + match.group().find(entity_text) + len(entity_text),
                                'confidence': 1.0
                            })
                else:
                    # 对于其他实体，直接使用匹配的文本
                    entities.append({
                        'text': match.group(),
                        'label': entity_type,
                        'start': match.start(),
                        'end': match.end(),
                        'confidence': 1.0
                    })

        if entities:
            print(f"🔍 正则总计找到 {len(entities)} 个实体")
        return entities


class CombinedEntityExtractor:
    """组合实体提取器，结合NER模型和正则表达式"""
    
    def __init__(self, model_name: str = "iic / nlp_raner_named - entity - recognition_chinese - base - generic"):
        """
        初始化组合提取器
        
        Args:
            model_name: NER模型名称
        """
        self.ner_model = NERModel(model_name)
        self.regex_extractor = RegexEntityExtractor()
    
    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        """
        提取所有类型的实体

        Args:
            text: 输入文本

        Returns:
            所有实体的列表
        """
        # 使用NER模型提取命名实体
        ner_entities = self.ner_model.extract_entities(text)

        # 使用正则表达式提取结构化实体
        regex_entities = self.regex_extractor.extract_entities(text)

        # 合并结果
        all_entities = ner_entities + regex_entities

        print(f"🔍 最终结果: NER={len(ner_entities)} + 正则={len(regex_entities)} = 总计{len(all_entities)}")

        # 按位置排序
        all_entities.sort(key = lambda x: x['start'])

        return all_entities


    if __name__ == "__main__":
        # 测试代码
        import sys
    
        if len(sys.argv) != 2:
            print("用法: python NER_model.py <text > ")
            sys.exit(1)
    
        text = sys.argv[1]
    
        # 测试组合提取器
        extractor = CombinedEntityExtractor()
        entities = extractor.extract_entities(text)
    
        print(f"识别出的实体: ")
        for entity in entities:
            print(f"  {entity['text']} -> {entity['label']} (位置: {entity['start']}-{entity['end']})")
