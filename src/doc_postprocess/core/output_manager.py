"""
输出管理器 - 统一的文档后处理输出管理
"""

import logging
from pathlib import Path
from typing import Dict, Any

from src.core.schemas import MaskingResult
from .format_detector import FormatDetector, OutputFormat
from ..pdf.generator import PDFGenerator
from ..docx.generator import DOCXGenerator
from ..docx.native_writer import DocxNativeWriter
from ..image.generator import ImageGenerator
from ..pptx.generator import PPTXGenerator
from ..pptx.native_writer import PptxNativeWriter

logger = logging.getLogger(__name__)


class OutputManager:
    """文档后处理输出管理器"""

    def __init__(self, output_base_dir: Path, upload_base_dir: Path):
        """
        初始化输出生成器

        Args:
            output_base_dir: 输出根目录
            upload_base_dir: 上传文件根目录，用于图像后处理回读原始文件
        """
        self.output_base_dir = Path(output_base_dir)
        self.output_base_dir.mkdir(parents=True, exist_ok=True)
        self.upload_base_dir = Path(upload_base_dir)
        self.upload_base_dir.mkdir(parents=True, exist_ok=True)

        # 初始化格式检测器
        self.format_detector = FormatDetector()

        # 初始化文档生成器
        self.generators = {
            OutputFormat.PDF: PDFGenerator(self.output_base_dir),
            OutputFormat.WORD: DOCXGenerator(self.output_base_dir),
            OutputFormat.IMAGE: ImageGenerator(self.output_base_dir,self.upload_base_dir),
            OutputFormat.PPTX: PPTXGenerator(self.output_base_dir),
        }
        self.docx_native_writer = DocxNativeWriter(self.output_base_dir)
        self.pptx_native_writer = PptxNativeWriter(self.output_base_dir)



    def generate_outputs(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        user_format_preference: str = None
        ) -> Dict[str, Any]:
        """
        生成输出文件

        Args:
            masking_result: 脱敏结果
            file_id: 文件ID
            original_filename: 原始文件名
            user_format_preference: 用户格式偏好

        Returns:
            输出文件信息
        """
        try:
            # 1. 检测输出格式
            output_format = self.format_detector.detect_output_format(
                original_filename=original_filename,
                user_preference=user_format_preference,
                processing_method=masking_result.document_info.get('processing_method'),
                has_image_content=self._has_image_content(masking_result)
            )

            # 2. 针对DOCX原地脱敏的特殊处理
            if (
                output_format == OutputFormat.WORD and
                masking_result.document_info.get('processing_method') == 'docx' and
                masking_result.document_info.get('docx_document') is not None
            ):
                native_path = self.docx_native_writer.write(masking_result, file_id, original_filename)
                doc_suffix = native_path.suffix.lstrip(".").lower() or output_format.value
                logger.info("使用DOCX原始文档作为输出")
                return {
                    "masked_document": native_path.name,
                    "document_type": doc_suffix,
                    "output_path": str(native_path),
                    "output_format": "native"
                }

            if (
                output_format == OutputFormat.PPTX and
                masking_result.document_info.get('processing_method') == 'pptx' and
                masking_result.document_info.get('pptx_presentation') is not None
            ):
                native_path = self.pptx_native_writer.write(masking_result, file_id, original_filename)
                ppt_suffix = native_path.suffix.lstrip(".").lower() or output_format.value
                logger.info("使用PPTX原始文档作为输出")
                return {
                    "masked_document": native_path.name,
                    "document_type": ppt_suffix,
                    "output_path": str(native_path),
                    "output_format": "native"
                }

            # 3. 选择对应的生成器
            generator = self.generators.get(output_format)
            if not generator:
                logger.warning(f"不支持的输出格式:{output_format}, 使用PDF格式")
                generator = self.generators[OutputFormat.PDF]
                output_format = OutputFormat.PDF

            # 4. 生成文档
            generator_result = generator.generate(
                masking_result=masking_result,
                file_id=file_id,
                original_filename=original_filename
            )

            # 5. 处理生成结果
            if output_format == OutputFormat.IMAGE:
                # 图像生成器返回字典格式{image: Path, markdown: Path}
                if isinstance(generator_result, dict):
                    output_info = {
                        "masked_document": generator_result["image"].name,
                        "masked_document_path": str(generator_result["image"]),
                        "markdown_document": generator_result["markdown"].name,
                        "markdown_document_path": str(generator_result["markdown"]),
                        "document_type": output_format.value,
                        "output_format": "dual"  # 标识为双文件输出
                    }

                    mask_report = generator_result.get("mask_report")
                    if mask_report:
                        output_info["mask_report"] = mask_report.name
                        output_info["mask_report_path"] = str(mask_report)
                else:
                    # 降级处理，如果返回的是单个路径
                    output_info = {
                        "masked_document": generator_result.name,
                        "document_type": output_format.value,
                        "output_path": str(generator_result)
                    }
            else:
                # 其他生成器返回单个Path对象
                output_info = {
                    "masked_document": generator_result.name,
                    "document_type": output_format.value,
                    "output_path": str(generator_result)
                }

            logger.info(f"输出生成完成，文件ID:{file_id}, 格式:{output_format.value}")
            if output_format == OutputFormat.IMAGE and isinstance(generator_result, dict):
                logger.info(f"输出文件:图像={generator_result['image']}, MD={generator_result['markdown']}")
            else:
                logger.info(f"输出文件:{generator_result}")

            return output_info

        except Exception as e:
            logger.error(f"输出生成失败:{str(e)}")
            raise



    def _has_image_content(self, masking_result: MaskingResult) -> bool:
        """检查是否包含图像内容"""
        return any(
            getattr(block, 'processing_type', 'text') == 'image'
            for block in masking_result.masked_blocks
        )
