"""富途数据源在 Web 层（FastAPI 进程）的装配。

职责只有三件事：

1. 把设置库（~/.easy_tdx/settings.db 的 futu.* 键）与环境变量合并成
   FutuConfig；
2. 用配置构造 FutuClient；
3. 挂到 MarketGateway 上，支持运行期热更新（改配置立即生效，无需重启）。

放在 web 层而不是 futu 包内，是为了让 futu 包保持"不反向依赖 Web 设置库"。
"""

from __future__ import annotations

import logging
from typing import Any

from easy_tdx.futu import DEFAULT_BASE_URL, FutuClient, FutuConfig, from_env, from_mapping, merge
from easy_tdx.futu.config import KEY_APP_KEY, KEY_BASE_URL, KEY_ENABLED
from easy_tdx.web.app_settings_store import get_app_settings_store

__all__ = [
    "attach_futu_client",
    "build_futu_client",
    "load_futu_config",
    "save_futu_config",
]

logger = logging.getLogger(__name__)

#: 设置库里属于富途的全部键（KV 存储没有列举接口，只能按名单读）。
_SETTING_KEYS = (KEY_ENABLED, KEY_APP_KEY, KEY_BASE_URL)


def load_futu_config(store: Any = None) -> FutuConfig | None:
    """读设置库与环境变量，合并出最终配置。

    Args:
        store: 可选设置库（测试注入）；默认取进程级单例。

    Returns:
        AppKey 与接口地址都没配时返回 None（表示"未接入富途"）。
    """
    store = store or get_app_settings_store()
    mapping: dict[str, Any] = {}
    for key in _SETTING_KEYS:
        value = store.get(key)
        if value is not None:
            mapping[key] = value
    stored = from_mapping(mapping)
    return merge(stored, from_env())


def save_futu_config(
    *,
    app_key: str | None = None,
    base_url: str | None = None,
    enabled: bool = True,
    store: Any = None,
) -> FutuConfig:
    """把配置写进设置库（环境变量仍然优先，便于临时覆盖）。

    Args:
        app_key: 桌面端 AppKey；传 None 表示保留设置库里已有的值。
        base_url: 桌面端 HTTP 地址；传 None 表示保留已有值。
        enabled: 是否启用富途链路。
        store: 可选设置库（测试注入）。

    Returns:
        写入后的配置对象。
    """
    store = store or get_app_settings_store()
    old_key = str(store.get(KEY_APP_KEY) or "").strip()
    old_url = str(store.get(KEY_BASE_URL) or "").strip()
    resolved_key = old_key if app_key is None else app_key.strip()
    resolved_url = (old_url if base_url is None else base_url.strip()) or DEFAULT_BASE_URL
    store.set(KEY_ENABLED, "1" if enabled else "0")
    store.set(KEY_APP_KEY, resolved_key)
    store.set(KEY_BASE_URL, resolved_url)
    return FutuConfig(enabled=enabled, app_key=resolved_key, base_url=resolved_url)


def build_futu_client(config: FutuConfig | None) -> FutuClient | None:
    """按配置构造客户端；未配置或未启用时返回 None。"""
    if config is None or not config.is_usable():
        return None
    return FutuClient(config.app_key, base_url=config.base_url)


def attach_futu_client(app: Any, store: Any = None) -> FutuClient | None:
    """读取配置、构造客户端并挂到 app.state.gateway 上（热更新入口）。

    Args:
        app: FastAPI 应用实例，需要已有 app.state.gateway。
        store: 可选设置库（测试注入）。

    Returns:
        挂上去的客户端；未配置返回 None。
    """
    config = load_futu_config(store)
    client = build_futu_client(config)
    app.state.futu_client = client
    gateway = getattr(app.state, "gateway", None)
    if gateway is not None:
        gateway.futu_client = client
    if client is not None:
        logger.info("富途桌面端行情已接入（%s）", client.base_url)
    return client
