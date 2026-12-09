"""富途桌面端 HTTP WebAPI 的配置对象与来源解析。

配置有三个来源，优先级从高到低：

1. 环境变量（EASY_TDX_FUTU_APP_KEY / EASY_TDX_FUTU_BASE_URL /
   EASY_TDX_FUTU_ENABLED）——便于临时覆盖或 CI；
2. Web 设置库（~/.easy_tdx/settings.db 的 futu.* 键，见 easy_tdx.web.futu_runtime）；
3. 未配置（返回 None，港美股继续走 TDX 扩展栈）。

本模块不认识 settings.db，只负责"把键值映射成配置对象"这一层，
保证 futu 包不反向依赖 web 层。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from easy_tdx.futu.client import DEFAULT_BASE_URL

__all__ = [
    "ENV_APP_KEY",
    "ENV_BASE_URL",
    "ENV_ENABLED",
    "FutuConfig",
    "from_env",
    "from_mapping",
    "merge",
]

#: 环境变量名（Web 设置库里的键为同名小写下划线形式，去掉前缀 EASY_TDX_）。
ENV_APP_KEY = "EASY_TDX_FUTU_APP_KEY"
ENV_BASE_URL = "EASY_TDX_FUTU_BASE_URL"
ENV_ENABLED = "EASY_TDX_FUTU_ENABLED"

#: 设置库里使用的键。
KEY_ENABLED = "futu.enabled"
KEY_APP_KEY = "futu.app_key"
KEY_BASE_URL = "futu.base_url"

_TRUTHY = {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class FutuConfig:
    """富途桌面端接入配置。

    Attributes:
        enabled: 是否启用；False 时港美股完全走 TDX 老链路。
        app_key: 桌面端「外部接口」配置的 AppKey；未启用校验时可为空。
        base_url: 桌面端 HTTP 入口，默认 http://127.0.0.1:22222。
    """

    enabled: bool
    app_key: str = ""
    base_url: str = DEFAULT_BASE_URL

    def is_usable(self) -> bool:
        """是否具备真正发起请求的条件（启用 + 接口地址非空）。"""
        return bool(self.enabled and self.base_url.strip())


def _as_bool(value: Any, default: bool = False) -> bool:
    """把各种写法归一成布尔值。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in _TRUTHY


def from_mapping(mapping: Mapping[str, Any], *, base: str = "futu.") -> FutuConfig | None:
    """从键值映射（设置库导出）构造配置。

    Args:
        mapping: 形如 {"futu.app_key": "...", "futu.base_url": "..."}。
        base: 键前缀。

    Returns:
        AppKey 与接口地址都没配时返回 None。
    """
    app_key = str(mapping.get(f"{base}app_key") or "").strip()
    base_url = str(mapping.get(f"{base}base_url") or "").strip()
    if not app_key and not base_url:
        return None
    return FutuConfig(
        enabled=_as_bool(mapping.get(f"{base}enabled"), default=True),
        app_key=app_key,
        base_url=base_url or DEFAULT_BASE_URL,
    )


def from_env() -> FutuConfig | None:
    """从环境变量构造配置；关键变量都没设时返回 None。"""
    app_key = os.environ.get(ENV_APP_KEY, "").strip()
    base_url = os.environ.get(ENV_BASE_URL, "").strip()
    enabled_raw = os.environ.get(ENV_ENABLED)
    if not app_key and not base_url and enabled_raw is None:
        return None
    return FutuConfig(
        enabled=_as_bool(enabled_raw, default=True),
        app_key=app_key,
        base_url=base_url or DEFAULT_BASE_URL,
    )


def merge(stored: FutuConfig | None, override: FutuConfig | None) -> FutuConfig | None:
    """合并设置库配置与环境变量配置（环境变量里非空字段覆盖前者）。"""
    if override is None:
        return stored
    if stored is None:
        return override
    return FutuConfig(
        enabled=override.enabled,
        app_key=override.app_key or stored.app_key,
        base_url=override.base_url or stored.base_url,
    )
