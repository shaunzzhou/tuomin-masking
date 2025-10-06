"""
API认证模块
提供APIKey认证功能
"""

from __future__ import annotations

import logging
from typing import List

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.settings import AppSettings, get_settings

logger = logging.getLogger(__name__)

# 创建安全认证实例
security = HTTPBearer()


def get_valid_api_keys(settings: AppSettings | None = None) -> List[str]:
    """获取有效的API密钥列表"""

    settings = settings or get_settings()
    keys = settings.api_keys

    if not keys:
        logger.warning("没有配置API_KEYS环境变量, API认证将被禁用")
        return []

    logger.info(f"加载了{len(keys)}个API密钥")
    return keys


async def verify_api_key(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    """
    验证APIKey

    Args:
        credentials: HTTPBearer认证凭证

    Returns:
        str: 验证成功的APIKey

    Raises:
        HTTPException: 认证失败时抛出401错误
    """
    valid_api_keys = get_valid_api_keys()

    if not valid_api_keys:
        # 如果没有配置API密钥，则跳过认证
        logger.warning("API认证被跳过: 未配置API_KEYS")
        return "no_auth_configured"

    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail={
                "error_code": "MISSING_API_KEY",
                "message": "缺少API密钥",
                "suggestion": "请在Authorization头中提供Bearer token"
            }
        )

    api_key = credentials.credentials
    if api_key not in valid_api_keys:
        logger.warning(f"无效的API密钥尝试:{api_key[:8]}...")
        raise HTTPException(
            status_code=401,
            detail={
                "error_code": "INVALID_API_KEY",
                "message": "无效的API密钥",
                "suggestion": "请检查API密钥是否正确"
            }
        )

    logger.debug(f"API密钥验证成功:{api_key[:8]}...")
    return api_key


def is_auth_enabled(settings: AppSettings | None = None) -> bool:
    """检查是否启用了API认证"""
    return len(get_valid_api_keys(settings)) > 0


class OptionalAuth:
    """可选的API认证依赖项"""

    def __init__(self, required: bool = True):
        self.required = required

    async def __call__(self, credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
        if self.required:
            return await verify_api_key(credentials)
        else:
            try:
                return await verify_api_key(credentials)
            except HTTPException:
                return "no_auth"


# 预定义的认证依赖项
required_auth = verify_api_key
optional_auth = OptionalAuth(required=False)
