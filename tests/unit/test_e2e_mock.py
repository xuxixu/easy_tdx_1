"""E2E 合成数据源（web/e2e_mock.py）单元测试。

守护两件事：
1. mock 客户端与真实客户端的**契约**（方法签名可用、返回列覆盖前端字段）；
2. 数据的**确定性与分页语义**（E2E 断言可复现的前提）。

另有一个 TestClient 端到端用例：EASY_TDX_E2E_MOCK=1 下 /bars、/market/stat、
/mac/quote-list 返回合成数据（不连真实服务器）。
"""

from __future__ import annotations

import pandas as pd
import pytest

from easy_tdx.models.enums import Market
from easy_tdx.web.e2e_mock import (
    E2E_MOCK_ENV,
    MockMacClient,
    MockTdxClient,
    _page_bars,
    _synth_closes,
    _synth_ohlcv,
    mock_ex_bars,
)

pytest.importorskip("fastapi")


# ── 数据生成内核 ─────────────────────────────────────────────────────────────


def test_synth_ohlcv_deterministic() -> None:
    """同一 (market, code) 两次生成结果逐位一致（E2E 断言可复现的前提）。"""
    a = _synth_ohlcv("SH", "600519", 300)
    b = _synth_ohlcv("SH", "600519", 300)
    pd.testing.assert_frame_equal(a, b)
    assert list(a.columns) == ["datetime", "open", "high", "low", "close", "vol", "amount"]


def test_synth_ohlcv_differs_across_symbols() -> None:
    """不同标的应有不同行情（避免看板五指数全长得一样）。"""
    a = _synth_ohlcv("SH", "000001", 100)["close"].iloc[-1]
    b = _synth_ohlcv("SZ", "000001", 100)["close"].iloc[-1]
    assert a != b


def test_major_index_prices_use_realistic_anchors() -> None:
    """看板指数必须是真实量级，不能把上证指数生成成 19 点。"""
    assert 3000 < _synth_closes("SH", "000001", 30)[-1] < 4000
    assert 9000 < _synth_closes("SZ", "399001", 30)[-1] < 13000
    assert 1500 < _synth_closes("SZ", "399006", 30)[-1] < 3000
    assert 15000 < _synth_closes("EX-US", "IXIC", 30)[-1] < 25000
    assert 18000 < _synth_closes("EX-HK", "HSI", 30)[-1] < 28000


def test_page_bars_newest_first_page() -> None:
    """分页语义与真实 /bars 一致：start=0 取最新 count 根，页内升序。"""
    df = _synth_ohlcv("SH", "600519", 1000)
    page0 = _page_bars(df, 0, 800)
    assert len(page0) == 800
    assert page0["datetime"].iloc[-1] == df["datetime"].iloc[-1]  # 最新一根在页尾
    assert page0["datetime"].is_monotonic_increasing

    page1 = _page_bars(df, 800, 800)
    assert len(page1) == 200
    assert page1["datetime"].iloc[-1] < page0["datetime"].iloc[0]  # 更早一段

    assert len(_page_bars(df, 5000, 800)) == 0  # 越界翻页返回空


def test_mock_ex_bars_are_valid_for_all_categories() -> None:
    """港美股 mock 日线/分钟线都必须是正价格，不能把零价送进 K 线 option。"""
    for category in (0, 1, 2, 3, 4, 5, 6, 7, 9, 10):
        df = mock_ex_bars("US", "IXIC", category, 0, 30)
        assert len(df) == 30
        assert (df[["open", "high", "low", "close"]] > 0).all().all()
        assert df["datetime"].is_monotonic_increasing


async def test_market_gateway_mock_ex_bypasses_http() -> None:
    """mock 网关的港美股路径不依赖扩展栈/腾讯 HTTP，且报价与分时可用。"""
    from easy_tdx.web.convert import category_from_str
    from easy_tdx.web.market_gateway import MarketGateway

    gateway = MarketGateway(mock_mode=True)
    assert gateway.ex_available

    bars = await gateway.bars("US", "IXIC", category_from_str("MIN_15"), 0, 80)
    assert len(bars) == 80
    assert (bars["close"] > 0).all()
    assert bars["datetime"].is_monotonic_increasing

    minute = await gateway.minute("HK", "HSI")
    assert not minute.empty
    assert {"datetime", "price", "vol"} <= set(minute.columns)

    quotes = await gateway.quotes("US", ["AAPL", "MSFT"])
    assert len(quotes) == 2
    assert (quotes["price"] > 0).all()


# ── Mock 客户端契约 ──────────────────────────────────────────────────────────


async def test_mock_tdx_quotes_contract() -> None:
    """quotes df：market 列是 Market 枚举（QuoteStreamer._df_to_dicts 依赖）、
    字段覆盖 SSE 白名单（前端行情表 + 看板指数卡）。"""
    client = MockTdxClient()
    df = await client.get_security_quotes([(Market.SH, "000001"), (Market.SZ, "000001")])
    assert len(df) == 2
    # pandas 会把 IntEnum 列统一为 int64（真实客户端同样如此）；
    # QuoteStreamer._df_to_dicts 依赖 IntEnum 哈希相等完成 int → "SH" 映射
    assert df["market"].iloc[0] == Market.SH
    from easy_tdx.web.quote_streamer import _MARKET_NAMES

    assert _MARKET_NAMES.get(df["market"].iloc[0]) == "SH"
    for col in ("price", "pre_close", "open", "high", "low", "vol", "amount", "bid1", "ask_vol5"):
        assert col in df.columns
    # 指数与个股同名代码（SH000001 上证指数 / SZ000001 平安银行）行情不同
    assert df["price"].iloc[0] != df["price"].iloc[1]


async def test_mock_tdx_bars_daily_date_column() -> None:
    """日线返回 date 列（旧 /bars 契约），分页 start/count 生效。"""
    client = MockTdxClient()
    df = await client.get_security_bars(Market.SH, "600519", 4, 0, 50)  # 4 = DAY
    assert "date" in df.columns and "datetime" not in df.columns
    assert len(df) == 50
    assert df["date"].is_monotonic_increasing


async def test_mock_tdx_minute_and_stat() -> None:
    """分时 240 点 + 市场统计单行（看板两块数据源）。"""
    client = MockTdxClient()
    minute = await client.get_minute_time_data(Market.SH, "000001")
    assert len(minute) == 240
    assert {"datetime", "price", "vol"} <= set(minute.columns)

    stat = await client.get_market_stat()
    assert len(stat) == 1
    for col in ("up_count", "down_count", "total_count", "total_amount"):
        assert col in stat.columns


async def test_mock_tdx_security_count_by_market() -> None:
    """get_security_count 返回 int（GET /security/count；此前 mock 缺此方法 → 500）。"""
    client = MockTdxClient()
    sh = await client.get_security_count(Market.SH)
    sz = await client.get_security_count(Market.SZ)
    assert isinstance(sh, int) and isinstance(sz, int)
    assert sh > 0 and sz > 0
    # 各市场数量不同（避免所有市场返回同一个数）
    assert sh != sz


async def test_mock_minute_skips_lunch_break() -> None:
    """分时时间戳必须跳过午休（09:30~11:29 + 13:00~14:59）。

    与真实客户端 ``_add_minute_datetime`` 同口径：若连续累加，11:30~13:00
    这段非交易时间会被画进图里，分时图横轴就是错的。
    """
    client = MockTdxClient()
    minute = await client.get_minute_time_data(Market.SH, "000001")
    hhmm = minute["datetime"].dt.strftime("%H:%M").tolist()
    assert hhmm[0] == "09:30"
    assert hhmm[119] == "11:29"
    assert hhmm[120] == "13:00"
    assert hhmm[239] == "14:59"
    # 午休段不得出现：11:30 ~ 12:59 一根都没有
    assert not any("11:30" <= t <= "12:59" for t in hhmm)


async def test_mock_minute_datetime_serializes_like_production() -> None:
    """datetime 必须是 pd.Timestamp，序列化成前端期望的 "YYYY-MM-DDTHH:MM:SS"。

    DataFrameResponse 走 ``value.isoformat()``；前端 IntradayChart 用
    ``slice(11, 16)`` 取时分，格式不符则横轴/时段过滤全部失效。
    """
    client = MockTdxClient()
    minute = await client.get_minute_time_data(Market.SH, "000001")
    first = minute["datetime"].iloc[0]
    assert isinstance(first, pd.Timestamp)
    iso = first.isoformat()
    assert len(iso) >= 19 and iso[10] == "T"
    assert iso[11:16] == "09:30"


async def test_mock_history_minute_available_and_date_scoped() -> None:
    """/minute/history 链路可用（此前 mock 缺该方法，E2E 直接抛 AttributeError）。

    多日分时靠逐日拉取再拼接，每天必须落在各自日期上且互不相同。
    """
    client = MockTdxClient()
    d1 = await client.get_history_minute_time_data(Market.SH, "000001", 20260909)
    d2 = await client.get_history_minute_time_data(Market.SH, "000001", 20260910)

    assert len(d1) == 240 and len(d2) == 240
    assert d1["datetime"].iloc[0].strftime("%Y-%m-%d") == "2026-09-09"
    assert d2["datetime"].iloc[0].strftime("%Y-%m-%d") == "2026-09-10"
    # 同标的两天曲线必须不同，否则多日拼接后每天形状完全重合
    assert d1["price"].tolist() != d2["price"].tolist()

    # 确定性：同参数重复调用结果一致
    again = await client.get_history_minute_time_data(Market.SH, "000001", 20260909)
    assert again["price"].tolist() == d1["price"].tolist()


async def test_mock_mac_kline_contract() -> None:
    """MAC get_stock_kline：datetime 列 + float_shares（bars 路由规整依赖）。"""
    client = MockMacClient()
    df = await client.get_stock_kline(1, "600519", 4, 0, 30, 1, adjust=None)
    assert "datetime" in df.columns
    assert "float_shares" in df.columns
    assert len(df) == 30


async def test_mock_mac_quote_list_sort_and_columns() -> None:
    """排行行情：涨跌幅排序生效、列覆盖前端 RankRow 渲染需求。"""
    client = MockMacClient()
    desc = await client.get_stock_quotes_list(count=20, sort_order="DESC")
    asc = await client.get_stock_quotes_list(count=20, sort_order="ASC")
    assert len(desc) == 20
    for col in ("market", "code", "name", "close", "pre_close", "amount"):
        assert col in desc.columns
    d_pct = desc["close"] / desc["pre_close"]
    a_pct = asc["close"] / asc["pre_close"]
    assert d_pct.iloc[0] >= d_pct.iloc[-1]
    assert a_pct.iloc[0] <= a_pct.iloc[-1]


async def test_mock_mac_board_and_unusual() -> None:
    """板块列表/异动流：非空、字段齐（看板热度榜与异动雷达）。

    market 列是硬契约：board-mac/overview 对每行做 int(record["market"])，
    缺列会让行业/概念总览页整块 500（前端显示「加载失败: 'market'」）。
    """
    client = MockMacClient()
    boards = await client.get_board_list(count=500)
    assert len(boards) > 0
    assert {"market", "code", "name", "price", "pre_close"} <= set(boards.columns)
    assert all(int(v) >= 0 for v in boards["market"])

    unusual = await client.get_unusual(market=1, count=60)
    assert 0 < len(unusual) <= 12
    assert {"time", "code", "name", "desc", "value"} <= set(unusual.columns)


async def test_mock_close_is_noop() -> None:
    """lifespan 关闭路径调用 close() 不抛异常。"""
    await MockTdxClient().close()
    await MockMacClient().close()


# ── TestClient 端到端（mock 模式 lifespan）───────────────────────────────────


def test_app_serves_synthetic_data_in_mock_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """EASY_TDX_E2E_MOCK=1 时全应用 lifespan 用合成客户端，行情端点 200。"""
    from fastapi.testclient import TestClient

    from easy_tdx.web import create_app

    monkeypatch.setenv(E2E_MOCK_ENV, "1")
    app = create_app()
    with TestClient(app) as client:
        bars = client.get(
            "/api/v1/bars",
            params={"market": "SH", "code": "600519", "category": "DAY", "count": 30},
        )
        assert bars.status_code == 200
        assert len(bars.json()["data"]) == 30

        stat = client.get("/api/v1/market/stat")
        assert stat.status_code == 200
        assert stat.json()["data"][0]["up_count"] > 0

        count = client.get("/api/v1/security/count", params={"market": "SH"})
        assert count.status_code == 200
        assert count.json()["count"] > 0

        rank = client.get("/api/v1/mac/quote-list", params={"count": 10})
        assert rank.status_code == 200
        assert len(rank.json()["data"]) == 10

        # 行业/概念总览页的数据源：整页曾因 mock 板块缺 market 列而 500，
        # 这里守住「路由能出 rows」这条端到端契约（不只是列存在）。
        overview = client.get("/api/v1/board-mac/overview", params={"board_type": "HY"})
        assert overview.status_code == 200
        assert len(overview.json()["data"]["rows"]) > 0
