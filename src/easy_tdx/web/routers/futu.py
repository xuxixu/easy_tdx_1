"""富途桌面端 HTTP WebAPI 接入配置路由：读写 AppKey、热更新、连接自检。

配置落 settings.db（futu.* 键），保存后立即重建客户端并挂到网关上，
不需要重启服务。环境变量（EASY_TDX_FUTU_*）优先级更高，用于临时覆盖。
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

router = APIRouter(tags=["futu"])

logger = logging.getLogger(__name__)

#: 常见错误的处理提示，直接展示在自检结果里，省去用户猜错误码。
_FUTU_ERROR_HINTS = {
    -1002: "尚未订阅该行情，检查桌面端是否允许订阅或订阅额度是否用尽",
    -12009: "权限不足：在富途桌面端检查行情权限",
    -12011: "请求被限流，请稍后重试",
    -12301: "富途接口超时，请稍后重试",
}


class FutuConfigIn(BaseModel):
    """保存富途配置的请求体。"""

    app_key: str | None = Field(
        None, max_length=200, description="桌面端「外部接口」AppKey；省略或 null 表示沿用已保存值"
    )
    base_url: str | None = Field(
        None, max_length=500, description="桌面端 HTTP 地址；省略或 null 表示沿用已保存值"
    )
    enabled: bool = Field(True, description="是否启用富途链路")


class FutuStatus(BaseModel):
    """富途接入状态（不回显完整 AppKey）。"""

    enabled: bool
    configured: bool
    active: bool
    app_key_masked: str
    base_url: str
    source: str
    error: str | None = None


class FutuTestResult(BaseModel):
    """连接自检结果。"""

    ok: bool
    message: str
    elapsed_ms: int | None = None


def _mask(key: str) -> str:
    """打码 AppKey：只留前 4 位与后 4 位。"""
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}{'*' * max(len(key) - 8, 4)}{key[-4:]}"


def _status(app: Any) -> FutuStatus:
    from easy_tdx.futu import from_env
    from easy_tdx.web.futu_runtime import load_futu_config

    config = load_futu_config()
    client = getattr(app.state, "futu_client", None)
    enabled = bool(config and config.enabled)
    return FutuStatus(
        enabled=enabled,
        configured=bool(config and config.base_url.strip()),
        active=client is not None,
        app_key_masked=_mask(config.app_key if config else ""),
        base_url=(config.base_url if config else ""),
        source="env" if from_env() is not None else ("settings" if config else "none"),
    )


@router.get("/futu/status", response_model=FutuStatus)
async def futu_status(request: Request) -> FutuStatus:
    """查看富途接入状态（AppKey 打码）。"""
    return _status(request.app)


@router.put("/futu/config", response_model=FutuStatus)
async def futu_save_config(payload: FutuConfigIn, request: Request) -> FutuStatus:
    """保存富途配置并立即热更新客户端。"""
    from easy_tdx.web.futu_runtime import attach_futu_client, save_futu_config

    save_futu_config(
        app_key=payload.app_key,
        base_url=payload.base_url,
        enabled=payload.enabled,
    )
    try:
        attach_futu_client(request.app)
    except Exception as exc:  # noqa: BLE001 — 配置已存盘，热更新失败不该回滚
        logger.warning("富途配置已保存，但客户端重建失败: %s", exc)
        return _status(request.app).model_copy(update={"error": str(exc)})
    return _status(request.app)


@router.post("/futu/test", response_model=FutuTestResult)
async def futu_test(request: Request) -> FutuTestResult:
    """查询订阅额度，验证桌面端是否可达、AppKey 是否通过校验。"""
    from easy_tdx.futu import FutuApiError

    client = getattr(request.app.state, "futu_client", None)
    if client is None:
        return FutuTestResult(ok=False, message="富途未配置或未启用")
    started = time.monotonic()
    try:
        await asyncio.to_thread(client.health_check)
    except FutuApiError as exc:
        message = f"接口报错: {exc}"
        if exc.status == 401:
            hint = "AppKey 校验失败：核对桌面端「外部接口设置」里的 AppKey"
        else:
            hint = _FUTU_ERROR_HINTS.get(exc.code if exc.code is not None else 0, "")
        if hint:
            message += f"（{hint}）"
        return FutuTestResult(ok=False, message=message)
    except Exception as exc:  # noqa: BLE001 — 网络异常也按自检失败返回
        return FutuTestResult(ok=False, message=f"请求失败: {exc}")
    elapsed = int((time.monotonic() - started) * 1000)
    return FutuTestResult(ok=True, message="连接正常", elapsed_ms=elapsed)
