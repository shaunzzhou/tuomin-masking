"""
测试微服务API升级后的功能
"""

import asyncio
import os
import tempfile
import pytest
from pathlib import Path

# 设置测试环境变量
os.environ["API_KEYS"] = "test-api-key-123"
os.environ["FILE_RETENTION_MINUTES"] = "1"  # 1分钟TTL for testing
os.environ["LOG_LEVEL"] = "DEBUG"

from src.core.auth import verify_api_key, is_auth_enabled
from src.core.file_manager import FileManager
from src.core.schemas import ParsedDocument, DocumentBlock, ErrorCodes
from src.doc_preprocess.parser_router import ProcessingRouter


class TestAPIUpgrade:
    """测试API升级功能"""

    def test_auth_enabled(self):
        """测试API认证功能"""
        assert is_auth_enabled() == True

    async def test_file_manager_ttl(self):
        """测试文件TTL管理"""
        file_manager = FileManager(ttl_minutes=1)

        # 创建测试文件
        test_content = b"test file content"
        test_filename = "test.pdf"

        with tempfile.TemporaryDirectory() as temp_dir:
            upload_dir = Path(temp_dir)

            # 保存文件
            file_id, file_path = await file_manager.save_file_with_ttl(
                test_content, test_filename, upload_dir
            )

            # 验证文件存在
            assert file_path.exists()

            # 获取文件信息
            file_info = await file_manager.get_file_info(file_id)
            assert file_info is not None
            assert file_info["original_filename"] == test_filename
            assert file_info["file_size"] == len(test_content)

        print(f"文件TTL管理测试通过")

    def test_document_block_schema(self):
        """测试文档块Schema"""
        block = DocumentBlock(
            block_id="test_block_1",
            block_type="paragraph",
            processing_type="text",
            content="这是一个测试段落",
            confidence=0.9
        )

        # 转换为字典
        block_dict = block.to_dict()
        assert block_dict["block_id"] == "test_block_1"
        assert block_dict["content"] == "这是一个测试段落"

        # 从字典恢复
        restored_block = DocumentBlock.from_dict(block_dict)
        assert restored_block.block_id == block.block_id
        assert restored_block.content == block.content

        print(f"文档块Schema测试通过")

    def test_processing_router_strategy(self):
        """测试处理器路由策略"""
        router = ProcessingRouter()

        # 测试PDF文件路由
        pdf_strategy = router.get_routing_strategy("test.pdf")
        assert pdf_strategy["file_type"] == "pdf"
        assert "recommended_processor" in pdf_strategy

        # 测试图像文件路由
        image_strategy = router.get_routing_strategy("test.jpg")
        assert image_strategy["file_type"] == "image"
        assert image_strategy["processing_type"] == "image"

        print(f"处理器路由策略测试通过")

    async def test_magic_pdf_conversion(self):
        """测试magic-pdf结果转换"""
        router = ProcessingRouter()

        # 模拟magic-pdf结果
        pdf_result = {
            "success": True,
            "content_list_content": [
                {"type": "heading", "content": "标题", "level": 1},
                {"type": "paragraph", "content": "这是一个段落"},
                "纯文本内容"
            ],
            "total_pages": 1
        }

        # 转换为标准格式
        parsed_doc = router._convert_magic_pdf_result(pdf_result, "test.pdf")

        assert parsed_doc.success == True
        assert len(parsed_doc.document_blocks) == 3
        assert parsed_doc.document_blocks[0].block_type == "heading"
        assert parsed_doc.document_blocks[0].content == "标题"
        assert parsed_doc.document_blocks[1].block_type == "paragraph"
        assert parsed_doc.document_blocks[2].content == "纯文本内容"

        print(f"magic-pdf转换测试通过")

    def test_error_codes(self):
        """测试错误代码"""
        from src.core.schemas import ErrorResponse, ERROR_MESSAGES

        # 创建错误响应
        error_response = ErrorResponse.create_error(
            ErrorCodes.INVALID_FILE_TYPE,
            "测试错误",
            details="详细信息",
            suggestion="建议"
        )

        assert error_response.success == False
        assert error_response.error["code"] == ErrorCodes.INVALID_FILE_TYPE
        assert error_response.error["message"] == "测试错误"

        # 检查错误消息映射
        assert ErrorCodes.INVALID_FILE_TYPE in ERROR_MESSAGES

        print(f"错误代码测试通过")


async def run_async_tests():
    """运行异步测试"""
    test_instance = TestAPIUpgrade()

    print("开始测试微服务API升级功能...")

    # 运行同步测试
    test_instance.test_auth_enabled()
    test_instance.test_document_block_schema()
    test_instance.test_processing_router_strategy()
    test_instance.test_error_codes()

    # 运行异步测试
    await test_instance.test_file_manager_ttl()
    await test_instance.test_magic_pdf_conversion()

    print("\n所有测试通过! 微服务API升级功能正常")


if __name__ == "__main__":
    asyncio.run(run_async_tests())