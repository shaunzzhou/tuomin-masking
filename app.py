"""
统一的FastAPI应用入口
清理重复的全局变量和初始化逻辑
"""

import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

# 组件导入
from src.core.file_manager import FileManager
from src.doc_preprocess.pdf.docling import DoclingDocumentParser
from src.data_masking.maskers.document_masker import DocumentMasker

# API路由导入
from src.api.endpoints import router as api_router
from src.web_app import router as web_router

logger = logging.getLogger(__name__)

# 全局组件 - 应用级别的单例
class AppComponents:
    """应用组件单例管理"""
    def __init__(self):
        self.document_masker: DocumentMasker = None
        self.file_manager: FileManager = None
        self.docling_parser: DoclingDocumentParser = None

    async def initialize(self):
        """初始化所有组件"""
        logger.info("正在初始化应用组件...")

        # 1. 初始化文档脱敏器
        logger.info("初始化文档脱敏器...")
        self.document_masker = DocumentMasker()
        logger.info(" 文档脱敏器初始化成功")

        # 2. 初始化文件管理器
        logger.info("初始化文件管理器...")
        self.file_manager = FileManager(
            ttl_minutes=int(os.getenv("FILE_RETENTION_MINUTES", 10))
        )
        await self.file_manager.start_cleanup_scheduler()
        logger.info(" 文件生命周期管理器初始化成功")

        # 3. 初始化Docling解析器
        logger.info("初始化Docling解析器...")
        self.docling_parser = DoclingDocumentParser()
        if self.docling_parser.validate_config():
            logger.info(" Docling配置验证通过")
            # 跳过健康检查，因为文件处理API不支持HEAD请求
            logger.info("ℹ️ 跳过Docling健康检查（文件处理API不支持HEAD请求）")
        else:
            logger.warning(" Docling配置无效，将使用magic-pdf作为备用")

        logger.info(" 所有应用组件初始化完成")
        logger.info(f"ℹ️ 当前PDF处理器优先级: {os.getenv('PREFERRED_PDF_PROCESSOR', 'paddle_ocr')}")

    async def cleanup(self):
        """清理资源"""
        logger.info("清理应用资源...")
        if self.file_manager:
            # FileManager可能没有cleanup方法，这里可以添加其他清理逻辑
            pass
        logger.info(" 资源清理完成")

# 全局组件实例
app_components = AppComponents()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时
    await app_components.initialize()
    yield
    # 关闭时
    await app_components.cleanup()

# 创建FastAPI应用
app = FastAPI(
    title="文档脱敏微服务",
    description="基于AI的文档敏感信息识别与脱敏处理服务",
    version="1.0.0",
    lifespan=lifespan
)

# CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件服务
static_dir = Path("static")
if static_dir.exists():
    app.mount("/static", StaticFiles(directory="static"), name="static")

# 注册路由
app.include_router(api_router)  # API路由
app.include_router(web_router)  # Web界面路由

@app.get("/")
async def root():
    """根路径"""
    return {"message": "文档脱敏微服务正在运行", "version": "1.0.0"}

@app.get("/health")
async def health_check():
    """健康检查"""
    return {
        "status": "healthy",
        "components": {
            "document_masker": app_components.document_masker is not None,
            "file_manager": app_components.file_manager is not None,
            "docling_parser": app_components.docling_parser is not None
        }
    }

# 提供全局组件访问
def get_app_components() -> AppComponents:
    """获取应用组件实例"""
    return app_components