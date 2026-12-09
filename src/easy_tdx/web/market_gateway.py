"""统一取数网关：按市场把请求分流到正确的协议栈。

为什么需要这一层
----------------
同一个"取某只票日 K"的调用，在不同市场下要打到**完全不同的连接**上：

===========  =======================================  =====================
市场          协议栈                                    客户端
===========  =======================================  =====================
A 股(SH/SZ/BJ)  MAC 协议（0x0465 等）                 ``AsyncMacClient``
美股(US)        MAC **扩展市场**协议（0x122F）         ``AsyncMacExClient``
===========  =======================================  =====================

两条栈连的是不同主机、不同端口（7709 vs 7727）、走不同命令号，
互相发不了对方的请求。把这个分流逻辑藏在路由层里重复写，迟早会漏；
这里收成唯一出口，路由只管调 :class:`MarketGateway`。

契约
----
四个取数方法（``bars`` / ``minute`` / ``quotes`` / ``transactions``）返回的
DataFrame **列结构一致**，调用方无需关心走了哪条栈：

* 时间列：日线及以上是 ``date``，分钟线是 ``datetime``（对齐 ``/bars`` 旧契约）
* 行情列：``open`` / ``close`` / ``high`` / ``low`` / ``vol`` / ``amount``
* ``amount`` 缺失时按 ``close × vol`` 补齐（外盘接口未必给成交额）
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, timedelta
from typing import Any, Final

import pandas as pd

from easy_tdx.markets import (
    MARKET_US,
    ex_market_value,
    ex_market_values,
    is_ex,
    is_hk,
    is_us,
    normalize_market,
    resolve_ex_market,
)

logger = logging.getLogger(__name__)


def _today_date() -> date:
    """当前日期（单独成函数便于单测固定“今天”）。"""
    return date.today()


# 规整后保持的列顺序（与 /bars 既有契约一致）
_NORMAL_COLS = ["open", "close", "high", "low", "vol", "amount"]

#: 美国股票代码长度上限（美股 ticker 最长 5 字符，如 ``BRK.B`` 类更长写法）。
#: A股是固定 6 位数字，这里放宽以便两类代码共用同一套校验。
_MAX_CODE_LEN = 12


class MarketGateway:
    """按市场分流取数的统一网关。

    构造时注入各协议栈客户端；缺失的客户端对应市场在调用时抛
    :class:`~easy_tdx.exceptions.TdxConnectionError`，而不是启动即崩——
    这样美股连接失败不会连累 A 股功能。

    Args:
        mac_client: ``AsyncMacClient``，A 股 MAC 协议栈。
        tdx_client: ``AsyncTdxClient``，标准协议栈（A 股兜底）。
        mac_ex_client: ``AsyncMacExClient``，美股 / 期货扩展市场栈。
        futu_client: :class:`easy_tdx.futu.FutuClient`，港美股富途桌面端 WebAPI
            （优先于扩展栈；未配置时为 None，行为与改造前一致）。
    """

    def __init__(
        self,
        mac_client: Any = None,
        tdx_client: Any = None,
        mac_ex_client: Any = None,
        mock_mode: bool = False,
        futu_client: Any = None,
    ) -> None:
        self.mac_client = mac_client
        self.tdx_client = tdx_client
        self.mac_ex_client = mac_ex_client
        self.mock_mode = mock_mode
        # 富途优先、TDX 兜底：为 None 时所有分支行为与改造前完全一致
        self.futu_client = futu_client
        # 富途熔断：桌面端 OpenD 未启动/无响应时，每次港美股请求都会在它身上
        # 空等 15s（FutuClient 默认超时）才回落快照。这里加一个负缓存：
        # 一次 3s 试调用失败即进入 60s 冷却，冷却期内直接跳过富途，
        # 到期自动重试（OpenD 起来后自然恢复），避免可选数据源拖垮整站。
        self._futu_down_until = 0.0

    # ------------------------------------------------------------------ #
    # 内部工具
    # ------------------------------------------------------------------ #

    #: 富途单次试调用上限（秒）——超过即判熔断，远小于其默认 15s。
    _FUTU_TRY_TIMEOUT: Final = 3.0
    #: 富途熔断冷却时长（秒）——冷却期内跳过富途直走快照/TDX。
    _FUTU_COOLDOWN_S: Final = 60.0

    def _futu_ready(self) -> bool:
        """富途当前是否可尝试（已接入且不在熔断冷却期）。"""
        if self.futu_client is None:
            return False
        return time.monotonic() >= self._futu_down_until

    def _futu_trip(self, exc: object | None = None) -> None:
        """记录一次富途失败并进入冷却期（下次港美股请求不再空等）。"""
        self._futu_down_until = time.monotonic() + self._FUTU_COOLDOWN_S
        logger.warning(
            "富途桌面端无响应，%.0fs 内跳过富途、直走快照/TDX 兜底: %s",
            self._FUTU_COOLDOWN_S,
            exc,
        )

    @property
    def us_available(self) -> bool:
        """美股是否可用（富途接入时即使扩展栈断了也算可用）。"""
        return self.mock_mode or self.mac_ex_client is not None or self.futu_client is not None

    @property
    def hk_available(self) -> bool:
        """港股是否可用（与美股共用扩展栈；富途接入时单独可用）。"""
        return self.mock_mode or self.mac_ex_client is not None or self.futu_client is not None

    @property
    def ex_available(self) -> bool:
        """扩展市场（港股 + 美股）是否有任意一条数据链路可用。"""
        return self.mock_mode or self.mac_ex_client is not None or self.futu_client is not None

    def _require_ex_client(self, token: str) -> Any:
        """取扩展市场客户端，缺失时给一条指明市场与端口的报错。"""
        if self.mac_ex_client is None:
            from easy_tdx.exceptions import TdxConnectionError
            from easy_tdx.markets import market_label

            raise TdxConnectionError(
                f"{market_label(token)}数据需要 MAC 扩展市场协议栈（端口 7727），当前未连接。"
                "请检查网络或服务器设置。"
            )
        return self.mac_ex_client

    # 兼容旧调用点：内部已统一走 _require_ex_client
    _require_us_client = _require_ex_client

    @staticmethod
    def _normalize_columns(df: pd.DataFrame, daily_plus: bool) -> pd.DataFrame:
        """把客户端原始输出规整到统一列契约。

        Args:
            df: 客户端返回的 DataFrame。
            daily_plus: True=日线及以上（时间列归一为 ``date``）。
        """
        if df is None or df.empty:
            return pd.DataFrame() if df is None else df

        out = df.copy()
        # 外盘 K 线带 float_shares（流通股本），对回测无用，统一丢弃
        out = out.drop(columns=[c for c in ("float_shares", "desc") if c in out.columns])

        time_col = "date" if daily_plus else "datetime"
        if "datetime" in out.columns:
            parsed = pd.to_datetime(out["datetime"], errors="coerce")
            if daily_plus:
                out["datetime"] = parsed.dt.normalize()
            out = out.rename(columns={"datetime": time_col})

        cols = [c for c in [time_col, *_NORMAL_COLS] if c in out.columns]
        cols += [c for c in out.columns if c not in cols]
        out = out[cols]

        # 成交额缺失时按 close×vol 补齐，保证下游收益类计算不会拿到 NaN
        if "amount" in out.columns and "close" in out.columns and "vol" in out.columns:
            if out["amount"].isna().all():
                out["amount"] = (out["close"] * out["vol"]).round(2)
        return out

    @staticmethod
    def _is_daily_plus(category: Any) -> bool:
        """日线及以上周期判定（枚举值无序，必须查表）。"""
        from easy_tdx._df import _category_to_minutes

        return _category_to_minutes(int(category)) is None

    # ------------------------------------------------------------------ #
    # 富途桌面端 HTTP WebAPI 分支（港股 / 美股）
    #
    # 定位：港美股的首选数据源，TDX 扩展栈（端口 7727）降为兜底。任何异常、
    # 空表都在这里吞掉并返回 None，由调用点继续走原来的 TDX 路径——这样
    # 桌面端未启动 / AppKey 配错 / 限流时，用户看到的只是数据源徽标变化，
    # 而不是整片 503。
    # ------------------------------------------------------------------ #

    #: 通达信 KlineCategory → 富途 ktype（富途无 3 分钟线，MIN_3 按 1 分钟取）。
    _FUTU_KTYPE: dict[int, int] = {
        0: 6,  # MIN_5
        1: 7,  # MIN_15
        2: 8,  # MIN_30
        3: 9,  # MIN_60
        4: 2,  # DAY
        5: 3,  # WEEK
        6: 4,  # MONTH
        7: 1,  # MIN_1
        8: 1,  # MIN_3（富途无此周期）
        9: 5,  # YEAR
        10: 11,  # SEASON → 季度
        11: 5,  # YEAR_ALT
    }

    #: 富途历史 K 线单页上限（文档硬限制 370）。
    _FUTU_KLINE_PAGE = 370

    #: 单次取数最多翻页数，防止异常 next_time 造成死循环。
    _FUTU_MAX_PAGES = 8

    @staticmethod
    def _futu_symbol(token: str, code: str) -> str:
        """内部标的令牌 → 富途标的（US + AAPL → US.AAPL）。"""
        return f"{token}.{code}"

    #: 分钟线每个交易日的根数（用于估算历史窗口）。
    _FUTU_BARS_PER_DAY: dict[int, int] = {
        0: 48,  # MIN_5
        1: 16,  # MIN_15
        2: 8,  # MIN_30
        3: 4,  # MIN_60
        7: 240,  # MIN_1（港股约 330、美股约 390，取小值保守估计）
        8: 80,  # MIN_3
    }

    @staticmethod
    def _futu_span_days(category: Any, need: int) -> int:
        """按周期估算覆盖 need 根 K 线的自然日窗口（桌面端只能从旧到新翻页）。"""
        value = int(category)
        per_day = MarketGateway._FUTU_BARS_PER_DAY.get(value)
        if per_day is not None:
            # 1.7 倍覆盖周末/节假日，+10 天兜底
            return max(7, int(need / per_day * 1.7) + 10)
        if value == 4:  # 日线：每年约 245 根
            return int(need * 1.8) + 30
        if value == 5:  # 周线
            return int(need * 7.5) + 60
        if value == 6:  # 月线
            return int(need * 32) + 100
        if value in (9, 11):  # 年线
            return int(need * 370) + 400
        return int(need * 95) + 200  # 季线

    def _futu_bars_sync(
        self,
        token: str,
        code: str,
        category: Any,
        start: int,
        count: int,
        adjust: Any,
    ) -> pd.DataFrame:
        """同步取富途 K 线并映射到统一列契约（调用方丢线程池）。

        桌面端只能按 begin_time 从旧到新翻页，单页上限 1000（这里取 370）。
        先按周期估算覆盖 start+count 根的时间窗，翻完整个窗口后再取最新
        start+count 根，语义与 TDX 的 start(自最新向前偏移) / count 对齐。
        """
        from datetime import datetime, timedelta

        from easy_tdx.futu.models import klines_to_frame

        client = self.futu_client
        ktype = self._FUTU_KTYPE.get(int(category))
        if ktype is None:
            raise ValueError(f"富途不支持该 K 线周期: {category}")
        autype = 0 if adjust is None else int(adjust)
        need = max(int(count), 1) + max(int(start), 0)
        end = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
        begin = (datetime.now() - timedelta(days=self._futu_span_days(category, need))).strftime(
            "%Y-%m-%d"
        )
        collected: dict[str, tuple[float, str, dict[str, Any]]] = {}
        cursor = ""
        for _ in range(self._FUTU_MAX_PAGES):
            data = client.history_kline(
                self._futu_symbol(token, code),
                ktype=ktype,
                begin=begin,
                end=end,
                num=self._FUTU_KLINE_PAGE,
                autype=autype,
                next_req_key=cursor,
            )
            rows = data.get("kl_list") or []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                raw_ts = row.get("timestamp")
                try:
                    stamp = float(raw_ts) if raw_ts is not None else 0.0
                except TypeError, ValueError:
                    stamp = 0.0
                time_text = str(row.get("time") or "")
                collected[time_text or f"{stamp}"] = (stamp, time_text, row)
            next_key = str(data.get("next_req_key") or "")
            if not rows or not next_key or next_key == cursor:
                break
            cursor = next_key
        if not collected:
            return pd.DataFrame()
        ordered = [
            item[2]
            for item in sorted(
                collected.values(), key=lambda item: (item[0], item[1]), reverse=True
            )
        ]
        offset = max(int(start), 0)
        window = ordered[offset : offset + max(int(count), 1)]
        return klines_to_frame(window, daily_plus=self._is_daily_plus(category), token=token)

    def _futu_minute_sync(self, token: str, code: str) -> pd.DataFrame:
        """同步取富途当日分时（get-rt 的平铺 rt_list）并转成逐分钟平表。"""
        from easy_tdx.futu.models import minute_to_frame

        rows = self.futu_client.rt_data(self._futu_symbol(token, code))
        return minute_to_frame(rows, token=token)

    def _futu_quotes_sync(self, token: str, codes: list[str]) -> pd.DataFrame:
        """同步取富途批量报价（轻量快照，无五档盘口）。"""
        from easy_tdx.futu.models import quotes_to_frame

        rows = self.futu_client.stock_quote([self._futu_symbol(token, c) for c in codes])
        return quotes_to_frame(rows, token=token)

    def _futu_transactions_sync(
        self, token: str, code: str, count: int, start: int
    ) -> pd.DataFrame:
        """同步取富途当日逐笔（get-ticker，单次上限 750 笔）。"""
        from easy_tdx.futu.models import tickers_to_frame

        if int(start) > 0:
            # 富途逐笔无偏移语义，带偏移的请求交给 TDX，避免返回错位数据
            return pd.DataFrame()
        symbol = self._futu_symbol(token, code)
        data = self.futu_client.rt_ticker(symbol, num=min(max(int(count), 1), 750))
        return tickers_to_frame(data, token=token)

    async def _try_futu_bars(
        self,
        token: str,
        code: str,
        category: Any,
        start: int,
        count: int,
        adjust: Any,
    ) -> pd.DataFrame | None:
        """富途 K 线尝试；未接入 / 失败 / 空表返回 None 表示"继续走 TDX"。"""
        if not self._futu_ready():
            return None
        try:
            df = await asyncio.wait_for(
                _run_blocking(
                    self._futu_bars_sync, token, code, category, start, count, adjust
                ),
                timeout=self._FUTU_TRY_TIMEOUT,
            )
        except Exception as exc:  # noqa: BLE001 — 富途任何失败都回落 TDX
            self._futu_trip(exc)
            return None
        if df is None or df.empty:
            logger.info("富途 K 线为空，回落 TDX 扩展栈 (%s%s)", token, code)
            return None
        return _with_source(df, "futu")

    async def _try_futu_minute(self, token: str, code: str) -> pd.DataFrame | None:
        """富途分时尝试；空表（非交易日 / 无权限）返回 None。"""
        if not self._futu_ready():
            return None
        try:
            df = await asyncio.wait_for(
                _run_blocking(self._futu_minute_sync, token, code),
                timeout=self._FUTU_TRY_TIMEOUT,
            )
        except Exception as exc:  # noqa: BLE001
            self._futu_trip(exc)
            return None
        if df is None or df.empty:
            logger.info("富途分时为空，回落 TDX 扩展栈 (%s%s)", token, code)
            return None
        return _with_source(df, "futu")

    async def _try_futu_quotes(self, token: str, codes: list[str]) -> pd.DataFrame | None:
        """富途报价尝试；含板块代码或全空价格时返回 None。"""
        if not self._futu_ready() or not codes:
            return None
        # 板块指数（HK0285 / US0467）富途不覆盖，整批交给 TDX 处理
        if any(_board_code_re().match(c) for c in codes):
            return None
        try:
            df = await asyncio.wait_for(
                _run_blocking(self._futu_quotes_sync, token, codes),
                timeout=self._FUTU_TRY_TIMEOUT,
            )
        except Exception as exc:  # noqa: BLE001
            self._futu_trip(exc)
            return None
        if not self._tdx_usable(df):
            logger.info("富途报价全空，回落 TDX 扩展栈 (%s)", token)
            return None
        return _with_source(df, "futu")

    async def _try_futu_transactions(
        self, token: str, code: str, count: int, start: int
    ) -> pd.DataFrame | None:
        """富途逐笔尝试；空表返回 None。"""
        if not self._futu_ready():
            return None
        try:
            df = await asyncio.wait_for(
                _run_blocking(self._futu_transactions_sync, token, code, count, start),
                timeout=self._FUTU_TRY_TIMEOUT,
            )
        except Exception as exc:  # noqa: BLE001
            self._futu_trip(exc)
            return None
        if df is None or df.empty:
            logger.info("富途逐笔为空，回落 TDX 扩展栈 (%s%s)", token, code)
            return None
        return _with_source(df, "futu")

    # ------------------------------------------------------------------ #
    # 对外接口
    # ------------------------------------------------------------------ #

    #: 扩展市场协议单次返回上限（实测：请求 count=800 也只返回 700 根）。
    _EX_KLINE_PAGE_CAP = 700

    #: 扩展栈报价的档位字段名 → 与 A 股标准协议 / 前端一致的名字。
    #:
    #: 扩展栈给的是 ``bid_price`` / ``bid2_price`` / ``bid_volume`` 这类写法，
    #: 而 A 股标准协议与前端 ``SecurityQuote`` 一律用 ``bid1`` / ``bid2`` /
    #: ``bid_vol1``。不归一化的话，即使服务端返回了盘口，前端 ``hasDepth``
    #: （按 ``bid${i}`` 取）仍判定为无深度，只能降级显示快照。
    _EX_DEPTH_ALIASES: dict[str, str] = {
        "bid_price": "bid1",
        "ask_price": "ask1",
        "bid_volume": "bid_vol1",
        "ask_volume": "ask_vol1",
        **{f"bid{i}_price": f"bid{i}" for i in range(2, 6)},
        **{f"ask{i}_price": f"ask{i}" for i in range(2, 6)},
        **{f"bid{i}_volume": f"bid_vol{i}" for i in range(2, 6)},
        **{f"ask{i}_volume": f"ask_vol{i}" for i in range(2, 6)},
    }

    def _normalize_ex_quotes(self, df: pd.DataFrame) -> pd.DataFrame:
        """把扩展栈报价规整到与 A 股同构的契约。

        两件事：
        1. 档位列名 ``bid_price`` / ``bid2_price`` / ``bid_volume`` → ``bid1`` /
           ``bid2`` / ``bid_vol1``（前端 ``SecurityQuote`` 按 ``bid${i}`` 读）。
        2. 补 ``price`` 列。扩展栈的"最新价"叫 ``close``，A 股标准协议叫
           ``price``；不在这里统一，下游就得各自打补丁 —— 前端 ``normalizeQuote``
           与 SSE 的 ``_df_to_dicts`` 目前确实都各自补了一次。出口统一后这两处
           变成冗余但无害，将来新增调用方也不必再想这件事。
        """
        if df is None or df.empty:
            return df
        out = df
        mapping = {k: v for k, v in self._EX_DEPTH_ALIASES.items() if k in out.columns}
        if mapping:
            out = out.rename(columns=mapping)
        if "price" not in out.columns and "close" in out.columns:
            out = out.copy()
            out["price"] = out["close"]
        return out

    async def _ex_kline(
        self,
        client: Any,
        ex_market: int,
        code: str,
        period: Any,
        start: int,
        count: int,
        adjust: Any,
    ) -> pd.DataFrame:
        """扩展栈 K 线：自动续取以凑满 ``count`` 根。

        扩展市场协议单次最多返回 700 根。旧实现把 ``count`` 原样透传，而调用方
        （前端 ``fetchBars``）按「本页返回 count 根」用固定 800 步进翻页，于是
        **每页静默漏掉 100 根**。实测 AAPL 日K：页0 = 2024-01-03→2026-10-16，
        页1(start=800) = 2020-10-27→2023-08-09，中间 2023-08-10 ~ 2024-01-02
        约 100 个交易日整段缺失 —— 直接影响「取最近 3 年日K」的完整性。

        这里按实际返回根数续取，直到凑满 ``count`` 或服务端取尽。
        """
        frames: list[pd.DataFrame] = []
        got = 0
        cursor = start
        while got < count:
            want = count - got
            df = await client.goods_kline(ex_market, code, period, cursor, want, adjust)
            n = 0 if df is None or df.empty else len(df)
            if n == 0:
                break
            frames.append(df)
            got += n
            cursor += n
            # 单页未达协议上限且不足所需 → 服务端已无更多数据
            if n < min(want, self._EX_KLINE_PAGE_CAP):
                break
        if not frames:
            return pd.DataFrame()
        if len(frames) == 1:
            return frames[0]
        out = pd.concat(frames, ignore_index=True)
        # 续取出来的第二页是**更旧**的数据，直接拼在尾部会让时间列变成
        # 「新→旧→更旧」的非单调序列，而下游（K 线图、指标计算、回测、
        # _attach_derived 的 pre_close=shift(1)）一律假设按时间升序。
        # 这里统一按时间列稳定排序，保证与单页返回的语义一致。
        for col in ("datetime", "date"):
            if col in out.columns:
                out = out.sort_values(col, kind="stable").reset_index(drop=True)
                break
        return out

    async def bars(
        self,
        market: str,
        code: str,
        category: Any,
        start: int = 0,
        count: int = 800,
        adjust: Any = None,
    ) -> pd.DataFrame:
        """取 K 线，按市场自动分流。

        Args:
            market: 市场令牌，如 ``"US"`` / ``"HK"`` / ``"SH"``。
            code: 证券代码（美股为字母代码如 ``AAPL``，港股 5 位如 ``00700``）。
            category: ``KlineCategory`` 枚举。
            start/count: 偏移与根数。
            adjust: ``Adjust`` 枚举，None 表示不复权。

        Returns:
            统一列契约的 DataFrame；无数据时为空表。
        """
        from easy_tdx.web.convert import period_times_from_category

        token = normalize_market(market)

        if is_ex(token):
            if self.mock_mode:
                from easy_tdx.web.e2e_mock import mock_ex_bars

                return _with_source(mock_ex_bars(token, code, category, start, count), "tdx")
            # 真指数（HSI/HSCEI/HSTECH/DJI/IXIC/SPX/NDX）：TDX 无，走 HTTP 源
            if _routes_to_http(token, code):
                return await _run_blocking(_http_bars, token, code, category, start, count, adjust)
            futu_df = await self._try_futu_bars(token, code, category, start, count, adjust)
            if futu_df is not None:
                return futu_df
            client = self._require_ex_client(token)
            period, times = period_times_from_category(category)
            # 外盘扩展市场没有"多分钟周期"概念，times>1 时降级为单周期。
            # 必须走 _ex_kline 续取：协议单次上限 700 根，直接透传 count 会让
            # 按 800 步进的翻页每页漏 100 根（见 _ex_kline 文档）。
            df = await self._ex_kline(
                client,
                _resolve_ex_or_board(token, code),
                code,
                period,
                start,
                count,
                adjust if adjust is not None else 0,
            )
            return _with_source(
                self._normalize_columns(df, daily_plus=self._is_daily_plus(category)),
                "tdx",
            )

        # A 股：MAC 优先（支持复权）→ 标准协议兜底
        if self.mac_client is not None:
            try:
                period, times = period_times_from_category(category)
                df = await self.mac_client.get_stock_kline(
                    ex_market_value(token), code, period, start, count, times
                )
                return _with_source(
                    self._normalize_columns(df, daily_plus=self._is_daily_plus(category)),
                    "tdx",
                )
            except Exception as exc:  # noqa: BLE001 — 降级不中断
                logger.warning("MAC 取 K 线失败，降级标准协议 (%s%s): %s", token, code, exc)

        if self.tdx_client is None:
            from easy_tdx.exceptions import TdxConnectionError

            raise TdxConnectionError("行情客户端未连接")
        df = await self.tdx_client.get_security_bars(
            _market_enum(token), code, category, start, count
        )
        return _with_source(
            self._normalize_columns(df, daily_plus=self._is_daily_plus(category)), "tdx"
        )

    async def minute(self, market: str, code: str, query_date: int | None = None) -> pd.DataFrame:
        """取分时数据（分钟级），按市场自动分流。

        ``query_date``（YYYYMMDD）仅对外盘扩展栈生效，透传给 ``goods_tick_chart``
        取指定交易日的完整分时——美股盘前「今天」只有 1 根残留快照时用得上。
        HTTP 真指数旁路（qq 源）不支持按日查询，带 date 时忽略该参数。
        A 股路径不使用此参数。
        """
        token = normalize_market(market)

        if is_ex(token):
            if self.mock_mode:
                from easy_tdx.web.e2e_mock import mock_ex_minute

                return _with_source(mock_ex_minute(token, code, query_date), "tdx")
            if _routes_to_http(token, code):
                return await _run_blocking(_http_minute, token, code)
            futu_df = await self._try_futu_minute(token, code)
            if futu_df is not None:
                return futu_df
            client = self._require_ex_client(token)
            df = await client.goods_tick_chart(_resolve_ex_or_board(token, code), code, query_date)
            return _with_source(self._expand_ex_chart(df), "tdx")

        if self.tdx_client is None:
            from easy_tdx.exceptions import TdxConnectionError

            raise TdxConnectionError("行情客户端未连接")
        df = await self.tdx_client.get_minute_time_data(_market_enum(token), code)
        out = self._normalize_columns(df, daily_plus=False)
        out = await self._ashare_minute_fallback(token, code, out)
        return _with_source(out, "tdx")

    async def _ashare_minute_fallback(
        self, token: str, code: str, df: pd.DataFrame
    ) -> pd.DataFrame:
        """A 股当日分时落后时，回退到最近交易日的历史分时。

        实测部分通达信服务器在周末/收盘后仍把「当日」分时返回为上一交易日
        （如 2026-11-21 返回 11-19，而 11-20 的完整分时在历史接口里）。
        这里比较分时最后日期与本地日期：落后就向前找最近一个非周末交易日，
        逐日尝试 ``get_history_minute_time_data``，命中即返回。

        盘中（分时已是今天）不会触发，不增加常规请求开销。
        """
        if df is None or df.empty or "datetime" not in df.columns:
            return df
        if not hasattr(self.tdx_client, "get_history_minute_time_data"):
            return df
        try:
            latest = pd.to_datetime(df["datetime"], errors="coerce").max()
        except Exception:  # noqa: BLE001 — 时间列异常按现状返回，不阻断分时
            return df
        if pd.isna(latest) or latest.date() >= _today_date():
            return df
        today = _today_date()
        for offset in range(1, 11):
            day = today - timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            try:
                hist = await self.tdx_client.get_history_minute_time_data(
                    _market_enum(token), code, int(day.strftime("%Y%m%d"))
                )
            except Exception as exc:  # noqa: BLE001 — 单日失败继续向前找
                logger.warning("A股分时回退 %s%s %s 失败: %s", token, code, day, exc)
                continue
            if hist is not None and not hist.empty:
                logger.info("A股分时落后 %s，已回退到 %s 历史分时", latest.date(), day)
                return self._normalize_columns(hist, daily_plus=False)
        return df

    async def quotes(self, market: str, codes: list[str]) -> pd.DataFrame:
        """取批量报价，按市场自动分流。"""
        token = normalize_market(market)

        if is_ex(token):
            if self.mock_mode:
                from easy_tdx.web.e2e_mock import mock_ex_quotes

                return _with_source(mock_ex_quotes(token, codes), "tdx")
            futu_df = await self._try_futu_quotes(token, codes)
            if futu_df is not None:
                return futu_df
            http_codes = [c for c in codes if _routes_to_http(token, c)]
            tdx_codes = [c for c in codes if not _routes_to_http(token, c)]
            frames: list[pd.DataFrame] = []
            if http_codes:
                frames.append(await _run_blocking(_http_quotes, token, http_codes))
            if tdx_codes:
                frames.append(await self._ex_quotes_with_fallback(token, tdx_codes))
            if not frames:
                return pd.DataFrame()
            frames = [f for f in frames if f is not None and len(f)]
            if not frames:
                return pd.DataFrame()
            return frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)

        if self.tdx_client is None:
            from easy_tdx.exceptions import TdxConnectionError

            raise TdxConnectionError("行情客户端未连接")
        return _with_source(
            await self.tdx_client.get_security_quotes([(_market_enum(token), c) for c in codes]),
            "tdx",
        )

    async def _ex_quotes_with_fallback(self, token: str, codes: list[str]) -> pd.DataFrame:
        """扩展市场报价：7727 栈优先，失败/未连接/全空价格时回落免费快照源.

        免费快照（us_hk_snapshot，新浪主 + 东财 push2 备）是秒级快照，
        列契约与扩展栈不完全一致（新浪行无量/额与五档深度），但核心
        价量列齐全；行自带 ``source`` 标记（sina/em），这里不再整列
        覆盖——混批时逐行标记比整列标记准（见 :func:`_with_source`）。
        两路都失败时抛原语义的 TdxConnectionError（上层转 503）。
        """
        if self.mac_ex_client is not None:
            try:
                from easy_tdx.codec.bitmap import PresetField

                client = self.mac_ex_client
                stocks = [(_resolve_ex_or_board(token, c), c) for c in codes]
                # 必须显式要盘口字段：默认字段集（37 列）不含 bid/ask，
                # 港美股报价此前根本拿不到五档，前端只能降级成「实时快照」。
                df = await client.goods_quotes(
                    stocks,
                    PresetField.BASIC + PresetField.VOLUME + PresetField.HANDICAP,
                )
                if self._tdx_usable(df):
                    return _with_source(self._normalize_ex_quotes(df), "tdx")
                if df is not None and not df.empty:
                    logger.info("扩展栈 %s 返回全空价格（盘前/收盘后常见），回落免费快照源", token)
            except Exception as exc:  # noqa: BLE001 — 扩展栈失败走免费兜底
                logger.warning("扩展栈报价失败 %s，回落免费快照源: %s", token, exc)
        try:
            from easy_tdx.sources import us_hk_snapshot

            if us_hk_snapshot.is_enabled():
                df = await _run_blocking(us_hk_snapshot.fetch_quotes, [(c, token) for c in codes])
                if df is not None and not df.empty:
                    return df
        except Exception as exc:  # noqa: BLE001 — 兜底失败走原错误语义
            logger.warning("免费快照源报价失败 %s: %s", token, exc)
        from easy_tdx.exceptions import TdxConnectionError
        from easy_tdx.markets import market_label

        raise TdxConnectionError(
            f"{market_label(token)}报价不可用：扩展市场协议栈（端口 7727）"
            "未连接或取数失败，且免费快照源兜底失败。"
        )

    @staticmethod
    def _tdx_usable(df: Any) -> bool:
        """TDX 行可用性：非空且至少一只有价格。

        盘前/收盘后扩展栈常返回全空价格行（仅 pre_close），此时视同失败、
        走免费快照（其实测价即昨日收盘，ext 列另给实时扩展价）。
        部分空（个别标的缺价）不断整批——保留其余 TDX 行的深度数据。
        """
        return df is not None and not df.empty and not _all_prices_null(df)

    async def transactions(self, market: str, code: str, start: int = 0, count: int = 800) -> Any:
        """取当日逐笔成交，按市场自动分流。"""
        token = normalize_market(market)

        if is_ex(token):
            if self.mock_mode:
                return pd.DataFrame()
            if _routes_to_http(token, code):
                # 指数无逐笔：返回空表（上层显示"指数无逐笔成交"而不是 503）
                return pd.DataFrame()
            futu_df = await self._try_futu_transactions(token, code, count, start)
            if futu_df is not None:
                return futu_df
            client = self._require_ex_client(token)
            return _with_source(
                await client.goods_transaction(
                    _resolve_ex_or_board(token, code), code, None, start, count
                ),
                "tdx",
            )

        if self.tdx_client is None:
            from easy_tdx.exceptions import TdxConnectionError

            raise TdxConnectionError("行情客户端未连接")
        return _with_source(
            await self.tdx_client.get_transaction_data(_market_enum(token), code, start, count),
            "tdx",
        )

    # ------------------------------------------------------------------ #
    # 外盘专有
    # ------------------------------------------------------------------ #

    @staticmethod
    def _expand_ex_chart(df: pd.DataFrame) -> pd.DataFrame:
        """把外盘分时的 ``charts`` 内嵌字段展开成逐分钟行。

        扩展市场分时接口把整条分钟序列塞在一个 ``charts`` 列里（``[{'time',
        'price', 'avg', 'vol'}, ...]``），而 A 股分时是一行一分钟的平表。
        这里统一展开成平表，上层图表组件无需两套渲染逻辑。
        """
        if df is None or df.empty or "charts" not in df.columns:
            return _normalize_flat(df)

        rows: list[dict[str, Any]] = []
        for _, quote in df.iterrows():
            charts = quote.get("charts") or []
            base = {
                "market": quote.get("market"),
                "code": quote.get("code"),
                "name": quote.get("name"),
                "pre_close": quote.get("pre_close"),
            }
            for pt in charts:
                rows.append(
                    {
                        **base,
                        "datetime": pt.get("time"),
                        "price": pt.get("price"),
                        "avg_price": pt.get("avg"),
                        "vol": pt.get("vol"),
                    }
                )
        return pd.DataFrame(rows)

    async def us_symbol_list(self, start: int = 0, count: int = 5000) -> pd.DataFrame:
        """取美股标的列表（代码 / 中文名）。"""
        if self.mock_mode:
            from easy_tdx.web.e2e_mock import mock_ex_symbol_list

            return mock_ex_symbol_list(MARKET_US, start, count)
        client = self._require_ex_client(MARKET_US)
        return await client.goods_list(ex_market_value(MARKET_US), start=start, count=count)

    async def us_symbol_count(self) -> int:
        """美股标的总数。"""
        if self.mock_mode:
            from easy_tdx.web.e2e_mock import mock_ex_symbol_list

            return len(mock_ex_symbol_list(MARKET_US, 0, 100000))
        client = self._require_ex_client(MARKET_US)
        count: Any = await client.goods_count(ex_market_value(MARKET_US))
        return int(count)

    async def ex_symbol_list(self, market: str, start: int = 0, count: int = 3000) -> pd.DataFrame:
        """取外盘（港股/美股）标的列表。

        港股会遍历 5 个子市场并合并，返回值每行带 ``ex_market`` 标明来源子市场。

        Args:
            market: ``HK`` / ``US``。
            start/count: 分页参数（按每个子市场分别生效）。
        """
        token = normalize_market(market)
        if self.mock_mode:
            from easy_tdx.web.e2e_mock import mock_ex_symbol_list

            return mock_ex_symbol_list(token, start, count)
        client = self._require_ex_client(token)
        frames: list[pd.DataFrame] = []
        for ex_market in ex_market_values(token):
            try:
                df = await client.goods_list(ex_market, start=start, count=count)
            except Exception as exc:  # noqa: BLE001 — 单个子市场失败不阻断其余
                logger.warning("拉取 %s 子市场 %s 失败: %s", token, ex_market, exc)
                continue
            if df is None or df.empty:
                continue
            df = df.copy()
            df["ex_market"] = ex_market
            frames.append(df)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    async def ex_symbol_count(self, market: str) -> int:
        """外盘（港股/美股）标的总数（各子市场求和）。"""
        token = normalize_market(market)
        if self.mock_mode:
            from easy_tdx.web.e2e_mock import mock_ex_symbol_list

            return len(mock_ex_symbol_list(token, 0, 100000))
        client = self._require_ex_client(token)
        total = 0
        for ex_market in ex_market_values(token):
            try:
                total += int(await client.goods_count(ex_market) or 0)
            except Exception as exc:  # noqa: BLE001
                logger.warning("取 %s 子市场 %s 总数失败: %s", token, ex_market, exc)
        return total


def _normalize_flat(df: pd.DataFrame | None) -> pd.DataFrame:
    """分时平表兜底规整（无内嵌 charts 字段时原样返回）。"""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df
    out = df.drop(columns=[c for c in ("float_shares", "charts") if c in df.columns])
    return out


def _market_enum(token: str) -> Any:
    """规范令牌 → A 股 ``Market`` 枚举（仅 SH/SZ/BJ 可用）。

    港股/美股不会走到这里——它们在 :meth:`MarketGateway` 的四个取数方法里
    就被 :func:`is_ex` 分流到扩展市场栈了。
    """
    from easy_tdx.models.enums import Market

    return Market[token]


def _is_http_index(token: str, code: str) -> bool:
    """是否为 HTTP 源真指数（TDX 取不到，走新浪/腾讯）。"""
    from easy_tdx.sources.qq_index import is_http_index

    try:
        return is_http_index(token, code)
    except Exception:  # noqa: BLE001 — 判断失败按 TDX 路径走，不阻断
        return False


def _routes_to_http(token: str, code: str) -> bool:
    """扩展市场取数是否该旁路到 HTTP 源（bars/minute/quotes/transactions 共用一处判定）。

    判据单一来源：``_is_http_index`` 按 ``(market, code)`` 二元组查 ``QQ_MAP``
    ——不是"整个市场走旁路"，同一市场里只有 HSI/DJI 等少数真指数命中。
    四个取数方法因此都必须在 "已确认 is_ex" 之后逐个 code 调本函数，
    不要在这层按 token 做任何缓存或整市场短路。
    """
    return _is_http_index(token, code)


async def _run_blocking(func: Any, *args: Any) -> Any:
    """同步 HTTP 取数丢线程池（不阻塞事件循环）。"""
    import asyncio

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: func(*args))


def _http_bars(
    token: str, code: str, category: Any, start: int, count: int, adjust: Any
) -> pd.DataFrame:
    """真指数 K 线（同步，调用方丢线程池）。

    数据源优先级：AkShare 全历史（已安装时，日/周/月）→ 腾讯快照。
    返回帧带 ``source`` 列（ak/qq），上层据此标注数据来源与延时。

    AkShare（新浪日级）盘中不含今日未收盘 K（港股 10-12 盘中仍只到 10-09），
    而腾讯 fqkline 盘中即有今日半截 K。Ak 命中时用腾讯尾部补齐新日期，
    避免 K 线停在上周五、报价却已是周一价的割裂。
    """
    from easy_tdx.sources import ak_index

    cat_name = getattr(category, "name", str(category)).upper()
    # 分钟周期：腾讯 fqkline 对指数只回 1 根快照，且高频调用会被限流
    # （实测返回 HTTP 501）。当日分时聚合同样能给出完整盘中序列，且只打
    # 一个 minute/query 接口——优先走它，避开不必要的 fqkline 请求。
    if cat_name in _MINUTE_PERIODS:
        agg = _index_minute_bars(token, code, cat_name, start, count)
        if agg is not None and not agg.empty:
            return _with_source(MarketGateway._normalize_columns(agg, daily_plus=False), "qq")
    source = "qq"
    try:
        if cat_name in ("DAY", "WEEK", "MONTH") and ak_index.is_enabled():
            ak_full = ak_index.fetch_bars(token, code, cat_name, 0, 10000)
            source = "ak"
            try:
                from easy_tdx.sources.qq_index import fetch_bars as _qq_fetch_bars

                qq_recent = _qq_fetch_bars(token, code, cat_name, 0, 50)
                merged = _merge_index_bars(ak_full, qq_recent)
            except Exception as exc:  # noqa: BLE001 — 补齐失败就用纯 ak，不整体失败
                logger.warning("腾讯补齐指数K线尾部失败 %s:%s: %s", token, code, exc)
                merged = ak_full
            total = len(merged)
            lo = max(0, total - start - count)
            hi = max(0, total - start)
            df = merged.iloc[lo:hi].reset_index(drop=True)
        else:
            raise RuntimeError("akshare 不可用或非日线周期，走腾讯快照")
    except Exception as exc:  # noqa: BLE001 — ak 失败回落腾讯快照，不整体失败
        logger.warning("akshare 指数K线失败 %s:%s，回落腾讯: %s", token, code, exc)
        from easy_tdx.sources.qq_index import fetch_bars

        try:
            df = fetch_bars(token, code, cat_name, start, count)
        except Exception as exc:  # noqa: BLE001 — 免费源抖动不应炸整个 K 线接口
            logger.warning("腾讯指数K线不可用 %s:%s %s: %s", token, code, cat_name, exc)
            df = pd.DataFrame()
    if df is None or getattr(df, "empty", True):
        return pd.DataFrame()
    df = MarketGateway._normalize_columns(df, daily_plus=MarketGateway._is_daily_plus(category))
    return _with_source(df, source)


_MINUTE_PERIODS: Final[dict[str, int]] = {
    "MIN_5": 5,
    "MIN_15": 15,
    "MIN_30": 30,
    "MIN_60": 60,
    "MIN_120": 120,
    "MIN_240": 240,
}


def _index_minute_bars(
    token: str, code: str, category: str, start: int, count: int
) -> pd.DataFrame:
    """从当日分时聚合出目标分钟 K（腾讯指数无历史分钟 K，仅当日）。

    为什么需要它：腾讯对**指数**的分钟周期（m5/m15/m30/m60）fqkline **只回 1 根
    快照**（2026-10 实测，无论参数怎么传），没有任何历史分钟 K；新浪同样只有
    日线，东财被本机 IP 限频，Yahoo 403 封锁——**历史分钟 K 没有免费可用源**。
    但腾讯 ``minute/query`` 返回指数**当日完整分时**（约 332 个 1 分钟点）。

    这里把 1 分钟分时按目标分钟数聚合：15 分 K=每 15 个点合一根（open=first /
    high=max / low=min / close=last / vol=sum），得到**当日**的目标周期 K。
    120/240 分 K 当日数据不足以成图时返回空表（宁可空也不拿 1 根冒充）。

    Args:
        token/code: 指数代码（如 "HK"/"HSI"）。
        category: 周期名（"MIN_15" 等）。
        start/count: TDX 分页语义（start=0 从最新往回数）。
    """
    from easy_tdx.sources.qq_index import fetch_minute

    minutes = _MINUTE_PERIODS.get(category)
    if minutes is None:
        return pd.DataFrame()
    try:
        pts = fetch_minute(token, code)
    except Exception as exc:  # noqa: BLE001 — 分时不可用回落原路径
        logger.warning("指数分钟K聚合取分时失败 %s:%s: %s", token, code, exc)
        return pd.DataFrame()
    if pts is None or len(pts) < 2:
        return pd.DataFrame()
    df = pts.reset_index(drop=True)
    # 分时点结构 datetime/price/vol（1 分钟粒度、升序）→ 按 minutes 聚合 OHLCV
    rows: list[dict[str, Any]] = []
    for i in range(0, len(df), minutes):
        grp = df.iloc[i : i + minutes]
        rows.append(
            {
                "datetime": grp["datetime"].iloc[-1],
                "open": grp["price"].iloc[0],
                "high": grp["price"].max(),
                "low": grp["price"].min(),
                "close": grp["price"].iloc[-1],
                "vol": grp["vol"].sum(),
                "amount": 0.0,
            }
        )
    res = pd.DataFrame(rows)
    if res.empty:
        return res
    res = res.sort_values("datetime").reset_index(drop=True)
    total = len(res)
    lo = max(0, total - start - count)
    hi = max(0, total - start)
    return res.iloc[lo:hi].reset_index(drop=True)


def _merge_index_bars(ak_df: Any, qq_df: Any) -> Any:
    """合并 AkShare 全历史与腾讯尾部（补今日盘中 K）。

    - 空表直接返回另一边；
    - 按 ``date`` 去重，腾讯行优先（尾部新日期/今日半截 K 以腾讯为准）；
    - 按日期升序归还，列顺序与 ak 一致。
    """
    import pandas as pd

    if ak_df is None or len(ak_df) == 0:
        return qq_df
    if qq_df is None or len(qq_df) == 0:
        return ak_df
    if "date" not in ak_df.columns or "date" not in qq_df.columns:
        return ak_df
    try:
        ak_dates = set(ak_df["date"].astype(str))
        extra = qq_df[~qq_df["date"].astype(str).isin(ak_dates)]
        if extra.empty:
            return ak_df
        merged = pd.concat([ak_df, extra], ignore_index=True)
        merged["_d"] = pd.to_datetime(merged["date"], errors="coerce")
        merged = merged.sort_values("_d").drop(columns=["_d"]).reset_index(drop=True)
        logger.info("指数K线尾部补齐 %d 根（ak %d + qq %d）", len(extra), len(ak_df), len(qq_df))
        return merged
    except Exception:  # noqa: BLE001 — 合并失败返回 ak 全量
        return ak_df


def _all_prices_null(df: Any) -> bool:
    """报价帧是否全空价格（无价格列也算）。

    扩展栈在盘前/收盘后常返回仅 pre_close 的行；pandas 里 None 进 float
    列变 NaN，这里两种都判空。

    **价格列名两套**：A 股标准协议叫 ``price``，扩展市场栈叫 ``close``。
    旧实现只认 ``price``，于是扩展栈的每一帧都被判成「全空价格」，港美股
    报价因此**永远**回落免费快照源 —— 而快照源没有量档深度，五档盘口也就
    一直拿不到（前端只能降级成「实时快照」）。
    """
    try:
        import pandas as pd

        if not isinstance(df, pd.DataFrame):
            return True
        for col in ("price", "close"):
            if col in df.columns:
                return bool(df[col].isna().all())
        return True
    except Exception:  # noqa: BLE001 — 判空失败按"不可用"处理，走兜底
        return True


def _with_source(df: Any, source: str) -> Any:
    """给返回帧打数据源标记列（``source``：tdx / sina / qq / ak）。

    前端据此展示"实时/延时/快照"徽标；无数据（空表）直接返回。
    缺列的调用方（回测引擎取 close 列）不受影响——多一列无害。
    """
    if df is None:
        return df
    try:
        if len(df) == 0:
            return df
        out = df.copy()
        out["source"] = source
        return out
    except Exception:  # noqa: BLE001 — 标记失败不阻断数据本身
        return df


def _http_minute(token: str, code: str) -> pd.DataFrame:
    """真指数分时（腾讯 minute/query），展开为平表（同步，调用方丢线程池）。"""
    from easy_tdx.sources.qq_index import fetch_minute

    df = fetch_minute(token, code)
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df
    out = df.copy()
    out["market"] = token
    out["code"] = code.upper()
    out["source"] = "qq"
    return out


def _http_quotes(token: str, codes: list[str]) -> pd.DataFrame:
    """真指数批量报价（新浪主、腾讯备；同步，调用方丢线程池）。"""
    from easy_tdx.sources.qq_index import fetch_quotes

    return _with_source(fetch_quotes(token, codes), "sina")


#: 港美股板块代码正则（HK0285 / US0467）：板块指数挂在 market=70 分区，
#: 不在任何子市场里，符号索引查不到，必须短路直传 70。
_BOARD_CODE_RE: Any = None


def _board_code_re() -> Any:
    """延迟编译的板块代码正则（避免模块 import 时就拉 re 开销，可忽略）。"""
    import re

    global _BOARD_CODE_RE
    if _BOARD_CODE_RE is None:
        _BOARD_CODE_RE = re.compile(r"^(HK|US)\d{4}$")
    return _BOARD_CODE_RE


def _resolve_ex_or_board(token: str, code: str) -> int:
    """港美股取数用的市场 int：板块代码短路 70，其余查符号索引。"""
    if _board_code_re().match((code or "").strip().upper()):
        return 70
    return resolve_ex_market(token, code)


def validate_code(code: str, market: str | None = None) -> str:
    """校验证券代码（A 股 6 位 / 港股 5 位 / 美股字母 ticker）。

    Args:
        code: 原始代码字符串。
        market: 可选市场令牌。给了就按该市场的代码长度做更严的校验；
            不给则只做通用字符校验（字母/数字/点/连字符，≤12 字符）。

    Returns:
        大写、去空白的代码。

    Raises:
        ValueError: 代码为空、过长或含非法字符。
    """
    cleaned = (code or "").strip().upper()
    if not cleaned:
        raise ValueError("证券代码不能为空")
    if len(cleaned) > _MAX_CODE_LEN:
        raise ValueError(f"证券代码过长（最多 {_MAX_CODE_LEN} 字符）: {code}")
    if not cleaned.replace(".", "").replace("-", "").isalnum():
        raise ValueError(f"证券代码含非法字符: {code}")

    if market is not None:
        token = normalize_market(market)
        if token in ("SH", "SZ", "BJ") and not (
            # 普通个股/指数：6 位数字
            (cleaned.isdigit() and len(cleaned) == 6)
            # 通达信板块指数（880xxx/881xxx/885xxx 系列）是 7 位纯数字、以 88
            # 开头。板块弹窗的 /minute 与 /bars 都传这类代码，旧校验只放行
            # 6 位 → 整个图表区 400「A 股代码应为 6 位数字」。港美股板块已有
            # 特判放行，这里补齐 A 股一侧，口径保持一致。
            or (cleaned.isdigit() and len(cleaned) == 7 and cleaned.startswith("88"))
        ):
            raise ValueError(f"A 股代码应为 6 位数字（板块指数为 88 开头的 7 位），收到: {code}")
        if (
            token == "HK"
            and not (
                (cleaned.isdigit() and len(cleaned) in (4, 5))
                # 港股板块指数（如 HK0285）：2 字母前缀 + 4 位数字
                or (len(cleaned) == 6 and cleaned[:2] == "HK" and cleaned[2:].isdigit())
                # 港股指数（如 HSI/CES100/HZ5014）：字母开头
                or (
                    cleaned[0].isalpha()
                    and cleaned.replace(".", "").isalnum()
                    and len(cleaned) <= 8
                )
            )
        ):
            raise ValueError(f"港股代码应为 4-5 位数字（板块 HKxxxx / 指数如 HSI），收到: {code}")
        if (
            token == "US"
            and not (
                (cleaned[0].isalpha() and cleaned.replace(".", "").replace("-", "").isalnum())
                # 美股板块指数（如 US0467）
                or (len(cleaned) == 6 and cleaned[:2] == "US" and cleaned[2:].isdigit())
            )
        ):
            raise ValueError(f"美股代码应为字母（板块 USxxxx），收到: {code}")
    return cleaned


__all__ = [
    "MarketGateway",
    "validate_code",
    "is_us",
    "is_hk",
    "is_ex",
    "resolve_ex_market",
]
