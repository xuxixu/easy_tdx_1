"""本地 vipdoc 日线库的定时增量刷新调度器（Web 运行态专用）。

为什么需要它
------------
强势股排名 / 涨停生态等离线功能读的是本地 .day 文件。数据停在建设当天，
排名就会一直给出「昨天的强度」。这里是低频后台任务：**每个交易日收盘后**
把还没落定当天日线的文件补齐，让排名长期保持新鲜。

硬约束（决定实现形态）
----------------------
1. 扫描 + 取数是同步重活（5000+ 只走协议），必须丢到线程里跑，
   否则会卡死事件循环、整个服务无响应；
2. 刷新是**增量**的：只看「最后一根 bar 日期落后于当前交易日」的文件，
   日常通常只有几十到几百只需要补，秒级~分钟级完成；
3. 收盘后才判定过期（15:30 之前不认为当天数据已落定），避免盘中空转；
4. 失败绝不中断服务：单只失败计入 failures，调度器只记日志继续下一轮。

配置（环境变量）：
    EASY_TDX_VIPDOC_REFRESH=0        关闭定时刷新（默认 1 开启）
    EASY_TDX_VIPDOC_REFRESH_INTERVAL 轮询间隔秒数（默认 3600，即每小时检查一次）
    EASY_TDX_VIPDOC_REFRESH_WORKERS  并发线程数（默认 8）
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["VipdocRefresher", "refresh_enabled", "resolve_vipdoc_dir"]

_ENV_DISABLE = "EASY_TDX_VIPDOC_REFRESH"
_ENV_INTERVAL = "EASY_TDX_VIPDOC_REFRESH_INTERVAL"
_ENV_WORKERS = "EASY_TDX_VIPDOC_REFRESH_WORKERS"
_DEFAULT_INTERVAL = 3600.0
_DEFAULT_WORKERS = 8


def refresh_enabled() -> bool:
    """是否启用定时刷新（E2E mock 态与显式关闭都不跑）。"""
    if os.environ.get(_ENV_DISABLE, "1").strip() == "0":
        return False
    if os.environ.get("EASY_TDX_E2E_MOCK", "").strip() == "1":
        return False
    return True


def _interval() -> float:
    raw = os.environ.get(_ENV_INTERVAL, "").strip()
    try:
        v = float(raw) if raw else _DEFAULT_INTERVAL
    except ValueError:
        return _DEFAULT_INTERVAL
    return v if v > 0 else _DEFAULT_INTERVAL


def _workers() -> int:
    raw = os.environ.get(_ENV_WORKERS, "").strip()
    try:
        v = int(raw) if raw else _DEFAULT_WORKERS
    except ValueError:
        return _DEFAULT_WORKERS
    return max(1, min(v, 16))


def resolve_vipdoc_dir() -> str | None:
    """当前生效的 vipdoc 目录：已存设置 > 自动检测；都没有返回 None。

    与 /market/strength、涨停生态同一解析口径——刷新器只刷新
    「系统实际在读的那个目录」，不另开一份。
    """
    try:
        from easy_tdx.web.app_settings_store import get_app_settings_store

        stored = get_app_settings_store().get("vipdoc")
    except Exception:  # noqa: BLE001 — 设置库不可用不影响自动检测
        stored = None
    if stored:
        return str(stored)
    try:
        from easy_tdx.offline.paths import detect_tdx_home

        home = detect_tdx_home()
        if home is None:
            return None
        vipdoc = home / "vipdoc"
        return str(vipdoc) if vipdoc.is_dir() else None
    except Exception:  # noqa: BLE001
        return None


@dataclass
class RefreshState:
    """最近一次刷新的可观测状态（供 /us-radar/status 类似接口或日志查看）。"""

    enabled: bool = False
    running: bool = False
    last_run_at: float = 0.0
    last_expected: int = 0
    last_refreshed: int = 0
    last_up_to_date: int = 0
    last_failed: int = 0
    last_seconds: float = 0.0
    last_error: str = ""
    runs: int = 0
    failures: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "running": self.running,
            "last_run_at": self.last_run_at,
            "last_expected": self.last_expected,
            "last_refreshed": self.last_refreshed,
            "last_up_to_date": self.last_up_to_date,
            "last_failed": self.last_failed,
            "last_seconds": self.last_seconds,
            "last_error": self.last_error,
            "runs": self.runs,
            "failures": self.failures[:10],
        }


class VipdocRefresher:
    """定时增量刷新 vipdoc 日线库。start/stop 由 app.py lifespan 管理。"""

    def __init__(
        self,
        interval: float | None = None,
        *,
        enabled: bool | None = None,
        workers: int | None = None,
    ) -> None:
        self._interval = interval if interval is not None else _interval()
        self._workers = workers if workers is not None else _workers()
        self._enabled = enabled if enabled is not None else refresh_enabled()
        self._task: asyncio.Task[None] | None = None
        # 线程锁：刷新在线程里跑，防「定时 + 手动」并发重入
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self.state = RefreshState(enabled=self._enabled)

    def start(self) -> None:
        if not self._enabled:
            logger.info("vipdoc 定时刷新未启用（mock 态或显式关闭）")
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())
            logger.info("VipdocRefresher 启动（间隔 %.0fs，%d 线程）", self._interval, self._workers)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            return self.state.as_dict()

    async def _run(self) -> None:
        while True:
            try:
                await self._refresh_once()
                await asyncio.sleep(self._interval)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — 调度器永不因单次失败退出
                logger.warning("vipdoc 刷新调度异常", exc_info=True)
                await asyncio.sleep(self._interval)

    async def _refresh_once(self) -> None:
        """跑一轮刷新；已有刷新在进行时直接跳过（不排队堆积）。"""
        if self._lock.locked():
            return
        vipdoc = resolve_vipdoc_dir()
        if not vipdoc:
            return
        with self._state_lock:
            self.state.running = True
        try:
            result = await asyncio.to_thread(self._do_refresh, vipdoc)
        finally:
            with self._state_lock:
                self.state.running = False
                self.state.runs += 1
        if result:
            with self._state_lock:
                self.state.last_run_at = time.time()
                self.state.last_expected = int(result.get("expected_date", 0))
                self.state.last_refreshed = int(result.get("refreshed", 0))
                self.state.last_up_to_date = int(result.get("up_to_date", 0))
                self.state.last_failed = int(result.get("failed", 0))
                self.state.last_seconds = float(result.get("seconds", 0.0))
                self.state.last_error = str(result.get("error") or "")
                self.state.failures = list(result.get("failures", []))
            if result.get("refreshed"):
                logger.info(
                    "vipdoc 增量刷新完成：补 %d 只 / 最新 %d 只 / 失败 %d 只，耗时 %.1fs",
                    result.get("refreshed"),
                    result.get("up_to_date"),
                    result.get("failed"),
                    result.get("seconds", 0.0),
                )

    def _do_refresh(self, vipdoc: str) -> dict[str, Any] | None:
        from easy_tdx.offline.seeder import refresh_vipdoc

        with self._lock:
            try:
                return refresh_vipdoc(vipdoc, workers=self._workers)
            except Exception as exc:  # noqa: BLE001 — 失败只记录，不抛出
                logger.warning("vipdoc 增量刷新失败: %s", exc, exc_info=True)
                with self._state_lock:
                    self.state.last_error = str(exc)[:200]
                return None

