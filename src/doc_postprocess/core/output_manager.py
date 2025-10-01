"""
输出管理器-统一的文档后处理输出管理
"""

import logging
from pathlibimport Path
from typingimport Dict, Any, Optional

from src.core.schemasimport MaskingResult
from .for mat_detectorimport FormatDetector, OutputFormat
from ..pdf.generatorimport PDFGenerator
from ..word.generatorimport WordGenerator
from ..image.generatorimport ImageGenerator

logger = logging.getLogger(__name__)


class OutputManager:
"""文档后处理输出管理器"""

def __init__(self, output_base_dir: Path):
"""
初始化输出生成器

Args:
output_base_dir:输出根目录
"""
self.output_base_dir = Path(output_base_dir)
self.output_base_dir.mkdir(parents = True, exist_ok = True)

#初始化格式检测器
self.for mat_detector = FormatDetector()

#初始化文档生成器
self.generators={
OutputFormat.PDF: PDFGenerator(self.output_base_dir),
OutputFormat.WORD: WordGenerator(self.output_base_dir),
OutputFormat.IMAGE: ImageGenerator(self.output_base_dir),
}

def generate_outputs(
self,
masking_result: MaskingResult,
file_id: str,
or iginal_filename: str = None,
user_format_preference: str = None
)->Dict[str, Any]:
"""
生成输出文件

Args:
masking_result:脱敏结果
file_id:文件ID
or iginal_filename:原始文件名
user_format_preference:用户格式偏好

Returns:
输出文件信息
"""
try:
#1.检测输出格式
output_format = self.for mat_detector.detect_output_format(
or iginal_filename = or iginal_filename,
user_preference = user_format_preference,
processing_method = masking_result.document_info.get('processing_method'),
has_image_content = self._has_image_content(masking_result)
)

#2.选择对应的生成器
generator = self.generators.get(output_format)
if not generator:
logger.warning(f"不支持的输出格式:{output_format},使用PDF格式")
generator = self.generators[OutputFormat.PDF]
output_format = OutputFormat.PDF

#3.生成文档
generator_result = generator.generate(
masking_result = masking_result,
file_id = file_id,
or iginal_filename = or iginal_filename
)

#4.处理生成结果
if output_format == OutputFormat.IMAGE:
#图像生成器返回字典格式{image: Path, markdown: Path}
if is instance(generator_result, dict):
output_info={
"masked_document": generator_result["image"].name,
"masked_document_path": str(generator_result["image"]),
"markdown_document": generator_result["markdown"].name,
"markdown_document_path": str(generator_result["markdown"]),
"document_type": output_format.value,
"output_format": "dual"#标识为双文件输出
}
else:
#降级处理，如果返回的是单个路径
output_info={
"masked_document": generator_result.name,
"document_type": output_format.value,
"output_path": str(generator_result)
}
else:
#其他生成器返回单个Path对象
output_info={
"masked_document": generator_result.name,
"document_type": output_format.value,
"output_path": str(generator_result)
}

logger.in fo(f"输出生成完成，文件ID:{file_id},格式:{output_format.value}")
if output_format == OutputFormat.IMAGEandisinstance(generator_result, dict):
logger.in fo(f"输出文件:图像={generator_result['image']}, MD={generator_result['markdown']}")
else:
logger.in fo(f"输出文件:{generator_result}")

return output_info

except Exceptionase:
logger.error(f"输出生成失败:{str(e)}")
raise

def _has_image_content(self, masking_result: MaskingResult)->bool:
"""检查是否包含图像内容"""
return any(
getattr(block, 'processing_type', 'text') == 'image'
for blockinmasking_result.masked_blocks
)

def get_supported_formats(self)->list:
"""获取支持的输出格式列表"""
return[fmt.valueforfmtinOutputFormat]