"""市场信息路由：证券列表、实时行情、市场统计、资金流向、涨停生态。"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from easy_tdx.web.convert import market_from_str
from easy_tdx.web.deps import get_client, get_gateway
from easy_tdx.web.schemas import (
    CountResponse,
    DataFrameResponse,
    DictResponse,
    QuoteRequest,
)

router = APIRouter(tags=["market"])

# 涨停生态结果缓存（vipdoc 盘中随通达信客户端落盘更新，60s 足够新鲜）。
# 键 = effective vipdoc（显式参数 > 已存设置 > None）：不同数据目录的扫描
# 结果必须互不串台。
_limitup_cache: dict[str | None, tuple[float, dict[str, Any]]] = {}
_LIMITUP_TTL = 60.0
# 涨停逐日历史缓存（历史数据不变，10 分钟；键 = (days, effective vipdoc)）
_limitup_history_cache: dict[tuple[int, str | None], tuple[float, dict[str, Any]]] = {}

# 缓存键由用户可控的 vipdoc 查询参数生成，必须限幅：否则调用方用不同字符串
# 反复请求即可无上限增长（每条目还持有数千行聚合结果）。超出即整体清空——
# 这些缓存都是可重建的派生数据，代价只是下一次重扫。
_MAX_CACHE_ENTRIES = 16


def _cache_guard(cache: dict[Any, Any]) -> None:
    if len(cache) >= _MAX_CACHE_ENTRIES:
        cache.clear()


def _df_response(df: Any) -> DataFrameResponse:
    """将 DataFrame 转为 API 响应。"""
    return DataFrameResponse.from_dataframe(df)


@router.get("/security/count", response_model=CountResponse)
async def security_count(
    market: str = Query(..., description="市场: SZ, SH, BJ"),
    client: Any = Depends(get_client),
) -> CountResponse:
    """获取市场证券总数。"""
    count = await client.get_security_count(market_from_str(market))
    return CountResponse(count=count)


@router.get("/security/list", response_model=DataFrameResponse)
async def security_list(
    market: str = Query(..., description="市场: SZ, SH, BJ"),
    start: int = Query(0, ge=0, description="分页起始位置"),
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """获取证券列表（每页约1000条）。"""
    df = await client.get_security_list(market_from_str(market), start)
    return _df_response(df)


@router.get("/security/list-all", response_model=DataFrameResponse)
async def security_list_all(
    pages: int = Query(
        0,
        ge=0,
        description="拉取页数（每个市场每页 1000 条）；0 = 全部（默认，结果会写入缓存）",
    ),
    market: str = Query(
        "ALL",
        pattern="^(ALL|SH|SZ)$",
        description="只返回该市场的 A 股（ALL = 沪深合并，默认）",
    ),
    offset: int = Query(0, ge=0, description="从合并结果的第几条开始返回（窗口化，默认 0）"),
    limit: int | None = Query(
        None, ge=1, le=5000, description="最多返回多少条（默认全部；供大列表分批加载）"
    ),
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """获取沪深 A 股列表（可按市场/窗口切片）。

    默认（``pages=0``）走「全部」分支：取满后写入缓存，后续请求命中缓存。
    此前默认是 1 页且下游只认 ``"all"`` 字符串，导致这个接口**从未写进缓存**，
    每次调用都要现场翻页。传 ≥1 的整数仍表示「每个市场只取前 N 页、不缓存」。

    窗口化（``market`` / ``offset`` / ``limit``）在**取回完整列表之后**切片，
    因此不会破坏缓存语义（默认调用永远拿全量并落盘）；前端大列表可以按
    ``offset`` 递增翻页，不必一次吃下近 1 MB 的响应。``market`` 过滤也走缓存，
    不额外增加网络请求。
    """
    df = await client.get_security_list_all(pages=pages if pages >= 1 else "all")
    if df is None or len(df) == 0:
        return _df_response(df)

    if market != "ALL" and "market" in df.columns:
        # 缓存里的 market 列是数值枚举（SH=1 / SZ=0），这里按枚举值过滤
        df = df[df["market"] == market_from_str(market)]

    start = offset
    stop = None if limit is None else offset + limit
    window = df.iloc[start:stop]
    return _df_response(window)


@router.post("/quotes", response_model=DataFrameResponse)
async def security_quotes(
    req: QuoteRequest,
    client: Any = Depends(get_client),
    gateway: Any = Depends(get_gateway),
) -> DataFrameResponse:
    """批量获取实时五档行情（最多80只/次）。

    按市场分组分流：A 股走标准协议；港股 / 美股走扩展市场协议栈
    （``MarketGateway``）。两条栈互相发不了对方的请求，不能混批。
    """
    import pandas as pd

    from easy_tdx.markets import is_ex, normalize_market

    grouped: dict[str, list[str]] = {}
    for s in req.stocks:
        token = normalize_market(s.market)
        grouped.setdefault(token, []).append(s.code)

    async def _one_market(token: str, codes: list[str]) -> Any:
        if is_ex(token):
            if gateway is None:
                raise HTTPException(
                    status_code=503,
                    detail=f"{token} 行情网关未初始化（扩展市场协议栈 7727 不可用）",
                )
            return await gateway.quotes(token, codes)
        m = market_from_str(token)
        return await client.get_security_quotes([(m, c) for c in codes])

    # 各市场并行取数：互不阻塞（港美股各自可能回落快照），混批耗时取 max 而非 sum；
    # 单个市场失败不影响其它市场已拿到的报价（此前串行 + 整体抛错，一个慢市场拖垮整批）。
    results = await asyncio.gather(
        *(_one_market(t, c) for t, c in grouped.items()), return_exceptions=True
    )
    frames: list[pd.DataFrame] = []
    errors: list[Exception] = []
    for r in results:
        if isinstance(r, Exception):
            errors.append(r)
        elif r is not None and len(r):
            frames.append(r)

    if not frames:
        if errors:
            first = errors[0]
            if isinstance(first, HTTPException):
                raise first
            raise HTTPException(status_code=502, detail=f"行情取数失败：{first}")
        return _df_response(pd.DataFrame())
    combined = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    return _df_response(combined)


@router.get("/market/stat", response_model=DataFrameResponse)
async def market_stat(
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """获取 A 股全市场涨跌统计。"""
    df = await client.get_market_stat()
    return _df_response(df)


@router.get("/market/session")
async def market_session() -> dict[str, Any]:
    """A 股有效行情时段判断（供前端自动刷新门控校准）。

    窗口 09:15~11:30、13:00~15:05（含集合竞价缓冲，午休除外），周一至周五。
    节假日不做日历判断——盘外误判为盘中只会多拉一次快照，无副作用。
    """
    from easy_tdx.realtime.session import session_info

    return session_info()


# 本地 vipdoc 路径设置（应用级 KV，重启不丢；涨停生态/涨停历史共用）
_VIPDOC_KEY = "vipdoc"


def _effective_vipdoc(explicit: str | None) -> str | None:
    """vipdoc 解析优先级：显式参数 > 已存设置 > 自动检测（None）。

    显式参数与 PUT /settings/vipdoc 走同一套校验（必须是已存在的目录）：
    该值会直达文件系统遍历，未校验时任意目录都可被指定为"数据目录"。
    """
    if explicit:
        p = Path(explicit)
        if not p.is_dir():
            raise ValueError(f"vipdoc 路径不存在或不是目录: {p}")
        return explicit
    from easy_tdx.web.app_settings_store import get_app_settings_store

    return get_app_settings_store().get(_VIPDOC_KEY)


@router.get("/settings/vipdoc/refresh")
async def get_vipdoc_refresh_status(request: Request) -> dict[str, Any]:
    """查看 vipdoc 日线库的保鲜状态（最近一次增量刷新结果 + 当前最新日期）。"""
    refresher = getattr(getattr(request.app.state, "vipdoc_refresher", None), "status", None)
    refresher_state = refresher() if callable(refresher) else None
    effective = _effective_vipdoc(None)
    expected = 0
    latest = None
    try:
        from easy_tdx.offline.seeder import _expected_trade_date, _last_bar_date
        from easy_tdx.offline.paths import resolve_vipdoc

        expected = _expected_trade_date()
        if effective:
            base = resolve_vipdoc(effective)
            # 抽查沪市一只蓝筹作为「数据新鲜度」的代表
            latest = _last_bar_date(base / "sh" / "lday" / "sh600519.day")
    except Exception:  # noqa: BLE001 — 状态接口永远返回，不因缺数据而 500
        pass
    return {
        "vipdoc": effective,
        "expected_date": expected,
        "sample_latest_date": latest,
        "fresh": bool(latest and expected and latest >= expected),
        "state": refresher_state,
    }


@router.get("/settings/vipdoc")
async def get_vipdoc_setting() -> dict[str, Any]:
    """读取本地 vipdoc 路径设置（含自动检测的当前生效值，供涨停生态页配置）。"""
    from easy_tdx.web.app_settings_store import get_app_settings_store

    stored = get_app_settings_store().get(_VIPDOC_KEY)
    effective = _effective_vipdoc(None)
    try:
        from easy_tdx.offline.paths import resolve_vipdoc

        resolved = str(resolve_vipdoc(effective))
    except Exception:  # noqa: BLE001 — 未检测到/路径无效
        resolved = None
    return {"stored": stored, "resolved": resolved}


@router.put("/settings/vipdoc")
async def set_vipdoc_setting(req: dict[str, Any]) -> dict[str, Any]:
    """保存/清除本地 vipdoc 路径设置（空串 = 恢复自动检测）。

    保存即校验目录存在；成功后清空涨停生态/历史缓存，下次扫描立用新路径。
    """
    from easy_tdx.offline.paths import resolve_vipdoc
    from easy_tdx.web.app_settings_store import get_app_settings_store

    path = str(req.get("path") or "").strip()
    if path:
        p = Path(path)
        if not p.is_dir():
            raise ValueError(f"路径不存在或不是目录: {p}")
        get_app_settings_store().set(_VIPDOC_KEY, str(p))
        resolved = str(resolve_vipdoc(str(p)))
    else:
        get_app_settings_store().delete(_VIPDOC_KEY)
        resolved = None
    # 路径变更后旧扫描结果作废
    global _limitup_cache
    _limitup_cache.clear()
    _limitup_history_cache.clear()
    return {"stored": path, "resolved": resolved}


@router.get("/limitup-ecology", response_model=DictResponse)
async def limitup_ecology(
    vipdoc: str | None = Query(None, description="离线数据目录（默认自动检测）"),
) -> DictResponse:
    """涨停生态：连板天梯 / 首板二板分布 / 炸板 / 跌停（本地 vipdoc 日线离线回算）。

    结果的 ``data_date`` 为 vipdoc 数据日期——数据新鲜度取决于本机通达信客户端
    的盘后下载/盘中落盘，前端必须明示该日期。全市场扫描约需数秒，结果缓存 60s。
    涨停判定按代码段：主板 10%（含 5% 疑似 ST 标记）、创业板/科创板 20%；
    .day 文件无名称，name 由前端经批量报价补齐。
    """
    effective = _effective_vipdoc(vipdoc)
    now = time.monotonic()
    cached = _limitup_cache.get(effective)
    if cached is not None and now - cached[0] < _LIMITUP_TTL:
        return DictResponse.from_dict(cached[1])

    def _scan() -> dict[str, Any]:
        from easy_tdx.screen.limitup import compute_limitup_ecology

        eco = compute_limitup_ecology(effective)
        vipdoc_path = None
        try:
            from easy_tdx.offline.paths import resolve_vipdoc

            vipdoc_path = str(resolve_vipdoc(effective))
        except Exception:  # noqa: BLE001 — 未检测到时前端展示配置入口
            pass
        return {
            "data_date": eco.data_date,
            "total": eco.total,
            "vipdoc_path": vipdoc_path,
            "summary": eco.summary(),
            "limit_up": [asdict(e) for e in eco.limit_up],
            "limit_down": [asdict(e) for e in eco.limit_down],
            "blown": [asdict(e) for e in eco.blown],
        }

    payload = await asyncio.to_thread(_scan)
    _cache_guard(_limitup_cache)
    _limitup_cache[effective] = (now, payload)
    return DictResponse.from_dict(payload)


@router.get("/market/sentiment/today", response_model=DictResponse)
async def sentiment_today(
    date: int | None = Query(None, description="交易日 YYYYMMDD，缺省=最近有采样的日期"),
) -> DictResponse:
    """当日情绪分钟曲线（上涨/下跌/涨停/跌停家数、上涨占比、总成交额）。

    数据来自 :class:`easy_tdx.web.sentiment_sampler.SentimentSampler` 的盘中
    逐分钟采样——服务重启不丢（SQLite 持久化），但首次上线前无历史。
    """
    from easy_tdx.web.sentiment_store import get_sentiment_store

    store = get_sentiment_store()
    d = date or store.latest_date()
    if not d:
        return DictResponse.from_dict({"date": 0, "count": 0, "samples": []})
    rows = store.day_samples(d)
    for r in rows:
        denom = max(r["up_count"] + r["down_count"], 1)
        r["up_ratio"] = round(100.0 * r["up_count"] / denom, 1)
    return DictResponse.from_dict({"date": d, "count": len(rows), "samples": rows})


@router.get("/market/sentiment/history", response_model=DictResponse)
async def sentiment_history(
    days: int = Query(60, ge=5, le=250, description="聚合天数"),
) -> DictResponse:
    """逐日情绪聚合（收盘快照的上涨占比/涨跌停家数/成交额 + 涨停峰值）。

    同样依赖采样器的积累；涨停/跌停家数的"无采样历史"可用
    ``/market/limitup-history``（vipdoc 离线回补）替代。
    """
    from easy_tdx.web.sentiment_store import get_sentiment_store

    rows = get_sentiment_store().daily_history(days)
    return DictResponse.from_dict({"count": len(rows), "days": rows})


@router.get("/market/limitup-history", response_model=DictResponse)
async def limitup_history(
    days: int = Query(60, ge=5, le=250, description="回补交易日数"),
    vipdoc: str | None = Query(None, description="离线数据目录（默认自动检测）"),
) -> DictResponse:
    """涨停/跌停家数逐日历史（本地 vipdoc 离线回补，无需采样积累）。

    全市场扫描约需数十秒，结果缓存 10 分钟。日期覆盖受 vipdoc 数据范围限制。
    """
    effective = _effective_vipdoc(vipdoc)
    now = time.monotonic()
    cached = _limitup_history_cache.get((days, effective))
    if cached is not None and now - cached[0] < 600:
        return DictResponse.from_dict(cached[1])

    def _scan() -> dict[str, Any]:
        from easy_tdx.screen.limitup import compute_limitup_history

        rows = compute_limitup_history(effective, days=days)
        return {"count": len(rows), "days": rows}

    payload = await asyncio.to_thread(_scan)
    _cache_guard(_limitup_history_cache)
    _limitup_history_cache[(days, effective)] = (now, payload)
    return DictResponse.from_dict(payload)


@router.get("/market/board-fund/history", response_model=DictResponse)
async def board_fund_history(
    days: int = Query(15, ge=1, le=90, description="返回交易日数"),
) -> DictResponse:
    """行业主力净流入逐日排行（FundFlowSampler 每交易日 14:45 后采样一条）。

    口径：涨幅前 50 名行业中主力净流入最高的 10 个（逐板块 summary 太贵，
    非全市场严格排序）。数据需采样积累，页面空态有明示。
    """
    from easy_tdx.web.sentiment_store import get_sentiment_store

    days_rows = get_sentiment_store().list_fund_days(days)
    return DictResponse.from_dict({"count": len(days_rows), "days": days_rows})


@router.get("/fund-flow", response_model=DataFrameResponse)
async def fund_flow(
    market: str = Query(..., description="市场: SZ, SH"),
    code: str = Query(..., min_length=6, max_length=6, description="6位股票代码"),
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """获取个股当日资金流向。

    口径注意：按聚合后单笔成交额分档，与东财/同花顺"主力净流入"不可比（Issue #55）。
    """
    df = await client.get_fund_flow(market_from_str(market), code)
    return _df_response(df)


@router.get("/fund-flow/history", response_model=DataFrameResponse)
async def history_fund_flow(
    market: str = Query(..., description="市场: SZ, SH"),
    code: str = Query(..., min_length=6, max_length=6, description="6位股票代码"),
    start: int = Query(0, ge=0),
    count: int = Query(100, ge=1, le=800),
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """获取个股历史日线资金流向。

    口径注意：按聚合后单笔成交额分档，与东财/同花顺"主力净流入"不可比（Issue #55）。
    """
    df = await client.get_history_fund_flow(market_from_str(market), code, start, count)
    return _df_response(df)


@router.get("/market/strength", response_model=DataFrameResponse)
async def market_strength(
    preset: str = Query(
        "steady",
        description="预设模式: steady(中长期稳健) / breakout(近期妖股) / balanced(均衡)",
    ),
    w5: float | None = Query(None, description="自定义 5 日权重（覆盖预设）"),
    w20: float | None = Query(None, description="自定义 20 日权重（覆盖预设）"),
    w60: float | None = Query(None, description="自定义 60 日权重（覆盖预设）"),
    vol_adjusted: bool | None = Query(None, description="波动率惩罚开关（覆盖预设）"),
    top_n: int = Query(50, ge=1, le=5000, description="返回前 N 名"),
    universe: str = Query("all", description="范围: all/sh/sz/core（core=核心龙头池159只）"),
    min_listed_days: int = Query(65, ge=30, description="最小上市天数"),
    min_amount: float = Query(0.0, ge=0, description="最近 5 日日均成交额下限（元）"),
    vipdoc: str | None = Query(None, description="离线数据目录（默认自动检测）"),
    client: Any = Depends(get_client),
) -> DataFrameResponse:
    """全市场强势股排名（基于本地通达信 .day 日线文件）。

    按 5/20/60 日涨幅加权合成强势分。三种预设：

    - **steady**: 中长期稳健（60日主导 + 波动率惩罚），选出稳着涨的票
    - **breakout**: 近期妖股爆发（5日主导，纯涨幅），选出短期最猛的票
    - **balanced**: 三周期均衡 + 波动率调整

    注意：需要本地 vipdoc 数据，扫描 ~5000 只约 30-60 秒。
    vipdoc 解析顺序：显式查询参数 > 已保存设置（PUT /settings/vipdoc）> 自动检测。
    没有通达信客户端时，可先用 easy-tdx offline seed-vipdoc 从行情协议生成本地库。
    """
    import asyncio

    from easy_tdx.screen.strength import StrengthRanker

    # 与涨停生态同口径：显式参数 > 已存设置（PUT /settings/vipdoc）> 自动检测。
    # 此前只认显式参数，导致「设置里配好了 vipdoc，强度排名却仍报未安装通达信」。
    effective_vipdoc = _effective_vipdoc(vipdoc)

    ranker = StrengthRanker(
        vipdoc_path=effective_vipdoc,
        preset=preset,
        w5=w5,
        w20=w20,
        w60=w60,
        vol_adjusted=vol_adjusted,
        min_listed_days=min_listed_days,
        min_amount=min_amount,
    )

    # Web 端用线程池执行，避免阻塞事件循环（扫描全市场耗时较长）
    # 注：在协程内用 get_running_loop() 而非 get_event_loop()，
    # 后者在 Python 3.12+ 已弃用。
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(None, lambda: ranker.rank(universe=universe, top_n=top_n))

    # 补全股票名称：离线 .day 文件名里没有名字，而列表接口（走缓存）能廉价提供，
    # 免得调用方拿到一串只有代码的排名还要自己去查名。
    name_map: dict[str, str] = {}
    try:
        adf = await client.get_security_list_all(pages="all")
        if adf is not None and len(adf) and "name" in adf.columns:
            name_map = dict(zip(adf["code"].astype(str), adf["name"].astype(str)))
    except Exception:  # noqa: BLE001 — 名称只是锦上添花，取不到不影响排名
        name_map = {}

    records = [
        {
            "rank": r.rank,
            "code": r.code,
            "market": r.market,
            "name": r.name or name_map.get(r.code, ""),
            "last_close": r.last_close,
            "last_date": r.last_date,
            "ret_5": r.ret_5,
            "ret_20": r.ret_20,
            "ret_60": r.ret_60,
            "vol_20": r.vol_20,
            "strength": r.strength,
        }
        for r in results
    ]
    return DataFrameResponse(data=records, count=len(records))
