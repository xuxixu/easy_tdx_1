"""富途桌面端 HTTP WebAPI 接入（港美股行情数据源）。

对外暴露：配置对象 FutuConfig、客户端 FutuClient、异常 FutuApiError。
数据帧转换见 easy_tdx.futu.models；客户端直接调用本机桌面端
``http://127.0.0.1:22222``，不再需要私钥签名。
"""

from __future__ import annotations

from easy_tdx.futu.client import DEFAULT_BASE_URL, FutuApiError, FutuClient
from easy_tdx.futu.config import FutuConfig, from_env, from_mapping, merge

__all__ = [
    "DEFAULT_BASE_URL",
    "FutuApiError",
    "FutuClient",
    "FutuConfig",
    "from_env",
    "from_mapping",
    "merge",
]
