"""
基于Docling HTTP API的文档解析器
支持PDF、DOCX、PPTX等多种文档格式
"""

import os
import httpx
import asyncio
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

from ...core.schemas import ParsedDocument, DocumentBlock, ErrorCodes, ErrorResponse

logger = logging.getLogger(__name__)


class DoclingDocumentParser:
    """基于Docling HTTP API的文档解析器"""

    def __init__(self):
        """初始化Docling API客户端"""
        # 根据错误日志，可能需要修正端点路径
        self.api_url = os.getenv("DOCLING_API_URL", "https://ai.antalpha.com/api/v1/docling/v1alpha/convert/file")
        self.api_key = os.getenv("DOCLING_API_KEY", "")

        if not self.api_url:
            logger.warning("DOCLING_API_URL环境变量未设置")
        if not self.api_key:
            logger.warning("DOCLING_API_KEY环境变量未设置")

        self.timeout = httpx.Timeout(300.0)  # 5分钟超时
        self.max_retries = 3
        self.follow_redirects = True  # 启用重定向跟踪

    async def parse_document(self, file_path: str) -> ParsedDocument:
        """
        通过HTTP API调用Docling服务解析文档

        Args:
            file_path: 本地文件路径

        Returns:
            ParsedDocument: 标准化解析结果
        """
        if not self.api_url or not self.api_key:
            raise Exception("Docling API配置不完整，请检查DOCLING_API_URL和DOCLING_API_KEY环境变量")

        try:
            # 1. 准备API请求
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=self.follow_redirects
            ) as client:
                # 读取文件
                if not os.path.exists(file_path):
                    raise FileNotFoundError(f"文件不存在: {file_path}")

                with open(file_path, "rb") as f:
                    # 根据API文档，文件应该放在files字段中
                    files = {
                        "files": (os.path.basename(file_path), f, "application/octet-stream")
                    }

                    # API请求参数-根据服务器错误信息进一步修正
                    data = {
                        "to_formats": "md",
                        "ocr_engine": "easyocr",
                        "ocr_lang": ["en", "ch_sim"],
                        "pipeline_type": "standard",
                        "pdf_backend": "dlparse_v4",
                        "enable_ocr": "true",
                        "table_mode": "fast",
                        "image_export_mode": "embedded"
                    }

                    headers = {
                        "Authorization": f"Bearer {self.api_key}"
                    }

                    # 调用Docling API(支持重试)
                    response = await self._call_api_with_retry(
                        client, self.api_url, headers, files, data
                    )

            # 2. 检查API响应
            if response.status_code != 200:
                error_msg = f"Docling API调用失败: {response.status_code}"
                try:
                    error_detail = response.json().get("detail", response.text)
                    error_msg += f" - {error_detail}"
                except:
                    error_msg += f" - {response.text}"
                raise Exception(error_msg)

            # 3. 处理返回的内容
            response_text = response.text

            # 检查是否是JSON格式的响应
            try:
                response_json = response.json()
                if 'document' in response_json and 'md_content' in response_json['document']:
                    markdown_content = response_json['document']['md_content']
                    logger.info("检测到JSON格式响应，提取md_content字段")
                else:
                    # 如果JSON中没有md_content，使用原始响应
                    markdown_content = response_text
                    logger.warning("JSON响应中未找到md_content字段，使用原始响应")
            except:
                # 如果不是JSON格式，直接使用响应文本
                markdown_content = response_text
                logger.info("检测到纯文本响应")

            # 输出Docling API的原始结果供调试
            print("Docling API原始结果:")
            print("=" * 50)
            print(markdown_content[:1000] + "..." if len(markdown_content) > 1000 else markdown_content)
            print("=" * 50)
            logger.info("Docling API原始结果:")
            logger.info("=" * 50)
            logger.info(markdown_content[:1000] + "..." if len(markdown_content) > 1000 else markdown_content)
            logger.info("=" * 50)

            # 保存Docling原始结果到项目目录
            try:
                # 使用项目的data目录
                project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))  # 回到项目根目录
                output_dir = os.path.join(project_root, "data", "ocr")
                os.makedirs(output_dir, exist_ok=True)

                docling_debug_file = os.path.join(output_dir, f"docling_raw_{os.path.basename(file_path)}.md")
                with open(docling_debug_file, 'w', encoding='utf-8') as f:
                    f.write(markdown_content)
                logger.info(f"Docling原始结果已保存: {docling_debug_file}")
            except Exception as e:
                logger.warning(f"保存Docling调试文件失败: {str(e)}")

            # 4. 转换为统一ParsedDocument格式
            return self._convert_markdown_to_parsed_document(markdown_content, file_path)

        except httpx.TimeoutException:
            logger.error("Docling API调用超时")
            raise Exception("Docling API调用超时，请检查网络连接或增加超时时间")
        except FileNotFoundError as e:
            logger.error(f"文件不存在: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Docling API解析失败: {str(e)}")
            raise Exception(f"Docling API解析失败: {str(e)}")

    async def _call_api_with_retry(self, client: httpx.AsyncClient, url: str,
                                   headers: Dict, files: Dict, data: Dict) -> httpx.Response:
        """带重试的API调用"""
        last_exception = None

        for attempt in range(self.max_retries):
            try:
                logger.debug(f"Docling API调用尝试 {attempt + 1}/{self.max_retries}")
                response = await client.post(url, headers=headers, files=files, data=data)

                # 检查重定向状态码
                if response.status_code in [301, 302, 303, 307, 308]:
                    logger.warning(f"API返回重定向状态码 {response.status_code}，可能需要检查API端点")
                    if attempt < self.max_retries - 1:
                        wait_time = 2 ** attempt
                        logger.warning(f"重定向错误，{wait_time}秒后重试")
                        await asyncio.sleep(wait_time)
                        continue

                # 如果是临时错误（5xx），进行重试
                if response.status_code >= 500:
                    if attempt < self.max_retries - 1:
                        wait_time = 2 ** attempt  # 指数退避
                        logger.warning(f"服务器错误 {response.status_code}，{wait_time}秒后重试")
                        await asyncio.sleep(wait_time)
                        continue

                return response

            except (httpx.ConnectError, httpx.ReadTimeout) as e:
                last_exception = e
                if attempt < self.max_retries - 1:
                    wait_time = 2 ** attempt
                    logger.warning(f"网络错误，{wait_time}秒后重试: {str(e)}")
                    await asyncio.sleep(wait_time)
                    continue

        # 所有重试都失败
        if last_exception:
            raise last_exception
        else:
            raise Exception("API调用重试失败")

    def _convert_markdown_to_parsed_document(self, markdown_content: str, file_path: str) -> ParsedDocument:
        """
        将Docling API返回的markdown内容转换为标准ParsedDocument格式

        Args:
            markdown_content: Docling API返回的markdown内容
            file_path: 原始文件路径

        Returns:
            ParsedDocument: 标准化解析结果
        """
        try:
            document_blocks = []
            lines = markdown_content.split('\n')

            current_block_id = 1
            current_text = ""

            for line in lines:
                line = line.strip()
                if not line:
                    # 空行，如果有累积的文本则创建段落块
                    if current_text.strip():
                        block = DocumentBlock(
                            block_id=f"block_{current_block_id}",
                            block_type="paragraph",
                            processing_type="text",  # 默认文本处理
                            content=current_text.strip(),
                            level=0,
                            coordinates=None,
                            confidence=0.9,
                            metadata={"source": "docling_api"}
                        )
                        document_blocks.append(block)
                        current_block_id += 1
                        current_text = ""
                    continue

                # 检查是否是标题
                if line.startswith('#'):
                    # 先处理累积的文本
                    if current_text.strip():
                        block = DocumentBlock(
                            block_id=f"block_{current_block_id}",
                            block_type="paragraph",
                            processing_type="text",
                            content=current_text.strip(),
                            level=0,
                            coordinates=None,
                            confidence=0.9,
                            metadata={"source": "docling_api"}
                        )
                        document_blocks.append(block)
                        current_block_id += 1
                        current_text = ""

                    # 处理标题
                    level = len(line) - len(line.lstrip('#'))
                    title = line.lstrip('#').strip()

                    block = DocumentBlock(
                        block_id=f"block_{current_block_id}",
                        block_type="heading",
                        processing_type="text",
                        content=title,
                        level=level,
                        coordinates=None,
                        confidence=0.95,
                        metadata={"source": "docling_api"}
                    )
                    document_blocks.append(block)
                    current_block_id += 1

                else:
                    # 普通文本行，累积到current_text
                    if current_text:
                        current_text += " " + line
                    else:
                        current_text = line

            # 处理最后的累积文本
            if current_text.strip():
                block = DocumentBlock(
                    block_id=f"block_{current_block_id}",
                    block_type="paragraph",
                    processing_type="text",
                    content=current_text.strip(),
                    level=0,
                    coordinates=None,
                    confidence=0.9,
                    metadata={"source": "docling_api"}
                )
                document_blocks.append(block)

            # 构建文档信息
            document_info = {
                "total_pages": 1,  # markdown没有页面概念
                "file_type": "pdf",
                "processing_method": "docling_api",
                "original_filename": os.path.basename(file_path)
            }

            # 构建处理统计
            processing_stats = {
                "total_blocks": len(document_blocks),
                "parse_duration": 0.0,
                "text_extraction_confidence": 0.9
            }

            return ParsedDocument(
                success=True,
                document_blocks=document_blocks,
                document_info=document_info,
                processing_stats=processing_stats,
                warnings=[]
            )

        except Exception as e:
            logger.error(f"转换markdown到ParsedDocument格式失败: {str(e)}")
            raise Exception(f"转换解析结果失败: {str(e)}")

    async def check_health(self) -> bool:
        """检查Docling API服务状态"""
        if not self.api_url:
            return False

        try:
            # 尝试简单的健康检查-使用HEAD请求
            async with httpx.AsyncClient(
                timeout=10.0,
                follow_redirects=True
            ) as client:
                response = await client.head(self.api_url)
                return response.status_code in [200, 405]  # 405表示方法不允许但服务可用

        except Exception as e:
            logger.warning(f"Docling API健康检查失败: {str(e)}")
            return False

    def validate_config(self) -> bool:
        """验证Docling API配置"""
        if not self.api_url:
            logger.error("DOCLING_API_URL环境变量未设置")
            return False

        if not self.api_key:
            logger.error("DOCLING_API_KEY环境变量未设置")
            return False

        logger.info("Docling API配置验证通过")
        return True