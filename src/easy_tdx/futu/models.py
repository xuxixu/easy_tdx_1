"""富途桌面端行情数据 → 与通达信同构的 DataFrame 契约。

网关（easy_tdx.web.market_gateway）对外承诺的列契约：

* K 线：日线及以上时间列 date，分钟线 datetime；量价列
  open / close / high / low / vol / amount。
* 分时：datetime + 同一套量价列。
* 报价：price / pre_close / open / high / low / vol / amount（+ code/name）。
* 逐笔：time / price / vol / trade_count / bs_flag。

本模块只做"字段改名 + 单位对齐 + 时间列归一"，不做任何业务判断，
转换失败时返回空表而不是抛异常（由网关决定是否回退 TDX）。
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

__all__ = [
    "klines_to_frame",
    "minute_to_frame",
    "quotes_to_frame",
    "tickers_to_frame",
]

#: 各市场的交易所时区（仅在接口没给 time 字符串、只剩 timestamp 时兜底）。
_MARKET_TZ = {
    "HK": "Asia/Hong_Kong",
    "US": "America/New_York",
    "SH": "Asia/Shanghai",
    "SZ": "Asia/Shanghai",
    "BJ": "Asia/Shanghai",
}

#: 逐笔方向 → 通达信 bs_flag（0=买入 / 1=卖出 / 2=中性）。
_DIRECTION_FLAG = {1: 0, 2: 1}


def _tz_for(token: str) -> ZoneInfo:
    return ZoneInfo(_MARKET_TZ.get(token.upper(), "Asia/Shanghai"))


def _numbers(df: pd.DataFrame, name: str) -> pd.Series:
    """取一列并转数值；列不存在时整列 NaN，避免上游造 NaN 时炸掉。"""
    if name not in df.columns:
        return pd.Series([float("nan")] * len(df), index=df.index)
    return pd.to_numeric(df[name], errors="coerce")


def _times(df: pd.DataFrame, token: str) -> pd.Series:
    """优先用 ``time`` 字符串（已是交易所本地时间），否则用秒级 timestamp。"""
    if "time" in df.columns:
        times = pd.to_datetime(df["time"], errors="coerce")
        if times.notna().any():
            return times
    if "timestamp" in df.columns:
        stamps = pd.to_numeric(df["timestamp"], errors="coerce")
        times = pd.to_datetime(stamps, unit="s", utc=True)
        return times.dt.tz_convert(_tz_for(token)).dt.tz_localize(None)
    return pd.Series(pd.NaT, index=df.index)


def klines_to_frame(rows: list[dict[str, Any]], *, daily_plus: bool, token: str) -> pd.DataFrame:
    """桌面端 ``kl_list`` → 统一 K 线帧。

    Args:
        rows: history-kline 返回的 ``s2c.kl_list``。
        daily_plus: True=日线及以上（时间列归一为 date），False=分钟线。
        token: 市场令牌（HK / US），用于 timestamp 兜底时区。

    Returns:
        列顺序固定的 DataFrame；无数据时返回空表。
    """
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    times = _times(df, token)
    out = pd.DataFrame(
        {
            "date" if daily_plus else "datetime": times,
            "open": _numbers(df, "open_price"),
            "close": _numbers(df, "close_price"),
            "high": _numbers(df, "high_price"),
            "low": _numbers(df, "low_price"),
            "vol": _numbers(df, "volume"),
            "amount": _numbers(df, "turnover"),
        }
    )
    out = out.dropna(subset=[out.columns[0]])
    if daily_plus:
        out["date"] = out["date"].dt.normalize()
    return out.sort_values(out.columns[0], kind="stable").reset_index(drop=True)


def minute_to_frame(rows: list[dict[str, Any]], *, token: str) -> pd.DataFrame:
    """桌面端 ``rt_list`` → 统一分时帧（逐分钟一行）。

    ``volume`` / ``turnover`` 是当日累计值，这里差分还原成每分钟增量。

    Args:
        rows: get-rt 返回的 ``s2c.rt_list``。
        token: 市场令牌。

    Returns:
        含 datetime/open/close/high/low/vol/amount 的 DataFrame。
    """
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([row for row in rows if isinstance(row, dict)])
    if df.empty:
        return pd.DataFrame()
    times = _times(df, token)
    close = _numbers(df, "price")
    cum_vol = _numbers(df, "volume")
    cum_amount = _numbers(df, "turnover")
    vol = cum_vol.diff()
    amount = cum_amount.diff()
    # 累计值回落（跨交易日/接口重置）时按 0 处理；首行保留累计值。
    vol = vol.mask(vol < 0, 0).fillna(cum_vol)
    amount = amount.mask(amount < 0, 0).fillna(cum_amount)
    out = pd.DataFrame(
        {
            "datetime": times,
            "open": close,
            "close": close,
            "high": close,
            "low": close,
            "vol": vol,
            "amount": amount,
        }
    ).dropna(subset=["datetime"])
    return out.sort_values("datetime", kind="stable").reset_index(drop=True)


def quotes_to_frame(rows: list[dict[str, Any]], *, token: str) -> pd.DataFrame:
    """桌面端 ``snapshot_list`` → 统一报价帧（与 A 股 SecurityQuote 同构）。

    快照把行情放在嵌套的 ``basic`` 里，这里拍平；不含五档盘口，不伪造
    bid1/ask1，交给前端按"无深度"降级展示。

    Args:
        rows: security-snapshot 返回的 ``snapshot_list``。
        token: 市场令牌。

    Returns:
        报价 DataFrame；字段缺失时对应列为 NaN。
    """
    basics = [
        row.get("basic") if isinstance(row.get("basic"), dict) else row
        for row in rows
        if isinstance(row, dict)
    ]
    if not basics:
        return pd.DataFrame()
    df = pd.DataFrame(basics)
    security = df["security"] if "security" in df.columns else pd.Series([{}] * len(df))
    codes = security.map(lambda item: item.get("code", "") if isinstance(item, dict) else "")
    if "code" in df.columns:
        codes = codes.where(codes.astype(str).str.len() > 0, df["code"])
    out = pd.DataFrame(
        {
            "market": token.upper(),
            "code": codes.astype(str).str.split(".").str[-1],
            "name": df.get("name", pd.Series([""] * len(df))),
            "price": _numbers(df, "cur_price"),
            "pre_close": _numbers(df, "last_close_price"),
            "open": _numbers(df, "open_price"),
            "high": _numbers(df, "high_price"),
            "low": _numbers(df, "low_price"),
            "vol": _numbers(df, "volume"),
            "amount": _numbers(df, "turnover"),
        }
    )
    return out


def tickers_to_frame(data: dict[str, Any], *, token: str) -> pd.DataFrame:
    """桌面端 ``ticker_list`` → 逐笔帧。

    Args:
        data: get-ticker 返回的 ``s2c``。
        token: 市场令牌。

    Returns:
        time/price/vol/trade_count/bs_flag/amount 构成的 DataFrame。
    """
    rows = data.get("ticker_list")
    if not isinstance(rows, list) or not rows:
        return pd.DataFrame()
    df = pd.DataFrame([row for row in rows if isinstance(row, dict)])
    if df.empty:
        return pd.DataFrame()
    times = _times(df, token)
    direction = _numbers(df, "dir")
    out = pd.DataFrame(
        {
            "time": times.dt.time,
            "datetime": times,
            "price": _numbers(df, "price"),
            "vol": _numbers(df, "volume"),
            "trade_count": 1,
            "bs_flag": direction.map(_DIRECTION_FLAG).fillna(2).astype("int64"),
            "amount": _numbers(df, "turnover"),
        }
    ).dropna(subset=["datetime"])
    return out.sort_values("datetime", kind="stable").reset_index(drop=True)
