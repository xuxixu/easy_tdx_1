"""富途桌面端 HTTP WebAPI 的单元测试：请求封装、帧转换、配置与网关回落。

不触网：用假的 urlopen 校验请求头/body 与信封解析；帧转换喂桌面端
真实字段样例；网关分支用假客户端，验证"失败/空表必须回落到 TDX"。
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pandas as pd
import pytest

from easy_tdx.futu.client import FutuApiError, FutuClient, parse_symbol
from easy_tdx.futu.config import FutuConfig, from_env, from_mapping, merge
from easy_tdx.futu.models import (
    klines_to_frame,
    minute_to_frame,
    quotes_to_frame,
    tickers_to_frame,
)
from easy_tdx.models.enums import KlineCategory
from easy_tdx.web.market_gateway import MarketGateway

# ── 1. 请求封装 ──────────────────────────────────────────────────────────────


class _Resp:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._payload = json.dumps(payload).encode()
        self.status = status

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def test_client_posts_bearer_and_parses_s2c(monkeypatch):
    seen: list[urllib.request.Request] = []

    def fake_urlopen(req, timeout):  # noqa: ANN001
        seen.append(req)
        return _Resp({"ret_type": 0, "err_code": 0, "s2c": {"kl_list": [{"time": "x"}]}})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = FutuClient("key-1", base_url="http://127.0.0.1:22222/")
    data = client.history_kline(
        "HK.00700",
        ktype=2,
        begin="2026-11-01",
        end="2026-11-30",
        num=10,
        autype=1,
    )
    assert data == {"kl_list": [{"time": "x"}]}
    req = seen[0]
    assert req.full_url == "http://127.0.0.1:22222/api/history-kline"
    assert req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer key-1"
    body = json.loads(req.data or b"{}")
    assert body["symbol"] == "HK.00700"
    assert body["kl_type"] == 2
    assert body["max_ack_kl_num"] == 10


def test_client_omits_authorization_without_app_key(monkeypatch):
    seen: list[urllib.request.Request] = []

    def fake_urlopen(req, timeout):  # noqa: ANN001
        seen.append(req)
        return _Resp({"ret_type": 0, "err_code": 0, "s2c": {}})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    FutuClient().health_check()
    assert seen[0].get_header("Authorization") is None


def test_client_error_envelope_raises(monkeypatch):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *a, **k: _Resp(
            {"ret_type": -1, "err_code": -1002, "ret_msg": "请先订阅Basic数据", "s2c": None}
        ),
    )
    with pytest.raises(FutuApiError) as info:
        FutuClient().rt_data("HK.00700")
    assert info.value.code == -1002
    assert "订阅" in str(info.value)


def test_client_reads_camel_case_http_error(monkeypatch):
    body = io.BytesIO('{"errCode":1001,"retMsg":"未授权","retType":-1,"s2c":{}}'.encode())

    def fake_urlopen(req, timeout):  # noqa: ANN001
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, body)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(FutuApiError) as info:
        FutuClient().health_check()
    assert info.value.status == 401
    assert info.value.code == 1001
    assert "未授权" in str(info.value)


def test_client_resubscribes_when_desktop_lost_subscription(monkeypatch):
    calls: list[str] = []

    def fake_urlopen(req, timeout):  # noqa: ANN001
        path = req.full_url.rsplit("/", 1)[-1]
        calls.append(path)
        if path == "get-rt":
            if calls.count("get-rt") == 1:
                return _Resp({"ret_type": -1, "err_code": -1002, "ret_msg": "请先订阅"})
            return _Resp({"ret_type": 0, "err_code": 0, "s2c": {"rt_list": [{"time": "x"}]}})
        return _Resp({"ret_type": 0, "err_code": 0, "s2c": {}})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = FutuClient()
    assert client.rt_data("HK.00700") == [{"time": "x"}]
    assert calls == ["subscribe", "get-rt", "subscribe", "get-rt"]


def test_client_rejects_non_loopback_base_url():
    with pytest.raises(FutuApiError, match="本机"):
        FutuClient("key", base_url="http://example.com:22222")
    with pytest.raises(FutuApiError, match="本机"):
        FutuClient("key", base_url="https://127.0.0.1:22222")
    assert (
        FutuClient("key", base_url="http://localhost:22222/").base_url == "http://localhost:22222"
    )


def test_parse_symbol_maps_markets():
    assert parse_symbol("HK.00700") == {"market": 1, "code": "00700"}
    assert parse_symbol("US.AAPL") == {"market": 11, "code": "AAPL"}
    assert parse_symbol("SH.600519") == {"market": 21, "code": "600519"}
    assert parse_symbol("BJ.430047") == {"market": 23, "code": "430047"}
    with pytest.raises(FutuApiError):
        parse_symbol("XX.123")


# ── 2. 数据帧转换 ────────────────────────────────────────────────────────────


def test_klines_daily_maps_desktop_fields():
    rows = [
        {
            "time": "2026-11-03 00:00:00",
            "timestamp": 1793625600.0,
            "open_price": 1.0,
            "close_price": 2.0,
            "high_price": 3.0,
            "low_price": 0.5,
            "volume": 100,
            "turnover": 150.0,
        },
        {
            "time": "2026-11-02 00:00:00",
            "timestamp": 1793539200.0,
            "open_price": 1.0,
            "close_price": 1.5,
            "high_price": 2.0,
            "low_price": 0.9,
            "volume": 80,
            "turnover": 120.0,
        },
    ]
    df = klines_to_frame(rows, daily_plus=True, token="HK")
    assert list(df.columns) == ["date", "open", "close", "high", "low", "vol", "amount"]
    assert df["date"].is_monotonic_increasing
    assert df["vol"].tolist() == [80, 100]
    assert df["amount"].tolist() == [120.0, 150.0]


def test_klines_minute_uses_time_string():
    rows = [
        {
            "time": "2026-06-01 09:30:00",
            "timestamp": 1780450200.0,
            "open_price": 1.0,
            "close_price": 2.0,
            "high_price": 2.0,
            "low_price": 1.0,
            "volume": 5,
            "turnover": 7.5,
        }
    ]
    df = klines_to_frame(rows, daily_plus=False, token="HK")
    assert df.iloc[0]["datetime"] == pd.Timestamp("2026-06-01 09:30:00")


def test_minute_frame_differences_cumulative_volume():
    rows = [
        {
            "time": "2026-06-01 09:30:00",
            "price": 484,
            "volume": 1_000,
            "turnover": 484_000,
        },
        {
            "time": "2026-06-01 09:31:00",
            "price": 485,
            "volume": 1_500,
            "turnover": 726_000,
        },
        {
            "time": "2026-06-01 09:32:00",
            "price": 483,
            "volume": 1_800,
            "turnover": 871_500,
        },
    ]
    df = minute_to_frame(rows, token="HK")
    assert df["close"].tolist() == [484.0, 485.0, 483.0]
    assert df["vol"].tolist() == [1000.0, 500.0, 300.0]
    assert df["amount"].tolist() == [484000.0, 242000.0, 145500.0]
    assert df["datetime"].is_monotonic_increasing


def test_quotes_flatten_nested_basic():
    rows = [
        {
            "basic": {
                "security": {"market": 11, "code": "AAPL"},
                "name": "Apple",
                "cur_price": 200.0,
                "last_close_price": 198.0,
                "open_price": 199.0,
                "high_price": 201.0,
                "low_price": 197.0,
                "volume": 1000,
                "turnover": 200000.0,
            }
        }
    ]
    df = quotes_to_frame(rows, token="US")
    assert df.iloc[0]["code"] == "AAPL"
    assert df.iloc[0]["price"] == 200.0
    assert df.iloc[0]["pre_close"] == 198.0
    assert df.iloc[0]["market"] == "US"


def test_tickers_map_dir_to_bs_flag():
    data = {
        "ticker_list": [
            {
                "time": "2026-06-01 09:30:00",
                "price": 484.0,
                "volume": 100,
                "turnover": 48400.0,
                "dir": 1,
            },
            {
                "time": "2026-06-01 09:30:01",
                "price": 483.5,
                "volume": 200,
                "turnover": 96700.0,
                "dir": 2,
            },
            {
                "time": "2026-06-01 09:30:02",
                "price": 483.0,
                "volume": 50,
                "turnover": 24150.0,
                "dir": 0,
            },
        ]
    }
    df = tickers_to_frame(data, token="HK")
    assert df["bs_flag"].tolist() == [0, 1, 2]
    assert df["trade_count"].tolist() == [1, 1, 1]
    assert df["vol"].tolist() == [100, 200, 50]


def test_empty_inputs_return_empty_frames():
    assert klines_to_frame([], daily_plus=True, token="US").empty
    assert minute_to_frame([], token="US").empty
    assert quotes_to_frame([], token="US").empty
    assert tickers_to_frame({}, token="US").empty


# ── 3. 配置合并 ──────────────────────────────────────────────────────────────


def test_from_mapping_returns_none_when_unconfigured():
    assert from_mapping({}) is None


def test_from_mapping_reads_keys():
    cfg = from_mapping(
        {
            "futu.enabled": "0",
            "futu.app_key": "abc",
            "futu.base_url": "http://127.0.0.1:22223",
        }
    )
    assert cfg is not None
    assert cfg.enabled is False
    assert cfg.base_url == "http://127.0.0.1:22223"
    assert cfg.is_usable() is False


def test_is_usable_requires_base_url():
    assert FutuConfig(True, "abc", "").is_usable() is False
    assert FutuConfig(True, "abc", "http://127.0.0.1:22222").is_usable() is True


def test_merge_env_overrides_fields():
    stored = FutuConfig(True, "old", "http://127.0.0.1:22222")
    override = FutuConfig(True, "new", "http://127.0.0.1:22223")
    merged = merge(stored, override)
    assert merged == FutuConfig(True, "new", "http://127.0.0.1:22223")


def test_from_env_reads_vars(monkeypatch):
    monkeypatch.setenv("EASY_TDX_FUTU_APP_KEY", "key1")
    monkeypatch.setenv("EASY_TDX_FUTU_BASE_URL", "http://127.0.0.1:22223")
    cfg = from_env()
    assert cfg is not None and cfg.app_key == "key1"
    assert cfg.base_url == "http://127.0.0.1:22223"


class _MemStore:
    """settings.db 的最小替身。"""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def set(self, key: str, value: str) -> None:
        self.data[key] = value


def test_save_futu_config_keeps_omitted_fields(monkeypatch):
    """只改开关时省略 AppKey/地址，不应清空已保存的值。"""
    from easy_tdx.web.futu_runtime import load_futu_config, save_futu_config

    for name in (
        "EASY_TDX_FUTU_APP_KEY",
        "EASY_TDX_FUTU_BASE_URL",
        "EASY_TDX_FUTU_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)

    store = _MemStore()
    save_futu_config(app_key="key1", base_url="http://127.0.0.1:22223", store=store)
    cfg = save_futu_config(enabled=False, store=store)
    assert cfg.app_key == "key1"
    assert cfg.base_url == "http://127.0.0.1:22223"
    loaded = load_futu_config(store=store)
    assert loaded is not None
    assert loaded.enabled is False


def test_futu_config_round_trips_through_sqlite(tmp_path, monkeypatch):
    """真实 settings.db 路径也要能存取（不只内存替身）。"""
    from easy_tdx.web.app_settings_store import AppSettingsStore
    from easy_tdx.web.futu_runtime import load_futu_config, save_futu_config

    for name in (
        "EASY_TDX_FUTU_APP_KEY",
        "EASY_TDX_FUTU_BASE_URL",
        "EASY_TDX_FUTU_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)

    store = AppSettingsStore(tmp_path / "settings.db")
    save_futu_config(app_key="key-sqlite", base_url="http://127.0.0.1:22224", store=store)
    loaded = load_futu_config(store=store)
    assert loaded is not None
    assert loaded.app_key == "key-sqlite"
    assert loaded.base_url == "http://127.0.0.1:22224"


def test_futu_test_explains_bad_app_key():
    """401 自检结果要提示核对桌面端 AppKey。"""
    import asyncio
    from types import SimpleNamespace

    from easy_tdx.web.routers.futu import futu_test

    class _FakeClient:
        def health_check(self) -> dict[str, object]:
            raise FutuApiError("unauthorized", status=401)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(futu_client=_FakeClient())))
    result = asyncio.run(futu_test(request))  # type: ignore[arg-type]
    assert result.ok is False
    assert "AppKey" in result.message


# ── 4. 网关：富途优先、失败回落 ─────────────────────────────────────────────


class _FakeFutu:
    """只实现网关用到的四个同步方法。"""

    def __init__(self, rows=None, pages=None, error=None) -> None:
        self.rows = rows or []
        self.pages = list(pages or [])
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def history_kline(self, symbol, **kwargs):  # noqa: ANN001
        self.calls.append((symbol, kwargs))
        if self.error:
            raise self.error
        if self.pages:
            rows, next_key = self.pages.pop(0)
            return {"kl_list": rows, "next_req_key": next_key}
        return {"kl_list": list(self.rows), "next_req_key": ""}

    def rt_data(self, symbol):  # noqa: ANN001
        if self.error:
            raise self.error
        return []

    def stock_quote(self, codes):  # noqa: ANN001
        if self.error:
            raise self.error
        return []

    def rt_ticker(self, symbol, num=500):  # noqa: ANN001
        if self.error:
            raise self.error
        return {}


def _row(day: int, close: float) -> dict:
    return {
        "time": f"2026-05-{day:02d} 00:00:00",
        "timestamp": 1779000000.0 + day * 86400,
        "open_price": close,
        "close_price": close,
        "high_price": close,
        "low_price": close,
        "volume": 10,
        "turnover": close * 10,
    }


async def test_futu_bars_used_when_available():
    fake = _FakeFutu(rows=[_row(1, 10.0), _row(2, 11.0), _row(3, 12.0)])
    gw = MarketGateway(futu_client=fake)
    df = await gw.bars("US", "AAPL", KlineCategory.DAY, 0, 2, None)
    assert df["source"].tolist() == ["futu", "futu"]
    assert df["close"].tolist() == [11.0, 12.0]  # 取最新 2 根，时间升序
    assert fake.calls[0][0] == "US.AAPL"
    assert fake.calls[0][1]["ktype"] == 2  # DAY → 富途 2
    assert fake.calls[0][1]["begin"] < fake.calls[0][1]["end"]


async def test_futu_bars_start_offset_skips_newest():
    fake = _FakeFutu(rows=[_row(1, 10.0), _row(2, 11.0), _row(3, 12.0)])
    gw = MarketGateway(futu_client=fake)
    df = await gw.bars("US", "AAPL", KlineCategory.DAY, 1, 2, None)
    assert df["close"].tolist() == [10.0, 11.0]  # 跳过最新 1 根后取 2 根


async def test_futu_bars_paginates_before_trimming_latest():
    """桌面端从旧到新翻页；必须翻完窗口再取最新，不能拿到最早一页。"""
    fake = _FakeFutu(
        pages=[
            ([_row(1, 10.0), _row(2, 11.0)], "page-2"),
            ([_row(3, 12.0), _row(4, 13.0)], ""),
        ]
    )
    gw = MarketGateway(futu_client=fake)
    df = await gw.bars("US", "AAPL", KlineCategory.DAY, 0, 2, None)
    assert df["close"].tolist() == [12.0, 13.0]
    assert len(fake.calls) == 2
    assert fake.calls[1][1]["next_req_key"] == "page-2"


async def test_futu_bars_error_falls_back_to_none():
    fake = _FakeFutu(error=RuntimeError("boom"))
    gw = MarketGateway(futu_client=fake)
    assert await gw._try_futu_bars("US", "AAPL", KlineCategory.DAY, 0, 5, None) is None


async def test_futu_empty_result_falls_back():
    gw = MarketGateway(futu_client=_FakeFutu(rows=[]))
    assert await gw._try_futu_bars("US", "AAPL", KlineCategory.DAY, 0, 5, None) is None


async def test_futu_quotes_skips_board_codes():
    gw = MarketGateway(futu_client=_FakeFutu())
    assert await gw._try_futu_quotes("HK", ["HK0285"]) is None


async def test_futu_transactions_with_offset_falls_back_without_call():
    fake = _FakeFutu()
    gw = MarketGateway(futu_client=fake)
    assert await gw._try_futu_transactions("US", "AAPL", 100, 10) is None
    assert fake.calls == []


def test_futu_span_scales_with_bar_period():
    assert MarketGateway._futu_span_days(KlineCategory.MIN_1, 800) < 30
    assert MarketGateway._futu_span_days(KlineCategory.MIN_60, 800) > 300


def test_no_futu_client_keeps_gateway_available_flags():
    gw = MarketGateway()
    assert gw.futu_client is None
    assert gw.us_available is False
    assert MarketGateway(futu_client=_FakeFutu()).us_available is True
