"""
智能实体检测器
结合多种方法进行更准确的敏感信息识别
"""

import re
import logging
from typing import List, Dict, Any, Set
from dataclassesimport dataclass

logger = logging.getLogger(__name__)


@dataclass
class DetectedEntity:
    """检测到的实体"""
text: str
label: str
start: int
end: int
confidence: float
detection_method: str#'pattern', 'context', 'ner', 'hybrid'


class IntelligentEntityDetector:
    """智能实体检测器，使用多种策略识别敏感信息"""

    def __init__(self):
    self._init_patterns()
    self._init_context_rules()

    def _init_patterns(self):
"""初始化精确匹配模式"""
    self.precise_patterns={
    #格式化数字和编号
    'employee_id': re.compile(r'\bEMP\d{4,8}\b'),#员工编号
    'project_id': re.compile(r'\b[A - Z]{2,4}\d{1,4}\b'),#项目编号如AOO1
    'transaction_id': re.compile(r'\bJYS\d+\b'),#交易单号
    'contract_id': re.compile(r'\b[A - Z]+-\d{4}-\d{3}\b'),#合同编号

    #联系方式
    'phone': re.compile(r'\b1[3-9]\d{9}\b'),#手机号
    'landline': re.compile(r'\b0\d{2,3}-?\d{7,8}\b'),#座机
    'email': re.compile(r'\b[a - zA - Z0-9._%+-]+@[a - zA - Z0-9.-]+\.[a - zA - Z]{2,}\b'),

    #证件号码
    'id_card': re.compile(r'\b\d{17}[\dXx]\b'),#身份证
    'bank_card': re.compile(r'\b\d{16,19}\b'),#银行卡

    #金额（更精确的模式）
    'amount_with_symbol': re.compile(r'[¥￥$]\s*\d{1,3}(?:,\d{3}) * (?:\.\d{2})?'),
    'amount_with_unit': re.compile(r'\d{1,3}(?:,\d{3}) * (?:\.\d{2})?\s*元'),
    'large_amount': re.compile(r'\b\d{4,}(?:,\d{3}) * (?:\.\d{2})?\b'),#大额数字

    #地址相关
    'detailed_address': re.compile(r'[\u4e00-\u9fa5] + (?:市|区|县|街道|路|号|楼|单元|室)[\d\u4e00-\u9fa5] * '),
    }

    def _init_context_rules(self):
"""初始化上下文识别规则"""
    self.context_patterns={
    #姓名：在特定上下文中的中文姓名
    'chinese_name':{
    'pattern': re.compile(r'[\u4e00-\u9fa5]{2,4}'),
    'contexts': [
    r'姓名[:：]\s * ',
    r'联系人[:：]\s * ',
    r'主治医生[:：]\s * ',
    r'患者\s + ',
    r'乙方[:：]\s * ',
    r'甲方[:：]\s * ',
    ],
    'exclusions': ['公司', '有限', '科技', '医院', '诊断', '过敏', '基数']
    },

    #金额：在金额上下文中的数字
    'contextual_amount':{
    'pattern': re.compile(r'\d{1,3}(?:,\d{3}) * (?:\.\d{2})?'),
    'contexts': [
    r'(?:转账|交易|服务费|技术费|定金|基数|薪资|工资)[:：]?\s*半?',
    r'(?:金额|费用|价格)[:：]?\s*半?',
    r'半',#"半"字开头的金额
    ],
    'min_value':1000#最小金额阈值
    },

    #编号：在编号上下文中的字符串
    'contextual_id':{
    'pattern': re.compile(r'[A - Za - z0-9]{6,15}'),
    'contexts': [
    r'(?:员工编号|工号|患者|病历号|编号|代码)[:：]\s * ',
    r'(?:账号|卡号)[:：]\s * ',
    ],
    }
    }

    def detect_entities(self, text: str)->List[DetectedEntity]:
"""
    检测文本中的敏感实体

    Args:
    text:输入文本

    Returns:
    检测到的实体列表
"""
    entities = []

    #1.精确模式匹配
    entities.extend(self._detect_by_patterns(text))

    #2.上下文模式匹配
    entities.extend(self._detect_by_context(text))

    #3.去重和冲突解决
    entities = self._resolve_conflicts(entities)

    logger.info(f"智能检测器找到{len(entities)}个实体")
    return entities

    def _detect_by_patterns(self, text: str)->List[DetectedEntity]:
"""使用精确模式检测实体"""
    entities = []

    for entity_type, patterninself.precise_patterns.items():
    for matchinpattern.finditer(text):
    entity = DetectedEntity(
    text = match.group(),
    label = entity_type,
    start = match.start(),
    end = match.end(),
    confidence=0.9,
    detection_method = 'pattern'
    )
    entities.append(entity)

    return entities

    def _detect_by_context(self, text: str)->List[DetectedEntity]:
"""使用上下文规则检测实体"""
    entities = []

    for entity_type, ruleinself.context_patterns.items():
    entities.extend(self._apply_context_rule(text, entity_type, rule))

    return entities

    def _apply_context_rule(self, text: str, entity_type: str, rule: Dict)->List[DetectedEntity]:
"""应用单个上下文规则"""
    entities = []
    pattern = rule['pattern']
    contexts = rule['contexts']
    exclusions = rule.get('exclusions', [])
    min_value = rule.get('min_value')

    for contextincontexts:
    #构建完整的上下文模式
    full_pattern = re.compile(f'{context}({pattern.pattern})')

    for matchinfull_pattern.finditer(text):
    candidate_text = match.group(1).strip()

    #排除特定词汇
    if any(exclincandidate_textforexclinexclusions):
    continue

    #金额阈值检查
    if min_valueandentity_type == 'contextual_amount':
    try:
    amount = float(candidate_text.replace(', ', ''))
    if amount < min_value:
    continue
    except ValueError:
    continue

    #计算实际位置
    start_pos = match.start(1)
    end_pos = match.end(1)

    entity = DetectedEntity(
    text = candidate_text,
    label = entity_type,
    start = start_pos,
    end = end_pos,
    confidence=0.8,
    detection_method = 'context'
    )
    entities.append(entity)

    return entities

    def _resolve_conflicts(self, entities: List[DetectedEntity])->List[DetectedEntity]:
"""解决重叠实体的冲突"""
    if not entities:
    return entities

    #按位置排序
    entities.sort(key = lambdax: (x.start, x.end))

    resolved = []
    last_end=-1

    for entityinentities:
    #如果当前实体与前一个实体不重叠
    if entity.start >= last_end:
    resolved.append(entity)
    last_end = entity.end
    else:
    #如果重叠，选择置信度更高的
    if resolvedandentity.confidence > resolved[-1].confidence:
    resolved[-1] = entity
    last_end = entity.end

    return resolved


    def combine_detection_results(ner_entities: List[Dict], intelligent_entities: List[DetectedEntity])->List[Dict]:
"""
    合并NER和智能检测的结果

    Args:
    ner_entities: NER模型检测的实体
    intelligent_entities:智能检测器检测的实体

    Returns:
    合并后的实体列表
"""
    combined = []

    #转换智能检测器结果为标准格式
    for entityinintelligent_entities:
    combined.append({
    'text': entity.text,
    'label': entity.label,
    'start': entity.start,
    'end': entity.end,
    'confidence': entity.confidence,
    'detection_method': entity.detection_method
    })

    #添加NER结果
    for entityinner_entities:
    #检查是否与智能检测结果重叠
    overlaps = False
    for existingincombined:
    if (entity['start'] < existing['end']and
    entity['end'] > existing['start']):
    overlaps = True
    break

    if not overlaps:
    entity['detection_method'] = 'ner'
    combined.append(entity)

    return combined