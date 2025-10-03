"""
AI模型池管理模块
提供并发控制和模型资源管理
"""

import asyncio
import logging
from typing import List, Any, Optional, Callable
from concurrent.futures import ThreadPoolExecutor
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ModelStats:
    """模型统计信息"""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_processing_time: float = 0.0
    average_processing_time: float = 0.0

    def update(self, success: bool, processing_time: float):
        """更新统计信息"""
        self.total_requests += 1
        if success:
            self.successful_requests += 1
        else:
            self.failed_requests += 1

        self.total_processing_time += processing_time
        self.average_processing_time = self.total_processing_time / self.total_requests


class ModelPool:
    """AI模型池管理器"""

    def __init__(self, model_loader: Callable[[], Any], model_count: int = 2):
        """
        初始化模型池

        Args:
            model_loader: 模型加载函数
            model_count: 模型实例数量, 默认2个
        """
        self.model_loader = model_loader
        self.model_count = model_count
        self.models: List[Any] = []
        self.semaphore = asyncio.Semaphore(model_count)
        self.executor = ThreadPoolExecutor(max_workers=model_count)
        self.stats = ModelStats()
        self._initialized = False

    async def initialize(self):
        """初始化模型池"""
        if self._initialized:
            logger.warning("模型池已经初始化")
            return

        logger.info(f"正在初始化{self.model_count}个模型实例...")

        try:
            # 在线程池中加载模型实例
            loop = asyncio.get_event_loop()
            tasks = []

            for i in range(self.model_count):
                task = loop.run_in_executor(
                    self.executor,
                    self._load_single_model,
                    i
                )
                tasks.append(task)

            # 等待所有模型加载完成
            self.models = await asyncio.gather(*tasks)

            # 验证所有模型都加载成功
            if len(self.models) != self.model_count:
                raise Exception(f"模型加载失败，预期{self.model_count}个，实际{len(self.models)}个")

            self._initialized = True
            logger.info(f"模型池初始化成功，包含{len(self.models)}个模型实例")

        except Exception as e:
            logger.error(f"模型池初始化失败:{str(e)}")
            raise

    def _load_single_model(self, model_index: int) -> Any:
        """加载单个模型实例"""
        try:
            logger.debug(f"正在加载模型实例{model_index+1}")
            start_time = time.time()

            model = self.model_loader()

            load_time = time.time() - start_time
            logger.info(f"模型实例{model_index+1}加载成功，耗时{load_time:.2f}秒")

            return model

        except Exception as e:
            logger.error(f"模型实例{model_index+1}加载失败:{str(e)}")
            raise

    async def predict(self, input_data: Any, model_method: str = "predict") -> Any:
        """
        使用模型池进行预测

        Args:
            input_data: 输入数据
            model_method: 模型方法名，默认为"predict"

        Returns:
            预测结果
        """
        if not self._initialized:
            raise Exception("模型池未初始化, 请先调用initialize()")

        # 获取信号量许可
        async with self.semaphore:
            # 从池中获取可用模型
            model = self.models.pop(0)
            start_time = time.time()

            try:
                # 在线程池中执行模型预测
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    self.executor,
                    self._run_model_prediction,
                    model,
                    input_data,
                    model_method
                )

                processing_time = time.time() - start_time
                self.stats.update(True, processing_time)

                logger.debug(f"模型预测完成，耗时{processing_time:.2f}秒")
                return result

            except Exception as e:
                processing_time = time.time() - start_time
                self.stats.update(False, processing_time)

                logger.error(f"模型预测失败:{str(e)}")
                raise

            finally:
                # 归还模型到池中
                self.models.append(model)

    def _run_model_prediction(self, model: Any, input_data: Any, method_name: str) -> Any:
        """在线程中运行模型预测"""
        try:
            method = getattr(model, method_name)
            return method(input_data)
        except AttributeError:
            raise Exception(f"模型没有{method_name}方法")
        except Exception as e:
            raise Exception(f"模型预测执行失败:{str(e)}")

    async def batch_predict(self, input_batch: List[Any], model_method: str = "predict") -> List[Any]:
        """
        批量预测

        Args:
            input_batch: 输入数据列表
            model_method: 模型方法名

        Returns:
            预测结果列表
        """
        if not input_batch:
            return []

        logger.info(f"开始批量预测，共{len(input_batch)}个任务")

        # 创建并发任务
        tasks = []
        for input_data in input_batch:
            task = self.predict(input_data, model_method)
            tasks.append(task)

        # 并发执行所有预测任务
        try:
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # 处理结果，将异常转换为错误标记
            processed_results = []
            success_count = 0

            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"批量预测任务{i}失败:{str(result)}")
                    processed_results.append(None)
                else:
                    processed_results.append(result)
                    success_count += 1

            logger.info(f"批量预测完成，成功{success_count}/{len(input_batch)}个任务")
            return processed_results

        except Exception as e:
            logger.error(f"批量预测失败:{str(e)}")
            raise

    def get_stats(self) -> dict:
        """获取模型池统计信息"""
        return {
            "model_count": self.model_count,
            "available_models": len(self.models),
            "active_predictions": self.model_count - len(self.models),
            "total_requests": self.stats.total_requests,
            "successful_requests": self.stats.successful_requests,
            "failed_requests": self.stats.failed_requests,
            "success_rate": (
                self.stats.successful_requests / self.stats.total_requests
                if self.stats.total_requests > 0 else 0.0
            ),
            "average_processing_time": self.stats.average_processing_time,
            "initialized": self._initialized
        }

    async def shutdown(self):
        """关闭模型池"""
        logger.info("正在关闭模型池...")

        # 关闭线程池
        self.executor.shutdown(wait=True)

        # 清理模型实例
        self.models.clear()
        self._initialized = False

        logger.info("模型池已关闭")

    def is_available(self) -> bool:
        """检查模型池是否可用"""
        return self._initialized and len(self.models) > 0


class ConcurrentProcessingManager:
    """并发处理管理器"""

    def __init__(self, max_concurrent_requests: int = 50, max_ai_inference: int = 2):
        """
        初始化并发处理管理器

        Args:
            max_concurrent_requests: 最大并发HTTP请求数
            max_ai_inference: 最大AI推理并发数
        """
        self.max_concurrent_requests = max_concurrent_requests
        self.max_ai_inference = max_ai_inference

        # HTTP请求信号量
        self.request_semaphore = asyncio.Semaphore(max_concurrent_requests)

        # AI模型池
        self.model_pool: Optional[ModelPool] = None

        # 统计信息
        self.active_requests = 0
        self.total_requests = 0

    async def initialize_model_pool(self, model_loader: Callable[[], Any]):
        """初始化AI模型池"""
        self.model_pool = ModelPool(model_loader, self.max_ai_inference)
        await self.model_pool.initialize()
        logger.info("并发处理管理器初始化完成")

    async def process_request(self, request_handler: Callable, *args, **kwargs):
        """
        处理单个请求（带并发控制）

        Args:
            request_handler: 请求处理函数
            *args, **kwargs: 传递给处理函数的参数

        Returns:
            处理结果
        """
        # HTTP请求级别的并发控制
        async with self.request_semaphore:
            self.active_requests += 1
            self.total_requests += 1

            try:
                result = await request_handler(*args, **kwargs)
                return result

            finally:
                self.active_requests -= 1

    async def ai_predict(self, input_data: Any, model_method: str = "predict") -> Any:
        """
        AI预测 (使用模型池)

        Args:
            input_data: 输入数据
            model_method: 模型方法名

        Returns:
            预测结果
        """
        if not self.model_pool:
            raise Exception("模型池未初始化")

        return await self.model_pool.predict(input_data, model_method)

    def get_status(self) -> dict:
        """获取并发处理状态"""
        status = {
            "max_concurrent_requests": self.max_concurrent_requests,
            "max_ai_inference": self.max_ai_inference,
            "active_requests": self.active_requests,
            "total_requests": self.total_requests,
            "available_request_slots": self.max_concurrent_requests - self.active_requests
        }

        if self.model_pool:
            status["model_pool"] = self.model_pool.get_stats()

        return status

    async def shutdown(self):
        """关闭并发处理管理器"""
        if self.model_pool:
            await self.model_pool.shutdown()
        logger.info("并发处理管理器已关闭")