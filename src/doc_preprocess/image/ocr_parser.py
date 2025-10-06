"""
基于PaddleOCR HTTP API的图像文档解析器
专门处理图像文件的OCR识别
"""

import os
import httpx
import asyncio
import logging
import base64
from pathlib import Path
from typing import Dict, Any, List

from src.core.settings import AppSettings, get_settings
from ...core.schemas import ParsedDocument, DocumentBlock
from .coordinate_visualizer import CoordinateVisualizer

logger = logging.getLogger(__name__)


class PaddleOCRImageParser:
    """基于PaddleOCR HTTP API的图像文档解析器"""

    def __init__(self, settings: AppSettings | None = None):
        """初始化PaddleOCR图像解析器"""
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

        # 图像处理特定配置
        self.supported_formats = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp', '.gif'}
        self.max_image_size = 10 * 1024 * 1024  # 10MB
        self.min_confidence_threshold = 0.5  # 图像OCR最低置信度

        # 坐标可视化器（调试用）
        self.visualizer = CoordinateVisualizer()



    async def parse_image(self, file_path: str) -> ParsedDocument:
        """
        通过PaddleOCR API解析图像文档

        Args:
            file_path: 图像文件路径

        Returns:
            ParsedDocument: 标准化解析结果
        """
        if not self.api_url or not self.api_key:
            raise Exception("PaddleOCR API配置不完整，请检查PADDLE_OCR_API_URL和PADDLE_OCR_API_KEY环境变量")

        # 验证图像文件
        self._validate_image_file(file_path)

        try:
            # 1. 准备API请求
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects = self.follow_redirects
            ) as client:
                # 读取图像文件
                if not os.path.exists(file_path):
                    raise FileNotFoundError(f"图像文件不存在: {file_path}")

                # 将图像文件编码为base64
                with open(file_path, "rb") as f:
                    file_content = f.read()
                    file_base64 = base64.b64encode(file_content).decode('utf-8')
                    # file_base64 = base64.b64encode(file_content).decode('utf-8')


                # suffix = Path(file_path).suffix.lower().lstrip('.') or 'png'
                # mime_prefix = f"image/{suffix}"
                # data_uri = f"data:{mime_prefix};base64,{file_base64}"

                # 图像文件类型参数
                request_data = {
                    "file": file_base64,
                    "fileType": 1,  # 图像文件
                    "visualize": False,
                    # 添加自定义OCR参数以提高坐标准确性
                    "textDetLimitSideLen": 1536,     # 提高分辨率限制，减少缩放
                    "textDetThresh": 0.5,            # 提高检测阈值
                    "textDetBoxThresh": 0.7,         # 提高框阈值
                    "textDetUnclipRatio": 1.2,       # 降低框展开比例
                    "textRecScoreThresh": 0.6,        # 提高识别置信度阈值
                    "useDocUnwarping": False
                }

                headers = {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                }

                print(f"🖼️ 调用PaddleOCR API处理图像: {os.path.basename(file_path)}")
                logger.info(f"🖼️ 调用PaddleOCR API处理图像: {file_path}")

                # 调用PaddleOCR API (支持重试)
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

            print("🔍 PaddleOCR图像API原始结果: ")
            print("🔍 " + "=" * 50)
            print(f"🔍 Response keys: {list(response_json.keys())}")
            logger.info("🔍 PaddleOCR图像API原始结果: ")
            logger.info("🔍 " + "=" * 50)
            logger.info(f"🔍 Response keys: {list(response_json.keys())}")

            try:
                paddle_debug_dir = self.settings.debug_dir / "paddle_responses"
                paddle_debug_dir.mkdir(parents=True, exist_ok=True)

                response_debug_file = paddle_debug_dir / f"paddle_response_{Path(file_path).name}.json"
                import json
                with open(response_debug_file, 'w', encoding='utf-8') as f:
                    json.dump(response_json, f, ensure_ascii=False, indent=2)
                print(f"📝 PaddleOCR HTTP响应已保存: {response_debug_file}")
                logger.info(f"PaddleOCR HTTP响应已保存: {response_debug_file}")
            except Exception as e:
                logger.warning(f"保存PaddleOCR响应调试文件失败: {str(e)}")

            try:
                ocr_dir = self.settings.ocr_debug_dir
                ocr_dir.mkdir(parents=True, exist_ok=True)

                paddle_debug_file = ocr_dir / f"paddle_ocr_image_raw_{Path(file_path).name}.json"
                with open(paddle_debug_file, 'w', encoding='utf-8') as f:
                    json.dump(response_json, f, ensure_ascii=False, indent=2)
                logger.info(f"PaddleOCR图像原始结果已保存: {paddle_debug_file}")
            except Exception as e:
                logger.warning(f"保存PaddleOCR图像调试文件失败: {str(e)}")

            # 4. 转换为统一ParsedDocument格式
            parsed_doc = self._convert_image_result_to_parsed_document(response_json, file_path)

            # 5. 生成坐标调试图像（帮助验证坐标准确性）
            try:
                debug_output_dir = self.settings.debug_dir / "ocr_coordinates"
                debug_output_dir.mkdir(parents=True, exist_ok=True)

                # 保持原始图像格式
                original_ext = Path(file_path).suffix.lower()
                if original_ext not in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp']:
                    original_ext = '.png'  # 默认使用png作为fallback

                # 生成标准OCR框图像
                debug_image_path = self.visualizer.draw_ocr_boxes(
                    file_path,
                    parsed_doc,
                    str(debug_output_dir / f"{Path(file_path).stem}_ocr_boxes{original_ext}")
                )
                print(f"🎯 OCR坐标调试图像已生成: {debug_image_path}")
                logger.info(f"OCR坐标调试图像已生成: {debug_image_path}")

                # 生成详细坐标调试图像（同时显示矩形框和原始四边形）
                detailed_debug_path = self.visualizer.create_coordinate_debug_image(
                    file_path,
                    parsed_doc,
                    str(debug_output_dir / f"{Path(file_path).stem}_detailed_debug{original_ext}")
                )
                print(f"🔍 详细坐标调试图像已生成: {detailed_debug_path}")
                logger.info(f"详细坐标调试图像已生成: {detailed_debug_path}")

            except Exception as e:
                logger.warning(f"生成OCR坐标调试图像失败: {str(e)}")
                print(f"⚠️ 生成OCR坐标调试图像失败: {str(e)}")

            return parsed_doc

        except httpx.TimeoutException:
            logger.error("PaddleOCR图像API调用超时")
            raise Exception("PaddleOCR图像API调用超时，请检查网络连接或增加超时时间")
        except FileNotFoundError as e:
            logger.error(f"图像文件不存在: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"PaddleOCR图像API解析失败: {str(e)}")
            raise Exception(f"PaddleOCR图像API解析失败: {str(e)}")



    def _validate_image_file(self, file_path: str):
        """验证图像文件"""
        path_obj = Path(file_path)

        # 检查文件扩展名
        if path_obj.suffix.lower() not in self.supported_formats:
            raise ValueError(f"不支持的图像格式: {path_obj.suffix}. 支持的格式: {', '.join(self.supported_formats)}")

        # 检查文件大小
        if os.path.exists(file_path):
            file_size = os.path.getsize(file_path)
            if file_size > self.max_image_size:
                raise ValueError(f"图像文件过大: {file_size} bytes. 最大支持: {self.max_image_size} bytes")

            print(f"🔍 图像文件验证通过: {os.path.basename(file_path)} ({file_size:,} bytes)")



    async def _call_api_with_retry(self, client: httpx.AsyncClient, url: str,
                                 headers: Dict, data: Dict) -> httpx.Response:
        """带重试的API调用"""
        last_exception = None

        for attempt in range(self.max_retries):
            try:
                logger.debug(f"PaddleOCR图像API调用尝试 {attempt + 1}/{self.max_retries}")
                response = await client.post(url, headers=headers, json=data)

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
            raise Exception("图像API调用重试失败")



    def _convert_image_result_to_parsed_document(self, paddle_result: Dict[str, Any], file_path: str) -> ParsedDocument:
        """
        将PaddleOCR图像API返回的结果转换为标准ParsedDocument格式

        Args:
            paddle_result: PaddleOCR API返回的结果
            file_path: 原始图像文件路径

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

                        print(f"🔍 图像中检测到 {len(rec_texts)} 行文本")
                        logger.info(f"图像中检测到 {len(rec_texts)} 行文本，{len(dt_polys)} 个坐标区域")

                        # 处理每行文本
                        for i, text_content in enumerate(rec_texts):
                            if text_content and text_content.strip():
                                # 获取置信度
                                confidence = rec_scores[i] if i < len(rec_scores) else 0.9

                                # 过滤低置信度文本
                                if confidence < self.min_confidence_threshold:
                                    logger.debug(f"跳过低置信度文本: '{text_content}' (置信度: {confidence:.3f})")
                                    continue

                                # 获取坐标信息
                                bbox = None
                                original_coordinates = None
                                if i < len(dt_polys) and dt_polys[i]:
                                    coordinates = dt_polys[i]
                                    original_coordinates = coordinates  # 保存原始坐标用于调试
                                    
                                    if len(coordinates) >= 4:
                                        # 确保坐标是数值类型
                                        try:
                                            points = [[float(point[0]), float(point[1])] for point in coordinates]
                                            x_coords = [point[0] for point in points]
                                            y_coords = [point[1] for point in points]
                                            
                                            # 计算边界框 - 使用更精确的方法
                                            min_x, max_x = min(x_coords), max(x_coords)
                                            min_y, max_y = min(y_coords), max(y_coords)
                                            
                                            bbox = {
                                                "x": min_x,
                                                "y": min_y,
                                                "width": max_x - min_x,
                                                "height": max_y - min_y
                                            }
                                            
                                            # 调试信息：打印坐标转换详情
                                            logger.debug(f"文本 '{text_content[:20]}...' 坐标转换: ")
                                            logger.debug(f"  原始四边形: {coordinates}")
                                            logger.debug(f"  转换后边界框: x={min_x:.1f}, y={min_y:.1f}, w={bbox['width']:.1f}, h={bbox['height']:.1f}")
                                            
                                        except (ValueError, TypeError, IndexError) as e:
                                            logger.warning(f"坐标转换失败: {str(e)}, 原始坐标: {coordinates}")
                                            bbox = None
                                            original_coordinates = None

                                # 根据内容特征判断块类型
                                block_type = self._determine_block_type_from_content(text_content)

                                block = DocumentBlock(
                                    block_id = f"image_block_{current_block_id}",
                                    block_type = block_type,
                                    processing_type = "text",  # 图像OCR提取的都是文本
                                    content = text_content.strip(),
                                    level=0,
                                    coordinates = bbox,
                                    confidence = float(confidence) if confidence else 0.9,
                                    metadata={
                                        "source": "paddle_ocr_image_api",
                                        "page_index": page_idx,
                                        "text_index": i,
                                        "original_coordinates": original_coordinates,
                                        "image_file": os.path.basename(file_path)
                                    }
                                )
                                document_blocks.append(block)
                                current_block_id += 1

                                print(f"  文本 {i+1}: '{text_content[:50]}{'...' if len(text_content) > 50 else ''}' (置信度: {confidence:.3f})")

            # 如果没有识别到任何文本
            if not document_blocks:
                print("⚠️ 图像中未检测到文本内容")
                block = DocumentBlock(
                    block_id = "image_block_1",
                    block_type = "empty",
                    processing_type = "text",
                    content = "图像中未检测到文本内容",
                    level=0,
                    coordinates = None,
                    confidence=0.0,
                    metadata={
                        "source": "paddle_ocr_image_api",
                        "image_file": os.path.basename(file_path)
                    }
                )
                document_blocks.append(block)

            # 构建文档信息
            document_info = {
                "total_pages": 1,  # 图像文件只有一页
                "file_type": "image",
                "processing_method": "paddle_ocr_image_api",
                "original_filename": os.path.basename(file_path),
                "image_format": Path(file_path).suffix.lower(),
                "text_blocks_detected": len(document_blocks)
            }

            # 构建处理统计
            avg_confidence = sum(block.confidence for block in document_blocks) / len(document_blocks) if document_blocks else 0.0
            processing_stats = {
                "total_blocks": len(document_blocks),
                "parse_duration": 0.0,
                "text_extraction_confidence": avg_confidence,
                "high_confidence_blocks": sum(1 for block in document_blocks if block.confidence > 0.9),
                "low_confidence_blocks": sum(1 for block in document_blocks if block.confidence < 0.7)
            }

            return ParsedDocument(
                success = True,
                document_blocks = document_blocks,
                document_info = document_info,
                processing_stats = processing_stats,
                warnings = []
            )

        except Exception as e:
            logger.error(f"转换PaddleOCR图像结果失败: {str(e)}")
            raise Exception(f"转换图像解析结果失败: {str(e)}")



    def _determine_block_type_from_content(self, content: str) -> str:
        """
        根据内容特征判断块类型

        Args:
            content: 文本内容

        Returns:
            str: 块类型
        """
        content_lower = content.lower().strip()

        # 标题特征
        if any(keyword in content for keyword in ['表', '记录', '报告', '摘要', '档案']):
            return "title"

        # 标签特征 (如: 姓名：、电话：等)
        if '：' in content and len(content) < 100:
            return "label"

        # 长文本段落
        if len(content) > 100:
            return "paragraph"

        # 默认为段落
        return "paragraph"



    async def check_health(self) -> bool:
        """检查PaddleOCR图像API服务状态"""
        if not self.api_url:
            return False

        try:
            # 尝试简单的健康检查 - 使用HEAD请求
            async with httpx.AsyncClient(
                timeout=10.0,
                follow_redirects=True
            ) as client:
                response = await client.head(self.api_url)
                return response.status_code in [200, 405]  # 405表示方法不允许但服务可用

        except Exception as e:
            logger.warning(f"PaddleOCR图像API健康检查失败: {str(e)}")
            return False



    def validate_config(self) -> bool:
        """验证PaddleOCR图像API配置"""
        if not self.api_url:
            logger.error("PADDLE_OCR_API_URL环境变量未设置")
            return False

        if not self.api_key:
            logger.error("PADDLE_OCR_API_KEY环境变量未设置")
            return False

        logger.info("PaddleOCR图像API配置验证通过")
        return True



    def get_supported_formats(self) -> List[str]:
        """获取支持的图像格式列表"""
        return list(self.supported_formats)



    def get_processing_stats(self) -> Dict[str, Any]:
        """获取处理器统计信息"""
        return {
            "parser_type": "paddle_ocr_image",
            "supported_formats": self.get_supported_formats(),
            "max_file_size": self.max_image_size,
            "min_confidence_threshold": self.min_confidence_threshold,
            "api_url": self.api_url,
            "timeout_seconds": self.timeout.read,
            "max_retries": self.max_retries
        }
