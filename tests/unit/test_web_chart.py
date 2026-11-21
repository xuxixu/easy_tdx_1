"""K 线图 option 路由测试（pyecharts 组装 + 终端口径，离线）。"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("pyecharts")

from fastapi.testclient import TestClient  # noqa: E402

from easy_tdx.web import create_app  # noqa: E402


def _bars(n: int = 60) -> list[dict[str, object]]:
    return [
        {
            "datetime": f"2024-03-{i + 1:02d}",
            "open": 10.0 + i * 0.1,
            "high": 10.5 + i * 0.1,
            "low": 9.8 + i * 0.1,
            "close": 10.2 + i * 0.1,
            "vol": 1000.0 + i,
        }
        for i in range(n)
    ]


def _ma_item() -> dict[str, object]:
    return {
        "id": "ma",
        "formula": "MA5: MA(C,5);",
        "pane": "main",
        "display": {"MA5": "MA5"},
        "colors": {"MA5": "#f0a020"},
        "dashed": [],
        "bar_cols": [],
    }


def _macd_item() -> dict[str, object]:
    return {
        "id": "macd",
        "formula": "DIF: EMA(C,12)-EMA(C,26); DEA: EMA(DIF,9); MACD_HIST: (DIF-DEA)*2;",
        "pane": "sub",
        "display": {"DIF": "DIF", "DEA": "DEA", "MACD_HIST": "MACD"},
        "colors": {"DIF": "#f0a020", "DEA": "#4a9eff", "MACD_HIST": "#f0a020"},
        "dashed": [],
        "bar_cols": ["MACD_HIST"],
    }


def _client() -> TestClient:
    return TestClient(create_app())


def _option(body: dict[str, object]) -> dict[str, object]:
    client = _client()
    r = client.post("/api/v1/chart/kline-option", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["count"] == len(body["bars"])  # type: ignore[index]
    assert isinstance(data["option"], dict)
    return data["option"]  # type: ignore[no-any-return]


def _no_nan(obj: object) -> None:
    if isinstance(obj, float):
        assert not (math.isnan(obj) or math.isinf(obj)), f"NaN/inf 漏出：{obj}"
    elif isinstance(obj, dict):
        for v in obj.values():
            _no_nan(v)
    elif isinstance(obj, list):
        for v in obj:
            _no_nan(v)


def test_structure_ma_macd():
    opt = _option({"bars": _bars(), "items": [_ma_item(), _macd_item()]})
    assert opt["backgroundColor"] == "transparent"
    assert len(opt["grid"]) == 3
    assert len(opt["xAxis"]) == 3 and len(opt["yAxis"]) == 3
    assert all(ax["data"][0] == "2024-03-01" for ax in opt["xAxis"])
    kinds = [(s["name"], s["type"]) for s in opt["series"]]
    assert kinds == [
        ("K线", "candlestick"),
        ("MA5", "line"),
        ("成交量", "bar"),
        ("DIF", "line"),
        ("DEA", "line"),
        ("MACD", "bar"),
    ]
    # 图例合并为单个（bar 不进副图图例，与旧口径一致）
    assert opt["legend"]["data"] == ["K线", "MA5", "DIF,DEA"]
    # dataZoom 双份 + 轴全覆盖
    assert len(opt["dataZoom"]) == 2
    assert opt["dataZoom"][0]["xAxisIndex"] == [0, 1, 2]
    # tooltip 由前端合并，后端不下发
    assert "tooltip" not in opt


def test_line_data_unwrapped_and_aligned():
    opt = _option({"bars": _bars(), "items": [_ma_item()]})
    ma = next(s for s in opt["series"] if s["name"] == "MA5")
    assert len(ma["data"]) == 60
    assert ma["data"][:4] == [None, None, None, None]
    assert ma["data"][4] == pytest.approx((10.2 + 10.3 + 10.4 + 10.5 + 10.6) / 5)
    assert ma["lineStyle"]["width"] == 1
    assert ma["lineStyle"]["type"] == "solid"
    _no_nan(opt)


def test_candle_and_volume_colors():
    opt = _option(
        {
            "bars": _bars(),
            "items": [],
            "axis_color": "#2a2e3a",
            "up_color": "#ef4146",
            "down_color": "#18a058",
        }
    )
    k = next(s for s in opt["series"] if s["name"] == "K线")
    assert k["itemStyle"] == {
        "color": "#ef4146",
        "color0": "#18a058",
        "borderColor": "#ef4146",
        "borderColor0": "#18a058",
    }
    assert k["data"][0] == [10.0, 10.2, 9.8, 10.5]  # [开, 收, 低, 高] 前端口径
    vol = next(s for s in opt["series"] if s["name"] == "成交量")
    assert vol["data"][0] == {"value": 1000.0, "itemStyle": {"color": "#ef4146"}}
    assert vol["barWidth"] == "60%"
    assert opt["yAxis"][0]["splitLine"]["lineStyle"]["color"] == "#2a2e3a"


def test_no_sub_two_grids():
    opt = _option({"bars": _bars(), "items": [_ma_item()]})
    assert len(opt["grid"]) == 2
    assert len(opt["xAxis"]) == 2
    assert opt["legend"]["data"] == ["K线", "MA5"]
    assert opt["dataZoom"][0]["xAxisIndex"] == [0, 1]


def test_unmapped_column_fallback():
    opt = _option(
        {
            "bars": _bars(),
            "items": [
                {"id": "c1", "formula": "XYZ: MA(C,5);", "pane": "main"},
            ],
        }
    )
    names = [s["name"] for s in opt["series"]]
    assert "XYZ" in names
    xyz = next(s for s in opt["series"] if s["name"] == "XYZ")
    assert xyz["lineStyle"]["color"] == "#f97316"  # 兜底色表首位


def test_values_length_normalized():
    opt = _option(
        {
            "bars": _bars(10),
            "items": [
                {
                    "id": "ma",
                    "formula": "MA5: MA(C,5);",
                    "pane": "main",
                    "display": {"MA5": "MA5"},
                    "colors": {"MA5": "#f0a020"},
                }
            ],
        }
    )
    ma = next(s for s in opt["series"] if s["name"] == "MA5")
    assert len(ma["data"]) == 10


def test_bad_formula_400_empty_bars_422():
    client = _client()
    r = client.post(
        "/api/v1/chart/kline-option",
        json={"bars": _bars(), "items": [{"id": "x", "formula": "A := ;", "pane": "main"}]},
    )
    assert r.status_code == 400
    r2 = client.post("/api/v1/chart/kline-option", json={"bars": [], "items": []})
    assert r2.status_code == 422
    r3 = client.post(
        "/api/v1/chart/kline-option",
        json={"bars": _bars(), "items": [], "axis_color": "red"},
    )
    assert r3.status_code == 422


def test_deterministic():
    body = {"bars": _bars(), "items": [_ma_item(), _macd_item()]}
    assert _option(body) == _option(body)


def test_kline_style_tokens_and_viewport():
    """K 线图默认视窗与图表 token 由前后端共享，避免样式漂移。"""
    opt = _option({"bars": _bars(600), "items": [_ma_item()]})
    assert opt["legend"]["itemWidth"] == 12
    assert opt["legend"]["itemHeight"] == 8
    assert opt["dataZoom"][1]["height"] == 14
    assert opt["dataZoom"][1]["bottom"] == 6
    assert opt["dataZoom"][1]["start"] == pytest.approx(80)
    assert opt["grid"][0]["left"] == 56


def test_repairs_inverted_ohlc_envelope():
    """历史脏行 high<low 应被外包络修正，而不是让整段 K 线 400。"""
    client = _client()
    bad = _bars(3)
    bad[1]["high"] = 0.1
    bad[1]["low"] = 99.0
    r = client.post("/api/v1/chart/kline-option", json={"bars": bad, "items": []})
    assert r.status_code == 200
    k = next(s for s in r.json()["option"]["series"] if s["name"] == "K线")
    open_, close_, low_, high_ = k["data"][1]
    assert high_ >= max(open_, close_, low_)
    assert low_ <= min(open_, close_, high_)


def test_rejects_non_finite_or_negative_ohlcv():
    client = _client()
    bad = _bars(3)
    bad[1]["close"] = 0
    r = client.post("/api/v1/chart/kline-option", json={"bars": bad, "items": []})
    assert r.status_code == 400
    assert "正数" in r.json()["detail"]


def test_date_labels_rendered_once_on_bottom_grid():
    """日期轴标签只画一次，且落在最下方那个 grid 上。

    回归：有副图时 grid1（成交量）与 grid2（副图）都带日期标签，屏幕上就是
    两行一模一样的日期（主图那行早已关闭），既挤又不像交易软件的做法。
    """
    opt = _option({"bars": _bars(), "items": [_ma_item(), _macd_item()]})
    xs = opt["xAxis"]
    assert len(xs) == 3
    assert xs[0]["axisLabel"]["show"] is False, "主图不画日期"
    assert xs[1]["axisLabel"]["show"] is False, "有副图时成交量图不画日期（避免重复）"
    # 最下副图保持默认显示（不显式关闭即为显示）
    assert xs[2].get("axisLabel", {}).get("show", True) is not False


def test_date_labels_shown_when_no_sub_pane():
    """无副图时成交量图即最下方，日期必须显示。"""
    opt = _option({"bars": _bars(), "items": [_ma_item()]})
    xs = opt["xAxis"]
    assert len(xs) == 2
    assert xs[1]["axisLabel"]["show"] is True


def test_kline_option_accepts_full_history():
    """上限 10000：前端 fetchBars 全量（约 9600 根）不能被 422 拒掉。

    回归：原上限 2000，历史上限放开到上证指数全部历史（1990-12 上市至今
    约 9600 根）后，2001 根的请求直接 422 且前端只显示 [object Object]。
    """
    opt = _option({"bars": _bars(2001)})
    assert len(opt["xAxis"][0]["data"]) == 2001
