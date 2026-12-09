"""从通达信行情协议落盘生成本地 vipdoc 日线库。

为什么需要这个模块
------------------
/market/strength（强势股排名）、涨停生态等离线功能只认本地
vipdoc/{sh,sz}/lday/*.day 文件，要求机器上装有通达信客户端。
但行情协议本身就能给到同样的日线（实测每只 800 根、耗时 30-50ms），
所以没有客户端不等于没有数据：这个模块把「协议取数」翻译成「.day 落盘」，
让离线链路在没有通达信客户端的环境里也能跑起来。

做法
----
1. 用证券列表命令枚举沪深 A 股代码（与列表接口同一口径）；
2. 对每只取 800 根日线（足够覆盖 60 日强度计算 + 上市天数过滤）；
3. 按 .day 二进制格式（32 字节/条）写入 <vipdoc>/<ex>/lday/<ex><code>.day。

幂等与增量：已存在的文件默认跳过（force=True 强制重写）；写入走
「临时文件 + replace」，中途中断不会留下半截文件。
"""

from __future__ import annotations

import logging
import struct
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Any

from ..models.enums import KlineCategory, Market

logger = logging.getLogger(__name__)

#: .day 单条记录格式：日期(YYYYMMDD)、开高低收（整数分）、成交额（float32 元）、
#: 成交量（整数股）、保留位。与 offline/daily_bar 的 _DAILY_FMT 保持一致。
_DAILY_FMT = struct.Struct("<IIIIIfII")

#: A 股日线价格以「分」为单位存储。
_PRICE_COEFF = 0.01

#: 交易所目录名 ↔ Market 枚举。
_EXCHANGES = {"sh": Market.SH, "sz": Market.SZ}

#: A 股代码前缀（沪 60/68、深 00/30），与 client._is_a_share_code 同口径。
_A_PREFIX = {"sh": ("60", "68"), "sz": ("00", "30")}


def _day_path(vipdoc: Path, exchange: str, code: str) -> Path:
    return vipdoc / exchange / "lday" / f"{exchange}{code}.day"


def _bar_to_record(row: Any) -> bytes:
    """把协议返回的一根日线转成 .day 记录（价格取整到分）。"""
    date = row["date"]
    date_int = int(date.year) * 10000 + int(date.month) * 100 + int(date.day)
    op = int(round(float(row["open"]) / _PRICE_COEFF))
    hi = int(round(float(row["high"]) / _PRICE_COEFF))
    lo = int(round(float(row["low"]) / _PRICE_COEFF))
    cl = int(round(float(row["close"]) / _PRICE_COEFF))
    amount = float(row.get("amount") or 0.0)
    vol = int(round(float(row.get("vol") or 0.0)))
    return _DAILY_FMT.pack(date_int, op, hi, lo, cl, amount, vol, 0)


def write_day_file(path: Path, frames: list[Any]) -> int:
    """把一组日线帧写成 .day 文件，返回写入的记录条数。

    先写同目录临时文件再 replace，任何一步失败都不会留下半截的正式文件。
    """
    if not frames:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".day.tmp")
    try:
        with open(tmp, "wb") as fh:
            for row in frames:
                fh.write(_bar_to_record(row))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return len(frames)


def _enumerate_symbols(markets: tuple[str, ...], max_symbols: int) -> list[tuple[str, str]]:
    """枚举沪深 A 股代码（走证券列表命令，与列表接口同口径）。"""
    from ..client import TdxClient, _list_page_sync

    symbols: list[tuple[str, str]] = []
    probe = TdxClient()
    probe.connect()
    try:
        for ex in markets:
            mk = _EXCHANGES[ex]
            total = probe.get_security_count(mk)
            prefixes = _A_PREFIX[ex]
            for start in range(0, total, 1000):
                try:
                    page = _list_page_sync(mk, start)
                except Exception:
                    continue
                symbols.extend((ex, s.code) for s in page if s.code.startswith(prefixes))
    finally:
        probe.close()
    return symbols[:max_symbols] if max_symbols else symbols


def seed_vipdoc(
    vipdoc: str | Path,
    *,
    markets: tuple[str, ...] = ("sh", "sz"),
    count: int = 800,
    workers: int = 8,
    force: bool = False,
    max_symbols: int = 0,
    progress: Any = None,
) -> dict[str, Any]:
    """把协议日线落盘成 vipdoc 目录；返回统计信息。

    Args:
        vipdoc: 目标 vipdoc 目录（不存在会自动创建）。
        markets: 要落盘的交易所（sh / sz）。
        count: 每只取多少根日线（<=800，60 日强度计算留足余量）。
        workers: 并发取数的线程数。
        force: 已存在的 .day 是否强制重写（默认跳过，支持增量）。
        max_symbols: 最多处理多少只（0=不限，试跑用）。
        progress: 回调 (done, total, code)。

    Returns:
        统计字典：written / skipped / failed / seconds / vipdoc。
    """
    from ..client import TdxClient

    root = Path(vipdoc)
    root.mkdir(parents=True, exist_ok=True)

    symbols = _enumerate_symbols(markets, max_symbols)
    todo = [
        (ex, code) for ex, code in symbols if force or not _day_path(root, ex, code).is_file()
    ]
    stats: dict[str, Any] = {
        "written": 0,
        "skipped": len(symbols) - len(todo),
        "failed": 0,
        "seconds": 0.0,
        "vipdoc": str(root),
    }
    started = time.time()
    if not todo:
        stats["seconds"] = 0.0
        return stats

    def _worker(item: tuple[str, str]) -> int:
        # 每个工作线程各自建连接：协议是单连接请求-应答，共享会互相阻塞
        ex, code = item
        c = TdxClient()
        c.connect()
        try:
            df = c.get_security_bars(_EXCHANGES[ex], code, KlineCategory.DAY, 0, min(count, 800))
            rows = [df.iloc[i] for i in range(len(df))]
            return write_day_file(_day_path(root, ex, code), rows)
        finally:
            try:
                c.close()
            except Exception:
                pass

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_worker, item): item for item in todo}
        done = 0
        for fut in as_completed(futures):
            ex, code = futures[fut]
            done += 1
            try:
                n = fut.result()
                stats["written"] += 1 if n else 0
                stats["failed"] += 0 if n else 1
            except Exception:
                stats["failed"] += 1
            if progress:
                progress(done, len(todo), f"{ex}{code}")

    stats["seconds"] = round(time.time() - started, 1)
    return stats



def _last_bar_date(path: Path) -> int | None:
    """读 .day 最后一根 bar 的日期（YYYYMMDD）；文件缺失/为空/损坏返回 None。"""
    try:
        if not path.is_file():
            return None
        size = path.stat().st_size
        if size < _DAILY_FMT.size:
            return None
        with open(path, "rb") as fh:
            # 只读最后一条记录，3000+ 根也不必整文件解析
            fh.seek(size - _DAILY_FMT.size)
            raw = fh.read(_DAILY_FMT.size)
        date_int = _DAILY_FMT.unpack(raw)[0]
        return int(date_int)
    except Exception:  # noqa: BLE001 — 读不懂就当作需要刷新
        return None


#: 交易日历进程内缓存：(读取日期, 日期列表)。一个自然日只取一次。
_CALENDAR_CACHE: dict[str, Any] = {}

#: 本地 vipdoc 目录（优先级：显式设置）。设置后日历优先读本地指数 .day。
_CALENDAR_LOCAL_DIR: dict[str, str | None] = {"vipdoc": None}

#: 交易日历源：上证指数日线（个股会因停牌缺日期，指数不会）。
_CALENDAR_MARKET = "sh"
_CALENDAR_CODE = "000001"


def _fetch_trading_calendar(limit_days: int = 30) -> list[Any]:
    """取最近若干个交易日的日期列表（上证指数日线日期列）。

    为什么用上证指数当日历：个股停牌/退市会缺日期，指数每个交易日必有 bar，
    这是本仓库既有的约定（见 web/routers/watchlist.py 的 _trade_calendar）。
    取不到（网络失败）时返回空列表，由调用方回退到「周末规则」。
    """
    from datetime import date

    from ..client import TdxClient
    from ..models.enums import KlineCategory, Market

    key = f"{_CALENDAR_MARKET}{_CALENDAR_CODE}:{date.today().isoformat()}"
    cached = _CALENDAR_CACHE.get(key)
    if cached is not None and len(cached) >= limit_days:
        return cached[:limit_days]

    # 上游偶发「单帧错乱」（如日期解析成 5354-44-01）：拿到明显不合法的序列
    # 必须重试，否则会把早就过期的日期当成"最新交易日"，比不做判断更糟。
    import time as _time

    from datetime import date as _date

    def _from_local() -> list[Any]:
        """优先读本地已落盘的上证指数 .day（零网络，且天然与库内数据同口径）。"""
        base = _CALENDAR_LOCAL_DIR.get("vipdoc")
        if not base:
            return []
        path = Path(base) / "sh" / "lday" / f"sh{_CALENDAR_CODE}.day"
        try:
            from .daily_bar import read_daily_bars

            bars = read_daily_bars(path)
            out = [date(b.year, b.month, b.day) for b in bars[-max(limit_days, 60):]]
            return out
        except Exception:  # noqa: BLE001 — 本地文件缺失/损坏则走网络
            return []

    def _fetch_once() -> list[Any]:
        c = TdxClient()
        c.connect()
        try:
            # 指数必须走 get_index_bars：用个股接口 get_security_bars 取 000001
            # 会拿到错乱的日期序列（实测解析成 5354-44-01 一类非法值）。
            df = c.get_index_bars(
                Market.SH, _CALENDAR_CODE, KlineCategory.DAY, 0, max(limit_days, 60)
            )
            return [df.iloc[i]["date"] for i in range(len(df))]
        finally:
            c.close()

    def _sane(rows: list[Any]) -> bool:
        """序列合理性：条数够、全部是近 5 年内的合法日期、且逐日递增。"""
        if len(rows) < 5:
            return False
        lower = _date.today().replace(year=_date.today().year - 5)
        last = None
        for d in rows:
            dd = d.date() if hasattr(d, "date") else d
            if not isinstance(dd, _date) or not (lower <= dd <= _date.today().replace(year=_date.today().year + 1)):
                return False
            if last is not None and dd <= last:
                return False
            last = dd
        return True

    rows = _from_local()
    if _sane(rows):
        dates = sorted(rows, key=lambda x: (x.year, x.month, x.day))[-limit_days:]
        _CALENDAR_CACHE[key] = dates
        return dates

    for attempt in range(3):
        try:
            rows = _fetch_once()
        except Exception:  # noqa: BLE001 — 单次失败继续重试
            rows = []
        if _sane(rows):
            break
        if attempt < 2:
            _time.sleep(0.6 * (attempt + 1))
    else:
        # 三次都不可信 → 宁可返回空（调用方回退到周末规则），也不返回脏数据
        logger.warning("交易日历取数异常（三次均不可信），本轮回退到周末近似规则")
        return []

    if not rows:
        return []
    # 取数顺序是升序（旧→新），这里保留升序便于「<=今天」判定
    dates = sorted(rows, key=lambda x: (x.year, x.month, x.day))[-limit_days:]
    _CALENDAR_CACHE[key] = dates
    return dates


def _expected_trade_date(*, use_calendar: bool = True) -> int:
    """当前应达到的最新交易日（YYYYMMDD）。

    判定优先级：
    1. **真实交易日历**（上证指数日线日期列）——能正确跳过元旦/春节等法定节假日；
    2. 日历取不到时回退到「周末 + 15:30 收盘」的近似规则（至少不盘中空转）。

    通达信日线在收盘后才落定：已过 15:30 的交易日才算当天数据可用，
    否则取日历里前一个交易日。

    Returns:
        形如 20261208 的整数日期。
    """
    from datetime import datetime, time, timedelta

    from ..config import _SHANGHAI_TZ  # noqa: PLC2701 — 与项目其它模块同一口径

    now = datetime.now(_SHANGHAI_TZ)
    today = now.date()
    closed = now.time() >= time(15, 30)

    if use_calendar:
        cal = _fetch_trading_calendar()
        if cal:
            # 只考虑 <= 今天的交易日；今天是否算「已落定」看是否收盘。
            # 日历里混入非法元素（上游单帧错乱留下的脏值）时按「不可用」跳过，
            # 绝不让比较运算抛 TypeError 打断整个刷新轮次。
            usable: list[Any] = []
            for d in cal:
                try:
                    dd = d.date() if hasattr(d, "date") else d
                    if not isinstance(dd, date):
                        continue
                    if dd <= today and (closed or dd < today):
                        usable.append(dd)
                except Exception:  # noqa: BLE001 — 单个脏值不影响其余日期
                    continue
            if usable:
                d = usable[-1]
                return int(d.year * 10000 + d.month * 100 + d.day)

    # 回退：周末近似规则
    d = today
    if not (closed and today.weekday() < 5):
        d = d - timedelta(days=1)
    while d.weekday() >= 5:
        d = d - timedelta(days=1)
    return int(d.year * 10000 + d.month * 100 + d.day)


def refresh_vipdoc(
    vipdoc: str | Path,
    *,
    markets: tuple[str, ...] = ("sh", "sz"),
    count: int = 800,
    workers: int = 8,
    max_symbols: int = 0,
    progress: Any = None,
) -> dict[str, Any]:
    """增量刷新：只重取「最后一根 bar 落后于当前交易日」的文件。

    与 seed_vipdoc 的区别是判定口径——seed 只看「文件是否存在」，
    refresh 看「文件里的最新日期是否已到当前交易日」：昨天的文件今天仍需刷新。
    已是最新的文件直接跳过，因此日常刷新只需几十秒而不是全量 5 分钟。

    Returns:
        统计字典：refreshed / up_to_date / failed / seconds / expected_date / vipdoc
    """
    from ..client import TdxClient

    root = Path(vipdoc)
    if not root.exists():
        stats: dict[str, Any] = {
            "refreshed": 0,
            "up_to_date": 0,
            "failed": 0,
            "seconds": 0.0,
            "expected_date": _expected_trade_date(),
            "vipdoc": str(root),
            "error": "vipdoc 目录不存在，请先跑 seed-vipdoc",
        }
        return stats

    # 让日历优先读「本库自己的」上证指数 .day：与库内数据同口径，且零网络开销
    _CALENDAR_LOCAL_DIR["vipdoc"] = str(root)
    expected = _expected_trade_date()
    symbols = _enumerate_symbols(tuple(markets), max_symbols)

    # 区分两种「需要动手」：文件从未生成（missing）与文件落后（stale）。
    # 分开计数才能让运维一眼看出「是没跑过播种」还是「跑过但没更新」。
    missing: list[tuple[str, str]] = []
    stale: list[tuple[str, str]] = []
    for ex, code in symbols:
        last = _last_bar_date(_day_path(root, ex, code))
        if last is None:
            missing.append((ex, code))
        elif last < expected:
            stale.append((ex, code))
    todo = missing + stale

    stats = {
        "refreshed": 0,
        "up_to_date": len(symbols) - len(todo),
        "missing": len(missing),
        "stale": len(stale),
        "failed": 0,
        "seconds": 0.0,
        "expected_date": expected,
        "vipdoc": str(root),
        "error": None,
        "failures": [],
    }
    started = time.time()
    if not todo:
        stats["seconds"] = 0.0
        return stats

    def _worker(item: tuple[str, str]) -> int:
        ex, code = item
        c = TdxClient()
        c.connect()
        try:
            df = c.get_security_bars(_EXCHANGES[ex], code, KlineCategory.DAY, 0, min(count, 800))
            rows = [df.iloc[i] for i in range(len(df))]
            return write_day_file(_day_path(root, ex, code), rows)
        finally:
            try:
                c.close()
            except Exception:
                pass

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_worker, item): item for item in todo}
        done = 0
        for fut in as_completed(futures):
            ex, code = futures[fut]
            done += 1
            try:
                n = fut.result()
                stats["refreshed"] += 1 if n else 0
                if not n:
                    stats["failed"] += 1
                    # 失败原因不能吞：运维需要知道是「新品无数据」还是「取数故障」
                    if len(stats["failures"]) < 20:
                        stats["failures"].append({"code": f"{ex}{code}", "reason": "无数据返回"})
            except Exception as exc:  # noqa: BLE001 — 单只失败不打断整轮
                stats["failed"] += 1
                if len(stats["failures"]) < 20:
                    stats["failures"].append({"code": f"{ex}{code}", "reason": str(exc)[:80]})
            if progress:
                progress(done, len(stale), f"{ex}{code}")

    stats["seconds"] = round(time.time() - started, 1)
    return stats

