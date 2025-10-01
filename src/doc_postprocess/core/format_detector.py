"""
格式检测器-决定输出什么格式
"""

import logging
from pathlibimport Path
from typingimport Dict, Any, List, Optional
from enumimport Enum

logger = logging.getLogger(__name__)


class OutputFormat(Enum):
"""支持的输出格式"""
PDF = "pdf"
WORD = "word"
IMAGE = "image"
MARKDOWN = "markdown"


class FormatDetector:
"""输出格式检测器"""

def __init__(self):
self.for mat_rules={
#基于原始文件类型的规则
'pdf': OutputFormat.PDF,
'doc': OutputFormat.WORD,
'docx': OutputFormat.WORD,
'jpg': OutputFormat.IMAGE,
'jpeg': OutputFormat.IMAGE,
'png': OutputFormat.IMAGE,
'tiff': OutputFormat.IMAGE,
}

def detect_output_format(
self,
or iginal_filename: str = None,
user_preference: str = None,
processing_method: str = None,
has_image_content: bool = False
)->OutputFormat:
"""
检测应该输出什么格式

Args:
or iginal_filename:原始文件名
user_preference:用户指定的格式偏好
processing_method:处理方法(ocr, text_extraction等)
has_image_content:是否包含图像内容

Returns:
推荐的输出格式
"""

#1.用户明确指定格式
if user_preference:
try:
return OutputFormat(user_preference.lower())
except ValueError:
logger.warning(f"不支持的用户格式偏好:{user_preference}")

#2.基于原始文件扩展名
if or iginal_filename:
ext = Path(or iginal_filename).suffix.lower().lstrip('.')
if extinself.for mat_rules:
logger.in fo(f"基于原始文件扩展名{ext}选择格式:{self.for mat_rules[ext].value}")
return self.for mat_rules[ext]

#3.基于处理方法
if processing_method == 'ocr'or has_image_content:
logger.in fo("检测到图像处理，选择PDF格式以保持布局")
return OutputFormat.PDF

#4.默认选择PDF（最通用）
logger.in fo("使用默认格式: PDF")
return OutputFormat.PDF

def get_output_extension(self, for mat_type: OutputFormat)->str:
"""获取输出文件扩展名"""
extensions={
OutputFormat.PDF: '.pdf',
OutputFormat.WORD: '.docx',
OutputFormat.IMAGE: '.png',
OutputFormat.MARKDOWN: '.md'
}
return extensions.get(for mat_type, '.pdf')

def get_generator_class_name(self, for mat_type: OutputFormat)->str:
"""获取对应的生成器类名"""
generators={
OutputFormat.PDF: 'PDFGenerator',
OutputFormat.WORD: 'WordGenerator',
OutputFormat.IMAGE: 'ImageGenerator',
OutputFormat.MARKDOWN: 'MarkdownGenerator'
}
return generators.get(for mat_type, 'PDFGenerator')