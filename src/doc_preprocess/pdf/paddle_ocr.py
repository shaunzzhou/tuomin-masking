"""
基于PaddleOCR HTTP API的文档解析器
支持PDF、图像等多种文档格式的OCR识别
"""

import os
import httpx
import asyncio
import logging
import base64
from pathlib import Path
from typing import Dict, Any

from src.core.settings import AppSettings, get_settings
from ...core.schemas import ParsedDocument, DocumentBlock

logger = logging.getLogger(__name__)


class PaddleOCRDocumentParser:
    """基于PaddleOCR HTTP API的文档解析器"""

    def __init__(self, settings: AppSettings | None = None):
        """初始化PaddleOCR API客户端"""
        self.settings = settings or get_settings()
        self.api_url = self.settings.paddle_ocr_api_url
        self.api_key = self.settings.paddle_ocr_api_key or self.settings.docling_api_key

        if not self.api_url:
            logger.warning("PADDLE_OCR_API_URL环境变量未设置")
        if not self.api_key:
            logger.warning("PADDLE_OCR_API_KEY环境变量未设置")

        self.timeout = httpx.Timeout(300.0)  # 5分钟超时
        self.max_retries = 3
        self.follow_redirects = True



    async def parse_document(self, file_path: str) -> ParsedDocument:
        """
        通过PaddleOCR API解析文档

        Args:
            file_path: 本地文件路径

        Returns:
            ParsedDocument: 标准化解析结果
        """
        if not self.api_url or not self.api_key:
            raise Exception("PaddleOCR API配置不完整, 请检查PADDLE_OCR_API_URL和PADDLE_OCR_API_KEY环境变量")

        try:
            # 1. 准备API请求
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=self.follow_redirects
            ) as client:
                # 读取文件
                if not os.path.exists(file_path):
                    raise FileNotFoundError(f"文件不存在: {file_path}")

                # 将文件编码为base64
                with open(file_path, "rb") as f:
                    file_content = f.read()
                    file_base64 = base64.b64encode(file_content).decode('utf-8')

                suffix = Path(file_path).suffix.lower()
                if suffix == '.pdf':
                    mime_prefix = 'application/pdf'
                else:
                    mime_prefix = f"image/{suffix.lstrip('.')}" or 'application/octet-stream'
                # data_uri = f"data:{mime_prefix};base64,{file_base64}"

                # 根据文件类型确定fileType参数
                file_ext = file_path.lower()
                if file_ext.endswith('.pdf'):
                    file_type = 0  # PDF
                else:
                    file_type = 1  # 图像

                # API请求参数
                request_data = {
                    "file": file_base64,
                    "fileType": file_type,
                    "visualize": False
                }

                headers = {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                }

                print(f"调用PaddleOCR API: {self.api_url}")
                logger.info(f"调用PaddleOCR API: {self.api_url}")

                # 调用PaddleOCR API(支持重试)
                response = await self._call_api_with_retry(
                    client, self.api_url, headers, request_data
                )

            # 2. 检查API响应
            if response.status_code != 200:
                error_msg = f"PaddleOCR API调用失败: {response.status_code}"
                try:
                    error_detail = response.json().get("detail", response.text)
                    error_msg += f" - {error_detail}"
                except:
                    error_msg += f" - {response.text}"
                raise Exception(error_msg)

            # 3. 处理返回的OCR结果
            response_json = response.json()

            print("PaddleOCR API原始结果:")
            print("=" * 50)
            print(f"Response keys: {list(response_json.keys())}")
            logger.info("PaddleOCR API原始结果:")
            logger.info("=" * 50)
            logger.info(f"Response keys: {list(response_json.keys())}")

            # 保存PaddleOCR原始结果到调试目录
            try:
                debug_dir: Path = self.settings.ocr_debug_dir
                debug_dir.mkdir(parents=True, exist_ok=True)

                paddle_debug_file = debug_dir / f"paddle_ocr_raw_{Path(file_path).name}.json"
                import json
                with open(paddle_debug_file, 'w', encoding='utf-8') as f:
                    json.dump(response_json, f, ensure_ascii=False, indent=2)
                logger.info(f"PaddleOCR原始结果已保存: {paddle_debug_file}")
            except Exception as e:
                logger.warning(f"保存PaddleOCR调试文件失败: {str(e)}")

            # 4. 转换为统一ParsedDocument格式
            return self._convert_paddle_result_to_parsed_document(response_json, file_path)

        except httpx.TimeoutException:
            logger.error("PaddleOCR API调用超时")
            raise Exception("PaddleOCR API调用超时, 请检查网络连接或增加超时时间")
        except FileNotFoundError as e:
            logger.error(f"文件不存在: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"PaddleOCR API解析失败: {str(e)}")
            raise Exception(f"PaddleOCR API解析失败: {str(e)}")



    async def _call_api_with_retry(self, client: httpx.AsyncClient, url: str, headers: Dict, data: Dict) -> httpx.Response:
        """带重试的API调用"""
        last_exception = None

        for attempt in range(self.max_retries):
            try:
                logger.debug(f"PaddleOCR API调用尝试 {attempt + 1}/{self.max_retries}")
                response = await client.post(url, headers=headers, json=data)

                # 检查重定向状态码
                if response.status_code in [301, 302, 303, 307, 308]:
                    logger.warning(f"API返回重定向状态码 {response.status_code}, 可能需要检查API端点")
                    if attempt < self.max_retries - 1:
                        wait_time = 2 ** attempt
                        logger.warning(f"重定向错误，{wait_time}秒后重试")
                        await asyncio.sleep(wait_time)
                        continue

                # 如果是临时错误（5xx），进行重试
                if response.status_code >= 500:
                    if attempt < self.max_retries - 1:
                        wait_time = 2 ** attempt  # 指数退避
                        logger.warning(f"服务器错误 {response.status_code}, {wait_time}秒后重试")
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



    def _convert_paddle_result_to_parsed_document(self, paddle_result: Dict[str, Any], file_path: str) -> ParsedDocument:
        """
        将PaddleOCR API返回的结果转换为标准ParsedDocument格式

        Args:
            paddle_result: PaddleOCR API返回的结果
            file_path: 原始文件路径

        Returns:
            ParsedDocument: 标准化解析结果
        """
        try:
            document_blocks = []

            # 处理新的PaddleOCR API响应格式
            if "result" in paddle_result and "ocrResults" in paddle_result["result"]:
                ocr_results = paddle_result["result"]["ocrResults"]

                for page_idx, page_result in enumerate(ocr_results):
                    current_block_id = 1

                    # 检查新的API响应格式
                    if "prunedResult" in page_result:
                        pruned_result = page_result["prunedResult"]

                        # 提取文本和坐标信息
                        rec_texts = pruned_result.get("rec_texts", [])
                        rec_scores = pruned_result.get("rec_scores", [])
                        dt_polys = pruned_result.get("dt_polys", [])

                        print(f"检测到{len(rec_texts)}行文本")
                        logger.info(f"检测到{len(rec_texts)}行文本，{len(dt_polys)}个坐标区域")

                        # 处理每行文本
                        for i, text_content in enumerate(rec_texts):
                            if text_content and text_content.strip():
                                # 获取置信度
                                confidence = rec_scores[i] if i < len(rec_scores) else 0.9

                                # 获取坐标信息
                                bbox = None
                                if i < len(dt_polys) and dt_polys[i]:
                                    coordinates = dt_polys[i]
                                    if len(coordinates) >= 4:
                                        x_coords = [point[0] for point in coordinates]
                                        y_coords = [point[1] for point in coordinates]
                                        bbox = {
                                            "x": min(x_coords),
                                            "y": min(y_coords),
                                            "width": max(x_coords) - min(x_coords),
                                            "height": max(y_coords) - min(y_coords)
                                        }

                                block = DocumentBlock(
                                    block_id=f"paddle_block_{current_block_id}",
                                    block_type="paragraph",
                                    processing_type="text",
                                    content=text_content.strip(),
                                    level=0,
                                    coordinates=bbox,
                                    confidence=float(confidence) if confidence else 0.9,
                                    metadata={
                                        "source": "paddle_ocr_api",
                                        "page_index": page_idx,
                                        "text_index": i,
                                        "original_coordinates": coordinates if i < len(dt_polys) else None
                                    }
                                )
                                document_blocks.append(block)
                                current_block_id += 1

                                print(f"文本{i+1}: '{text_content[:50]}{'...' if len(text_content) > 50 else ''}'(置信度: {confidence:.3f})")

            # 如果没有识别到任何文本
            if not document_blocks:
                print("未检测到文本内容")
                block = DocumentBlock(
                    block_id="paddle_block_1",
                    block_type="paragraph",
                    processing_type="text",
                    content="未检测到文本内容",
                    level=0,
                    coordinates=None,
                    confidence=0.0,
                    metadata={"source": "paddle_ocr_api"}
                )
                document_blocks.append(block)

            # 构建文档信息
            document_info = {
                "total_pages": 1,  # PaddleOCR通常处理单页
                "file_type": "pdf" if file_path.lower().endswith('.pdf') else "image",
                "processing_method": "paddle_ocr_api",
                "original_filename": os.path.basename(file_path)
            }

            # 构建处理统计
            processing_stats = {
                "total_blocks": len(document_blocks),
                "parse_duration": 0.0,
                "text_extraction_confidence": sum(block.confidence for block in document_blocks) / len(document_blocks) if document_blocks else 0.0
            }

            return ParsedDocument(
                success=True,
                document_blocks=document_blocks,
                document_info=document_info,
                processing_stats=processing_stats,
                warnings=[]
            )

        except Exception as e:
            logger.error(f"转换PaddleOCR结果失败: {str(e)}")
            raise Exception(f"转换解析结果失败: {str(e)}")



    async def check_health(self) -> bool:
        """检查PaddleOCR API服务状态"""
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
            logger.warning(f"PaddleOCR API健康检查失败: {str(e)}")
            return False



    def validate_config(self) -> bool:
        """验证PaddleOCR API配置"""
        if not self.api_url:
            logger.error("PADDLE_OCR_API_URL环境变量未设置")
            return False

        if not self.api_key:
            logger.error("PADDLE_OCR_API_KEY环境变量未设置")
            return False

        logger.info("PaddleOCR API配置验证通过")
        return True
