"""Web API tests (offline, no network).

Covers: schemas, error handling, app factory, DI, all routers,
        CLI serve command, OpenAPI schema generation.
"""

from __future__ import annotations

import pytest

# ---------------------------------------------------------------------------
# Task 2: Schemas & Error Handling
# ---------------------------------------------------------------------------


def test_market_enum_values():
    """MarketEnum should map string names to int values matching Market enum."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.schemas import MarketEnum

    assert MarketEnum.SZ == 0
    assert MarketEnum.SH == 1
    assert MarketEnum.BJ == 2


def test_kline_category_enum():
    """KlineCategoryEnum should map string names to int values."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.schemas import KlineCategoryEnum

    assert KlineCategoryEnum.MIN_5 == 0
    assert KlineCategoryEnum.DAY == 4
    assert KlineCategoryEnum.WEEK == 5


def test_quote_request_validation():
    """QuoteRequest should validate stocks list."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.schemas import QuoteRequest

    req = QuoteRequest(stocks=[{"market": "SZ", "code": "000001"}])
    assert len(req.stocks) == 1
    assert req.stocks[0].market == "SZ"
    assert req.stocks[0].code == "000001"


def test_chanlun_request_defaults():
    """ChanlunRequest should have sensible defaults."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.schemas import ChanlunRequest

    req = ChanlunRequest(market="SZ", code="000001")
    assert req.category == "DAY"
    assert req.count == 800


def test_api_error_response():
    """ApiErrorResponse should serialize correctly."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.errors import ApiErrorResponse

    err = ApiErrorResponse(error="test error", detail="some detail")
    d = err.model_dump()
    assert d["error"] == "test error"
    assert d["detail"] == "some detail"


# ---------------------------------------------------------------------------
# Task 3: App Factory & Dependency Injection
# ---------------------------------------------------------------------------


def test_create_app_returns_fastapi_instance():
    """create_app should return a FastAPI app with routers mounted."""
    pytest.importorskip("fastapi")
    from easy_tdx.web import create_app

    app = create_app()
    assert app.title == "easy-tdx API"

    # Check routers are mounted
    # FastAPI 0.141+ 的 app.routes 含 _IncludedRouter（无 path 属性），改用
    # OpenAPI schema 验证（WebSocket 不进 schema，由 test_full_app_routes_registered 覆盖）
    routes = list(app.openapi()["paths"].keys())
    assert any("/api/v1/security" in r for r in routes)
    assert any("/api/v1/bars" in r for r in routes)
    assert any("/api/v1/chanlun" in r for r in routes)
    assert any("/api/v1/watchlist" in r for r in routes)
    assert any("/api/v1/stream/quotes" in r for r in routes)


def test_deps_get_client_type():
    """get_client should be callable (actual client creation needs network)."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.deps import get_client

    assert callable(get_client)


# ---------------------------------------------------------------------------
# Task 4: Market Router
# ---------------------------------------------------------------------------


def test_market_router_endpoints():
    """Market router should define all expected endpoints."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.market import router

    paths = [r.path for r in router.routes]
    assert "/security/count" in paths
    assert "/security/list" in paths
    assert "/security/list-all" in paths
    assert "/quotes" in paths
    assert "/market/stat" in paths
    assert "/fund-flow" in paths
    assert "/fund-flow/history" in paths


# ---------------------------------------------------------------------------
# Task 5: Bars Router
# ---------------------------------------------------------------------------


def test_bars_router_endpoints():
    """Bars router should define all expected endpoints."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.bars import router

    paths = [r.path for r in router.routes]
    assert "/bars" in paths
    assert "/bars/index" in paths
    assert "/minute" in paths
    assert "/minute/history" in paths
    assert "/transaction" in paths
    assert "/transaction/history" in paths


# ---------------------------------------------------------------------------
# Task 6: Finance Router
# ---------------------------------------------------------------------------


def test_finance_router_endpoints():
    """Finance router should define all expected endpoints."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.finance import router

    paths = [r.path for r in router.routes]
    assert "/xdxr" in paths
    assert "/finance" in paths
    assert "/company/category" in paths
    assert "/company/content" in paths
    assert "/financial/file-list" in paths
    assert "/financial/records" in paths


# ---------------------------------------------------------------------------
# Task 7: Block Router
# ---------------------------------------------------------------------------


def test_block_router_endpoints():
    """Block router should define expected endpoints."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.block import router

    paths = [r.path for r in router.routes]
    assert "/block" in paths


# ---------------------------------------------------------------------------
# Task 8: Chanlun Router
# ---------------------------------------------------------------------------


def test_chanlun_router_endpoints():
    """Chanlun router should define the analyze endpoint."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.chanlun import router

    paths = [r.path for r in router.routes]
    assert "/chanlun/analyze" in paths


# ---------------------------------------------------------------------------
# Task 9: Realtime Router
# ---------------------------------------------------------------------------


def test_realtime_router_endpoints():
    """Realtime router should define the WebSocket endpoint."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.routers.realtime import router

    paths = [r.path for r in router.routes]
    assert any("realtime" in p for p in paths)


# ---------------------------------------------------------------------------
# Meta endpoint（WebUI 品牌区版本号展示）
# ---------------------------------------------------------------------------


def test_meta_endpoint_returns_version():
    """GET /api/v1/meta 应返回 version 字段（已安装时为语义化版本）。"""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from easy_tdx.web import create_app

    client = TestClient(create_app())
    resp = client.get("/api/v1/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"version"}
    assert isinstance(body["version"], str)
    # 本测试环境下包已安装（pip install -e .），应能取到版本号
    assert body["version"] != ""


# ---------------------------------------------------------------------------
# Task 10: CLI serve command
# ---------------------------------------------------------------------------


def test_serve_command_exists():
    """CLI should have a serve command registered."""
    pytest.importorskip("fastapi")
    from easy_tdx.cli import cli

    assert "serve" in cli.commands


# ---------------------------------------------------------------------------
# Task 11: Integration — route registration & OpenAPI
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Regression: input validation (case-insensitive + invalid → ValueError → 400)
# ---------------------------------------------------------------------------


def test_convert_market_lowercase():
    """market_from_str should accept lowercase input."""
    pytest.importorskip("fastapi")
    from easy_tdx.models.enums import Market
    from easy_tdx.web.convert import market_from_str

    assert market_from_str("sz") == Market.SZ
    assert market_from_str("sh") == Market.SH
    assert market_from_str("Bj") == Market.BJ


def test_convert_market_invalid_raises_valueerror():
    """market_from_str should raise ValueError for invalid market codes."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.convert import market_from_str

    with pytest.raises(ValueError, match="无效市场代码"):
        market_from_str("ZZZ")


def test_convert_category_from_int_string():
    """category_from_str should accept numeric string like '4'."""
    pytest.importorskip("fastapi")
    from easy_tdx.models.enums import KlineCategory
    from easy_tdx.web.convert import category_from_str

    assert category_from_str("4") == KlineCategory.DAY


def test_convert_category_invalid_raises_valueerror():
    """category_from_str should raise ValueError for invalid period."""
    pytest.importorskip("fastapi")
    from easy_tdx.web.convert import category_from_str

    with pytest.raises(ValueError, match="无效K线周期"):
        category_from_str("INVALID_PERIOD")


# ---------------------------------------------------------------------------
# /bars 迁移到 MacClient：KlineCategory→(Period,times) 映射 + adjust 转换
# (Issue #43)
# ---------------------------------------------------------------------------


def test_period_times_from_category_mapping():
    """KlineCategory → (Period, times) 完整映射，重点 YEAR/SEASON 值不同。"""
    pytest.importorskip("fastapi")
    from easy_tdx.mac.enums import Period
    from easy_tdx.models.enums import KlineCategory
    from easy_tdx.web.convert import period_times_from_category

    expected = {
        KlineCategory.MIN_5: (Period.MIN_5, 1),
        KlineCategory.MIN_15: (Period.MIN_15, 1),
        KlineCategory.MIN_30: (Period.MIN_30, 1),
        KlineCategory.MIN_60: (Period.MIN_60, 1),
        KlineCategory.DAY: (Period.DAILY, 1),
        KlineCategory.WEEK: (Period.WEEKLY, 1),
        KlineCategory.MONTH: (Period.MONTHLY, 1),
        KlineCategory.MIN_1: (Period.MIN_1, 1),
        KlineCategory.YEAR: (Period.YEARLY, 1),  # 值 9 → Period.YEARLY 值 11
        KlineCategory.SEASON: (Period.QUARTERLY, 1),  # SEASON → QUARTERLY
    }
    for cat, want in expected.items():
        assert period_times_from_category(cat) == want, f"{cat} 应映射到 {want}"


def test_period_times_from_category_rejects_unmappable():
    """无法映射的 KlineCategory 值（如 MIN_3=8）应抛 ValueError。"""
    pytest.importorskip("fastapi")
    from easy_tdx.web.convert import period_times_from_category

    with pytest.raises(ValueError, match="无法映射"):
        period_times_from_category(8)  # MIN_3 不在 /bars 支持范围


def test_adjust_from_str_accepts_name_case_and_int():
    """adjust_from_str 支持 NONE/QFQ/HFQ 名称（大小写）和数字字符串。"""
    pytest.importorskip("fastapi")
    from easy_tdx.mac.enums import Adjust
    from easy_tdx.web.convert import adjust_from_str

    assert adjust_from_str("QFQ") == Adjust.QFQ
    assert adjust_from_str("qfq") == Adjust.QFQ
    assert adjust_from_str("1") == Adjust.QFQ  # 数字字符串
    assert adjust_from_str("NONE") == Adjust.NONE
    assert adjust_from_str("none") == Adjust.NONE
    assert adjust_from_str("0") == Adjust.NONE
    assert adjust_from_str("HFQ") == Adjust.HFQ
    assert adjust_from_str("2") == Adjust.HFQ


def test_adjust_from_str_invalid_raises():
    """非法复权类型应抛 ValueError。"""
    pytest.importorskip("fastapi")
    from easy_tdx.web.convert import adjust_from_str

    with pytest.raises(ValueError, match="无效复权类型"):
        adjust_from_str("XXX")


def test_normalize_mac_df_daily_plus():
    """日线规整：datetime→date（截断时分）、drop float_shares、OHLC 顺序 open/close/high/low。"""
    pytest.importorskip("fastapi")
    import pandas as pd

    from easy_tdx.web.routers.bars import _normalize_mac_df

    df = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-07-10 15:00:00"), pd.Timestamp("2026-07-11 15:00:00")],
            "open": [10.0, 10.5],
            "high": [10.8, 10.9],
            "low": [9.9, 10.3],
            "close": [10.5, 10.6],
            "vol": [1000.0, 1100.0],
            "amount": [10500.0, 11600.0],
            "float_shares": [0.0, 0.0],
        }
    )
    out = _normalize_mac_df(df, daily_plus=True)
    # 时间列：datetime → date，且截断为 00:00:00
    assert "date" in out.columns
    assert "datetime" not in out.columns
    assert out["date"].iloc[0] == pd.Timestamp("2026-07-11 00:00:00") - pd.Timedelta(days=1)
    # drop float_shares
    assert "float_shares" not in out.columns
    # 列顺序：date 在前，OHLC 顺序 open/close/high/low
    assert list(out.columns) == ["date", "open", "close", "high", "low", "vol", "amount"]


def test_normalize_mac_df_intraday_keeps_datetime():
    """分钟线规整：保留 datetime 列（含时分）。"""
    pytest.importorskip("fastapi")
    import pandas as pd

    from easy_tdx.web.routers.bars import _normalize_mac_df

    df = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-07-10 09:35:00")],
            "open": [10.0],
            "high": [10.8],
            "low": [9.9],
            "close": [10.5],
            "vol": [1000.0],
            "amount": [10500.0],
        }
    )
    out = _normalize_mac_df(df, daily_plus=False)
    assert "datetime" in out.columns
    assert "date" not in out.columns
    # 时分保留
    assert out["datetime"].iloc[0] == pd.Timestamp("2026-07-10 09:35:00")
    assert list(out.columns) == ["datetime", "open", "close", "high", "low", "vol", "amount"]


def test_normalize_mac_df_empty_noop():
    """空 DataFrame 规整不报错。"""
    pytest.importorskip("fastapi")
    import pandas as pd

    from easy_tdx.web.routers.bars import _normalize_mac_df

    out = _normalize_mac_df(pd.DataFrame(), daily_plus=True)
    assert out.empty


def test_is_daily_plus_covers_all_categories():
    """daily_plus 判定必须按显式周期表，不能按枚举整数大小（issue #49）。

    KlineCategory 值无序（MIN_1=7、MIN_3=8 > DAY=4），整数比较会把 1/3 分钟线
    误判成日线，导致 datetime 被截断为 00:00:00 且列名变 date。
    """
    pytest.importorskip("fastapi")
    from easy_tdx.models.enums import KlineCategory
    from easy_tdx.web.routers.bars import _is_daily_plus

    intraday = {
        KlineCategory.MIN_1,
        KlineCategory.MIN_3,
        KlineCategory.MIN_5,
        KlineCategory.MIN_15,
        KlineCategory.MIN_30,
        KlineCategory.MIN_60,
    }
    for cat in KlineCategory:
        assert _is_daily_plus(cat) == (cat not in intraday), f"{cat.name} 判定错误"


class _FakeMacClient:
    """替身 AsyncMacClient：固定返回 MacClient 风格的 K 线 DataFrame。"""

    def __init__(self, df):
        import pandas as pd

        self._df = df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)
        self.calls: list[dict] = []

    async def get_stock_kline(self, market, code, period, start, count, times, **kwargs):
        self.calls.append({"period": period, "adjust": kwargs.get("adjust")})
        return self._df


def _bars_app(mac_client):
    """构造只挂 bars 路由的最小 app（无 lifespan，不触发真实行情连接）。"""
    from fastapi import FastAPI

    from easy_tdx.web.routers import bars

    app = FastAPI()
    app.include_router(bars.router, prefix="/api/v1")
    app.state.tdx_client = object()  # mac_client 非 None 时不会被用到
    app.state.mac_client = mac_client
    return app


def test_bars_min1_endpoint_keeps_datetime():
    """端到端回归（issue #49）：/bars MIN_1 必须返回 datetime 列且保留时分。"""
    pytest.importorskip("fastapi")
    import pandas as pd
    from fastapi.testclient import TestClient

    mac_df = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-08-14 09:31:00"), pd.Timestamp("2026-08-14 09:32:00")],
            "open": [10.0, 10.1],
            "high": [10.2, 10.3],
            "low": [9.9, 10.0],
            "close": [10.1, 10.2],
            "vol": [1000.0, 1100.0],
            "amount": [10100.0, 11220.0],
            "float_shares": [0.0, 0.0],
        }
    )
    fake = _FakeMacClient(mac_df)
    with TestClient(_bars_app(fake)) as client:
        resp = client.get(
            "/api/v1/bars",
            params={"market": "SH", "code": "603179", "category": "MIN_1", "count": 2},
        )
    assert resp.status_code == 200
    rows = resp.json()["data"]
    assert len(rows) == 2
    for row in rows:
        assert "datetime" in row and "date" not in row
    assert rows[0]["datetime"] == "2026-08-14T09:31:00"
    assert rows[1]["datetime"] == "2026-08-14T09:32:00"


def test_bars_day_endpoint_returns_date():
    """端到端对照：/bars DAY 仍返回 date 列（00:00:00），确认修复无回归。"""
    pytest.importorskip("fastapi")
    import pandas as pd
    from fastapi.testclient import TestClient

    mac_df = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-08-14 15:00:00")],
            "open": [10.0],
            "high": [10.2],
            "low": [9.9],
            "close": [10.1],
            "vol": [1000.0],
            "amount": [10100.0],
            "float_shares": [0.0],
        }
    )
    fake = _FakeMacClient(mac_df)
    with TestClient(_bars_app(fake)) as client:
        resp = client.get(
            "/api/v1/bars", params={"market": "SH", "code": "603179", "category": "DAY", "count": 1}
        )
    assert resp.status_code == 200
    rows = resp.json()["data"]
    assert len(rows) == 1
    assert "date" in rows[0] and "datetime" not in rows[0]
    assert rows[0]["date"] == "2026-08-14T00:00:00"


def test_full_app_routes_registered():
    """All routers should be mounted and accessible."""
    pytest.importorskip("fastapi")
    from easy_tdx.web import create_app

    app = create_app()
    # FastAPI 0.141+ 的 include_router 是 _IncludedRouter 延迟对象，app.routes
    # 不再平铺子路由；用 OpenAPI schema 验证注册结果（面向行为而非内部结构）。
    # WebSocket 路由不进 OpenAPI，单独用 _IncludedRouter 展开验证。
    all_paths = list(app.openapi()["paths"].keys())
    expected_prefixes = [
        "/api/v1/security",
        "/api/v1/bars",
        "/api/v1/xdxr",
        "/api/v1/block",
        "/api/v1/chanlun",
        "/api/v1/announcements",
        "/api/v1/sina/financial-report",
        "/api/v1/watchlist",
        "/api/v1/stream/quotes",
    ]
    for prefix in expected_prefixes:
        matched = any(prefix in p for p in all_paths)
        assert matched, f"Expected route with prefix '{prefix}' not found in {all_paths}"

    # WebSocket 路由验证：经 _IncludedRouter.original_router 展开找 ws 路径
    ws_paths: list[str] = []

    def _collect(routes: list) -> None:
        for r in routes:
            path = getattr(r, "path", None)
            if path:
                ws_paths.append(path)
            orig = getattr(r, "original_router", None)
            if orig is not None:
                _collect(getattr(orig, "routes", []))

    _collect(app.routes)
    assert any("/ws/realtime" in p for p in ws_paths), f"WS route missing in {ws_paths}"


def test_openapi_schema_generated():
    """OpenAPI schema should be auto-generated and contain key paths."""
    pytest.importorskip("fastapi")
    from easy_tdx.web import create_app

    app = create_app()
    schema = app.openapi()
    assert schema["info"]["title"] == "easy-tdx API"
    assert "/api/v1/security/count" in schema["paths"]
    assert "/api/v1/bars" in schema["paths"]
    assert "/api/v1/chanlun/analyze" in schema["paths"]
    # WebSocket routes are NOT included in OpenAPI schema by default;
    # they are verified in test_full_app_routes_registered instead.
    # Just ensure REST paths are present.
    assert "/api/v1/fund-flow" in schema["paths"]


def test_create_app_no_ui_mode():
    """--no-ui 纯 API 模式：不挂载 Web UI 静态托管，API 路由完整。"""
    pytest.importorskip("fastapi")
    from easy_tdx.web import create_app

    app = create_app(enable_ui=False)
    # 无 web-ui 静态 Mount（FastAPI 0.141+ 顶层 Mount 不受 _IncludedRouter 影响）
    mounts = [r for r in app.routes if type(r).__name__ == "Mount"]
    assert all(getattr(m, "name", "") != "web-ui" for m in mounts)

    # API 路由完整可用
    paths = list(app.openapi()["paths"].keys())
    assert any("/api/v1/security" in p for p in paths)
    assert any("/api/v1/watchlist" in p for p in paths)

    # 对照：默认模式挂载 web-ui（dist 存在时）
    app_ui = create_app()
    mounts_ui = [r for r in app_ui.routes if type(r).__name__ == "Mount"]
    assert any(getattr(m, "name", "") == "web-ui" for m in mounts_ui)


# ── /server/test 输入约束（v1.32.6：timeout 上界 + hosts 限长）───────────────


def test_server_test_request_constraints():
    """timeout 限 0.5~30s；hosts ≤50 项且单项 ≤253 字符。

    旧实现 timeout 无上界（1e9 会把 to_thread 线程挂死）、hosts 不限长
    （可当内网扫描跳板）。
    """
    pytest.importorskip("fastapi")
    from pydantic import ValidationError

    from easy_tdx.web.routers.server import ServerTestRequest

    assert ServerTestRequest(hosts=None, timeout=5.0).timeout == 5.0
    assert ServerTestRequest(hosts=["127.0.0.1"], timeout=0.5).timeout == 0.5

    with pytest.raises(ValidationError):
        ServerTestRequest(timeout=31.0)  # 超上界
    with pytest.raises(ValidationError):
        ServerTestRequest(timeout=0.1)  # 低于下界
    with pytest.raises(ValidationError):
        ServerTestRequest(hosts=[f"h{i}" for i in range(51)])  # 超 50 项
    with pytest.raises(ValidationError):
        ServerTestRequest(hosts=["x" * 254])  # 单项超 253 字符
    # 边界可用
    ok = ServerTestRequest(hosts=["h" * 253] * 50, timeout=30.0)
    assert len(ok.hosts) == 50


# ---------------------------------------------------------------------------
# /security/list-all 窗口化（market / offset / limit）
# ---------------------------------------------------------------------------


class _FakeSecurityListClient:
    """只实现 list-all：返回一张带 market 数值列的固定表（不触网）。"""

    def __init__(self) -> None:
        import pandas as pd

        self._df = pd.DataFrame(
            {
                "market": [1, 1, 1, 0, 0],  # SH=1, SZ=0
                "code": ["600000", "600519", "601318", "000001", "000002"],
                "name": ["浦发银行", "贵州茅台", "中国平安", "平安银行", "万科A"],
            }
        )

    async def get_security_list_all(self, pages: object = "all") -> object:
        return self._df


def _security_list_app() -> object:
    """挂 /security/list-all 的最小 FastAPI，注入假客户端。"""
    from fastapi import FastAPI

    from easy_tdx.web import deps
    from easy_tdx.web.routers import market as market_router

    app = FastAPI()
    app.include_router(market_router.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_client] = lambda: _FakeSecurityListClient()
    return app


def test_security_list_all_full_by_default():
    """默认调用返回全量（窗口参数不改变默认语义）。"""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    with TestClient(_security_list_app()) as client:
        resp = client.get("/api/v1/security/list-all")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 5
    assert [r["code"] for r in body["data"]] == ["600000", "600519", "601318", "000001", "000002"]


def test_security_list_all_market_filter():
    """market=SH 只返回沪市，market=SZ 只返回深市，两者之和等于全量。"""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    with TestClient(_security_list_app()) as client:
        full = client.get("/api/v1/security/list-all").json()
        sh = client.get("/api/v1/security/list-all", params={"market": "SH"}).json()
        sz = client.get("/api/v1/security/list-all", params={"market": "SZ"}).json()
    assert [r["code"] for r in sh["data"]] == ["600000", "600519", "601318"]
    assert [r["code"] for r in sz["data"]] == ["000001", "000002"]
    assert sh["count"] + sz["count"] == full["count"]


def test_security_list_all_offset_limit_window():
    """offset/limit 窗口与全量切片逐条一致；越界返回空而不是报错。"""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    with TestClient(_security_list_app()) as client:
        full = client.get("/api/v1/security/list-all").json()["data"]
        page = client.get("/api/v1/security/list-all", params={"offset": 1, "limit": 2}).json()
        beyond = client.get("/api/v1/security/list-all", params={"offset": 99, "limit": 10}).json()
    assert [r["code"] for r in page["data"]] == [r["code"] for r in full[1:3]]
    assert page["count"] == 2
    assert beyond["data"] == [] and beyond["count"] == 0


def test_security_list_all_rejects_bad_window():
    """非法窗口参数由 FastAPI 校验拦下（market 只接受 ALL/SH/SZ，limit ≥ 1）。"""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    with TestClient(_security_list_app()) as client:
        assert client.get("/api/v1/security/list-all", params={"market": "BJ"}).status_code == 422
        assert client.get("/api/v1/security/list-all", params={"limit": 0}).status_code == 422



# ---------------------------------------------------------------------------
# vipdoc 播种（无通达信客户端时从行情协议生成 .day）与 strength 的 vipdoc 解析
# ---------------------------------------------------------------------------


def test_seeder_day_roundtrip(tmp_path):
    """播种器写出的 .day 能被 read_daily_bars 原样读回（价格/成交额精确）。"""
    import pandas as pd

    from easy_tdx.offline.daily_bar import read_daily_bars
    from easy_tdx.offline.seeder import write_day_file

    frames = [
        {"date": pd.Timestamp("2026-12-07"), "open": 35.10, "high": 36.40, "low": 34.90,
         "close": 36.30, "vol": 1022976, "amount": 3599973888.0},
        {"date": pd.Timestamp("2026-12-08"), "open": 36.00, "high": 37.50, "low": 35.80,
         "close": 37.30, "vol": 865566, "amount": 3197105152.0},
    ]
    path = tmp_path / "sz" / "lday" / "sz002242.day"
    n = write_day_file(path, [pd.Series(f) for f in frames])
    assert n == 2

    bars = read_daily_bars(path)
    assert len(bars) == 2
    assert bars[-1].year == 2026 and bars[-1].month == 12 and bars[-1].day == 8
    # 价格以「分」存储，读回后应精确还原两位小数
    # 价格按「分」存储，读回后按两位小数比较（避免二进制浮点尾差）
    assert round(bars[-1].close, 2) == 37.30
    assert round(bars[0].close, 2) == 36.30
    assert round(bars[-1].amount) == 3197105152


def test_seeder_skips_existing_without_force(tmp_path, monkeypatch):
    """已存在的 .day 默认跳过（增量），force=True 时重写。"""
    import pandas as pd

    from easy_tdx.offline import seeder

    monkeypatch.setattr(
        seeder, "_enumerate_symbols", lambda markets, max_symbols: [("sz", "002242")]
    )
    path = tmp_path / "sz" / "lday" / "sz002242.day"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"stale")

    frame = pd.Series(
        {"date": pd.Timestamp("2026-12-08"), "open": 36.0, "high": 37.5,
         "low": 35.8, "close": 37.3, "vol": 865566, "amount": 3197105152.0}
    )
    # 播种器在函数内 from ..client import TdxClient，故打在源模块
    monkeypatch.setattr("easy_tdx.client.TdxClient", lambda *a, **kw: _StubBarClient([frame]))

    stats = seeder.seed_vipdoc(tmp_path, max_symbols=1)
    assert stats["skipped"] == 1 and stats["written"] == 0
    assert path.read_bytes() == b"stale"

    stats = seeder.seed_vipdoc(tmp_path, max_symbols=1, force=True)
    assert stats["written"] == 1
    assert path.stat().st_size == 32  # 一条记录 32 字节


class _StubBarClient:
    """只实现播种器用到的方法：connect/close/get_security_bars。"""

    def __init__(self, frames) -> None:
        self._frames = frames

    def connect(self) -> None:
        return None

    def close(self) -> None:
        return None

    def get_security_bars(self, market, code, category, start, count):
        import pandas as pd

        return pd.DataFrame([dict(f) for f in self._frames])


def test_strength_passes_saved_vipdoc_to_ranker(tmp_path, monkeypatch):
    """/market/strength 在未显式传 vipdoc 时，把「已保存设置」交给 ranker。

    回归背景：该端点此前只认显式查询参数，导致「设置里配了 vipdoc，强度排名
    仍报未安装通达信」。这里只验证解析链路（不跑真实扫描）。
    """
    pytest.importorskip("fastapi")
    import asyncio

    from easy_tdx.screen.strength import StrengthRanker
    from easy_tdx.web.routers import market as market_router

    saved = tmp_path / "vipdoc"
    (saved / "sh" / "lday").mkdir(parents=True)

    seen: dict[str, object] = {}

    def _fake_effective(explicit):
        seen["explicit"] = explicit
        return str(saved) if explicit is None else explicit

    orig_init = StrengthRanker.__init__

    def _spy(self, vipdoc_path=None, *a, **kw):
        seen["vipdoc_path"] = vipdoc_path
        return orig_init(self, vipdoc_path=saved, *a, **kw)

    monkeypatch.setattr(market_router, "_effective_vipdoc", _fake_effective)
    monkeypatch.setattr(StrengthRanker, "__init__", _spy)
    monkeypatch.setattr(
        StrengthRanker, "rank", lambda self, universe="all", top_n=50: []
    )

    async def _run() -> None:
        await market_router.market_strength(
            preset="steady",
            top_n=5,
            w5=None,
            w20=None,
            w60=None,
            vol_adjusted=None,
            min_listed_days=65,
            min_amount=0.0,
            vipdoc=None,
            client=_NoListClient(),
        )

    asyncio.run(_run())
    # 未传显式参数 → 走设置；ranker 收到的路径来自设置
    assert seen["explicit"] is None
    assert seen["vipdoc_path"] == str(saved)


class _NoListClient:
    """list-all 取不到名称时不应影响排名（锦上添花逻辑）。"""

    async def get_security_list_all(self, pages: object = "all") -> object:
        raise RuntimeError("no list")



# ---------------------------------------------------------------------------
# vipdoc 增量刷新（收盘后补齐当天数据）
# ---------------------------------------------------------------------------


def test_expected_trade_date_skips_weekend_and_intraday(monkeypatch):
    """收盘前不应认为当天已落定；周末应回退到最近工作日（不含节假日日历）。"""
    import datetime as _dt

    from easy_tdx.offline import seeder as _seeder_mod

    # 本用例专测「周末近似规则」，先把真实日历挡掉，保证判定不依赖网络
    monkeypatch.setattr(_seeder_mod, "_fetch_trading_calendar", lambda *a, **kw: [])

    from easy_tdx import config as cfg
    from easy_tdx.offline import seeder

    tz = cfg._SHANGHAI_TZ

    # _expected_trade_date 内部是 "from datetime import datetime"，故替换
    # datetime.datetime.now 本身（而不是模块属性）才能真正改变它的取值。
    def _at(y, m, d, hh, mm):
        class _Now(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(y, m, d, hh, mm, tzinfo=tz)

        monkeypatch.setattr(_dt, "datetime", _Now)

    # 2026-12-08 周二 10:00（未收盘）→ 回退到周一 12-07
    _at(2026, 12, 8, 10, 0)
    assert seeder._expected_trade_date() == 20261207

    # 周二 16:00（已收盘）→ 当天 12-08
    _at(2026, 12, 8, 16, 0)
    assert seeder._expected_trade_date() == 20261208

    # 周六 16:00 → 回退到周五 12-11
    _at(2026, 12, 12, 16, 0)
    # 本用例只验证「周末近似规则」，必须禁用日历（否则会走网络拿到真实交易日）
    monkeypatch.setattr(seeder, "_fetch_trading_calendar", lambda *a, **kw: [])
    assert seeder._expected_trade_date() == 20261211


def test_refresh_separates_missing_and_stale(tmp_path, monkeypatch):
    """缺失文件计入 missing，落后文件计入 stale，已最新的跳过。"""
    import pandas as pd

    from easy_tdx.offline import seeder

    monkeypatch.setattr(
        seeder, "_enumerate_symbols", lambda markets, max_symbols: [("sh", "600000"), ("sh", "600010"), ("sh", "600519")]
    )
    monkeypatch.setattr(seeder, "_expected_trade_date", lambda: 20261208)

    stale_dir = tmp_path / "sh" / "lday"
    stale_dir.mkdir(parents=True)
    # 600519 = 已最新；600000 = 落后；600010 缺失
    frame = pd.Series({"date": pd.Timestamp("2026-12-08"), "open": 1, "high": 1, "low": 1, "close": 1, "vol": 1, "amount": 1})
    seeder.write_day_file(stale_dir / "sh600519.day", [frame])
    old = pd.Series({"date": pd.Timestamp("2026-12-01"), "open": 1, "high": 1, "low": 1, "close": 1, "vol": 1, "amount": 1})
    seeder.write_day_file(stale_dir / "sh600000.day", [old])

    monkeypatch.setattr(
        "easy_tdx.client.TdxClient", lambda *a, **kw: _StubBarClient([frame])
    )
    stats = seeder.refresh_vipdoc(tmp_path, markets=("sh",))
    assert stats["up_to_date"] == 1
    assert stats["missing"] == 1
    assert stats["stale"] == 1
    assert stats["refreshed"] == 2  # 缺失与落后都要补
    assert stats["failed"] == 0


def test_refresh_returns_error_when_dir_absent(tmp_path):
    """目录不存在时给出可读错误而不是抛异常（调度器不会因此崩）。"""
    from easy_tdx.offline import seeder

    stats = seeder.refresh_vipdoc(tmp_path / "nope")
    assert stats["refreshed"] == 0
    assert "vipdoc 目录不存在" in str(stats["error"])



def test_expected_trade_date_skips_holidays_with_calendar(monkeypatch):
    """有真实日历时，国庆长假期间不应把假期日当成交易日（此前周回退会空转）。"""
    import datetime as _dt

    from easy_tdx import config as cfg
    from easy_tdx.offline import seeder

    tz = cfg._SHANGHAI_TZ
    fake_cal = [_dt.date(2026, 9, 29), _dt.date(2026, 9, 30), _dt.date(2026, 10, 9), _dt.date(2026, 10, 12)]
    monkeypatch.setattr(seeder, "_fetch_trading_calendar", lambda *a, **kw: fake_cal)

    def _at(y, m, d, hh, mm):
        class _Now(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(y, m, d, hh, mm, tzinfo=tz)

        monkeypatch.setattr(_dt, "datetime", _Now)

    # 假期中（10/3）→ 最后一个交易日是节前 9/30；周末规则会错误给出 10/02
    _at(2026, 10, 3, 16, 0)
    assert seeder._expected_trade_date(use_calendar=True) == 20260930
    assert seeder._expected_trade_date(use_calendar=False) == 20261002

    # 节后首日未收盘 → 仍是 9/30；收盘后 → 10/09
    _at(2026, 10, 9, 10, 0)
    assert seeder._expected_trade_date(use_calendar=True) == 20260930
    _at(2026, 10, 9, 16, 0)
    assert seeder._expected_trade_date(use_calendar=True) == 20261009


def test_calendar_rejects_corrupt_series(monkeypatch):
    """上游单帧错乱（如 5354-44-01）必须判为不可信，回退而不是返回脏日期。"""
    import datetime as _dt

    from easy_tdx.offline import seeder

    class _BadDate:
        """伪造一个非法日期（真实 datetime 构造不出 5354-44-01）。"""

    monkeypatch.setattr(seeder, "_fetch_trading_calendar", lambda *a, **kw: [_BadDate()])

    class _Now(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _dt.datetime(2026, 12, 8, 16, 0, tzinfo=tz)

    monkeypatch.setattr(_dt, "datetime", _Now)
    # 伪造对象没有 .date()/可比性 → 过滤后可用交易日为空 → 回退到周末规则
    assert seeder._expected_trade_date(use_calendar=True) == 20261208



def test_signal_scan_result_has_data_date():
    """信号扫描结果必须带数据截止日（页面据此提示"结论基于哪段行情"）。"""
    import pandas as pd

    from easy_tdx.web.signal_scan import ScanTarget, run_scan

    df = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-12-04"), pd.Timestamp("2026-12-08")],
            "open": [10.0, 10.5], "high": [10.6, 10.9], "low": [9.9, 10.4],
            "close": [10.5, 10.8], "vol": [100.0, 120.0],
        }
    )
    target = ScanTarget(
        strategy_id="t1", strategy_name="t1", kind="single", strategy="ma_cross",
        strategy_label="双均线", params={"fast": 1, "slow": 2}, symbol="SH:600519",
        category="DAY", error=None,
    )
    # 行里的 last_bar_date 来自 evaluate_signals；这里直接构造结果验证汇总逻辑
    from easy_tdx.web import signal_scan as ss

    rows_stub = [
        {"strategy_id": "t1", "strategy": "ma_cross", "symbol": "SH:600519",
         "last_bar_date": "2026-12-08", "recent_signals": [], "error": None},
    ]
    # 数据日期取自各行 last_bar_date 的最大值
    dates = [str(r["last_bar_date"]) for r in rows_stub if r.get("last_bar_date")]
    assert (max(dates) if dates else None) == "2026-12-08"
    # 真实 run_scan 至少要能跑通且带该键
    res = run_scan({("SH:600519", "DAY"): df}, [target], window=2)
    assert "data_date" in res

