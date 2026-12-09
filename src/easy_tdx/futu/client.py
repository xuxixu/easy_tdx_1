"""富途桌面端 HTTP WebAPI 的最小行情客户端（标准库 urllib 实现）。

富途桌面端在「设置 → 外部接口」开启 HTTP 后，会在本机
``http://127.0.0.1:22222`` 提供 REST 短连接：所有接口统一 POST，
响应信封为 ``{ret_type, ret_msg, err_code, s2c}``。AppKey 校验启用时
带 ``Authorization: Bearer <AppKey>``，没有签名、没有时间戳/随机数。

只覆盖港美股取数需要的四个行情接口：

* ``/api/history-kline``  历史 K 线（无需订阅）
* ``/api/security-snapshot`` 批量快照（无需订阅）
* ``/api/get-rt``         当日分时（需订阅 SubType=5）
* ``/api/get-ticker``     当日逐笔（需订阅 SubType=4）
* ``/api/get-sub-info``   订阅额度 / 连接自检

与项目里其它外部数据源保持一致：同步实现，由调用方丢线程池执行
（见 easy_tdx.web.market_gateway 的 _run_blocking）。
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

__all__ = ["DEFAULT_BASE_URL", "FutuApiError", "FutuClient"]

#: 桌面端 HTTP WebAPI 的默认入口。
DEFAULT_BASE_URL = "http://127.0.0.1:22222"

#: 默认请求超时（秒）。本机短连接通常毫秒级，留足余量但不让请求挂死。
DEFAULT_TIMEOUT = 15.0

#: 快照接口单次标的数量上限（富途限制 400）。
_MAX_QUOTE_BATCH = 400

#: 富途市场码；与通达信的 0/1/2 不同。
_MARKET_CODES = {
    "HK": 1,
    "US": 11,
    "SH": 21,
    "SZ": 22,
    "BJ": 23,
}

#: 分时 / 逐笔订阅类型（Qot_Common.SubType）。
_SUB_RT = 5
_SUB_TICKER = 4

#: 只允许本机入口，防止把 Bearer AppKey 发往外部地址。
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _validate_base_url(base_url: str) -> str:
    """校验并归一化桌面端地址，只接受本机 http 入口。"""
    parsed = urlsplit(base_url.strip())
    if (
        parsed.scheme != "http"
        or parsed.hostname not in _LOOPBACK_HOSTS
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise FutuApiError("富途桌面端地址必须是本机 http://127.0.0.1:<端口>")
    return base_url.strip().rstrip("/")


class FutuApiError(Exception):
    """富途接口返回的业务/协议错误。

    Attributes:
        code: 富途 err_code；网络层错误为 None。
        message: 富途返回的 ret_msg 或异常摘要。
        status: HTTP 状态码（网络未成型时为 None）。
        trace_id: 富途返回的 trace_id（桌面端通常没有），便于定位。
    """

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        status: int | None = None,
        trace_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.trace_id = trace_id

    def __str__(self) -> str:
        parts = [super().__str__()]
        if self.code is not None:
            parts.append(f"code={self.code}")
        if self.status is not None:
            parts.append(f"http={self.status}")
        if self.trace_id:
            parts.append(f"trace_id={self.trace_id}")
        return " ".join(parts)


def parse_symbol(symbol: str) -> dict[str, Any]:
    """把 ``HK.00700`` / ``US.AAPL`` 转成桌面端 ``{market, code}``。"""
    token, _, code = symbol.strip().partition(".")
    market = _MARKET_CODES.get(token.upper())
    if market is None or not code:
        raise FutuApiError(f"无法识别的富途标的: {symbol}")
    return {"market": market, "code": code}


class FutuClient:
    """富途桌面端行情客户端。

    Args:
        app_key: 桌面端「外部接口」配置的 AppKey；未启用校验时留空。
        base_url: 桌面端 HTTP 入口，测试时可换成假服务器。
        timeout: 单次请求超时（秒）。
    """

    def __init__(
        self,
        app_key: str = "",
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self._app_key = app_key.strip()
        self._base_url = _validate_base_url(base_url)
        self._timeout = timeout
        self._subscribed: set[tuple[str, int]] = set()
        self._sub_lock = threading.Lock()

    @property
    def base_url(self) -> str:
        return self._base_url

    # ------------------------------------------------------------------ #
    # 底层请求
    # ------------------------------------------------------------------ #

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """POST 一次并返回 ``s2c``；业务错误转 :class:`FutuApiError`。"""
        raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self._app_key:
            headers["Authorization"] = f"Bearer {self._app_key}"
        req = urllib.request.Request(
            f"{self._base_url}{path}", data=raw, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                payload = resp.read()
                status = resp.status
        except urllib.error.HTTPError as exc:
            raise self._error_from_body(exc.read(), status=exc.code) from exc
        except urllib.error.URLError as exc:
            raise FutuApiError(f"富途桌面端接口网络错误: {exc.reason}") from exc
        except TimeoutError as exc:
            raise FutuApiError(f"富途桌面端接口超时（{self._timeout}s）") from exc
        return self._parse_payload(payload, status)

    @staticmethod
    def _error_from_body(detail: bytes, *, status: int) -> FutuApiError:
        """把错误响应（可能是 JSON 信封，也可能只是 HTTP 错误）转成异常。"""
        text = detail.decode("utf-8", "replace") if detail else ""
        code: int | None = None
        message = text or f"HTTP {status}"
        trace_id: str | None = None
        try:
            parsed = json.loads(text)
        except ValueError, TypeError:
            parsed = None
        if isinstance(parsed, dict):
            raw_code = parsed.get("err_code", parsed.get("errCode", parsed.get("code")))
            if isinstance(raw_code, int):
                code = raw_code
            message = str(
                parsed.get("ret_msg") or parsed.get("retMsg") or parsed.get("message") or message
            )
            tid = parsed.get("trace_id") or parsed.get("traceId")
            trace_id = tid if isinstance(tid, str) else None
        return FutuApiError(message, code=code, status=status, trace_id=trace_id)

    @staticmethod
    def _parse_payload(payload: bytes, status: int) -> dict[str, Any]:
        """解析成功响应并校验 ``ret_type`` / ``err_code``。"""
        text = payload.decode("utf-8", "replace")
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise FutuApiError(f"富途接口返回非 JSON: {text[:200]}", status=status) from exc
        if not isinstance(parsed, dict):
            raise FutuApiError("富途接口返回结构异常（期望对象）", status=status)
        ret_type = parsed.get("ret_type", 0)
        err_code = parsed.get("err_code", 0)
        if ret_type not in (0, None) or err_code not in (0, None):
            raise FutuApiError(
                str(parsed.get("ret_msg") or "富途接口业务错误"),
                code=err_code if isinstance(err_code, int) else None,
                status=status,
            )
        data = parsed.get("s2c")
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------------ #
    # 行情接口
    # ------------------------------------------------------------------ #

    def health_check(self) -> dict[str, Any]:
        """连接与鉴权自检：查询订阅额度，不消耗行情额度。"""
        return self._post("/api/get-sub-info", {})

    def history_kline(
        self,
        symbol: str,
        *,
        ktype: int = 2,
        begin: str = "",
        end: str = "",
        num: int = 370,
        autype: int = 1,
        next_req_key: str = "",
    ) -> dict[str, Any]:
        """取历史 K 线，返回含 ``kl_list`` / ``next_req_key`` 的 ``s2c``。

        Args:
            symbol: 富途标的，如 ``US.AAPL`` / ``HK.00700``。
            ktype: 桌面端 KLType；1=1 分钟、2=日（默认）、3=周、4=月、5=年、
                6/7/8/9=5/15/30/60 分钟、10=3 分钟、11=季、12/13/14/15=10/120/180/240 分钟。
            begin: 起始日期 ``YYYY-MM-DD``（含）。
            end: 截止日期 ``YYYY-MM-DD``（含）。
            num: 单页根数，1~1000（默认 370）。
            autype: 0=不复权 / 1=前复权（默认）/ 2=后复权。
            next_req_key: 上一页返回的 ``next_req_key``，原样带回。
        """
        body: dict[str, Any] = {
            "symbol": symbol,
            "kl_type": int(ktype),
            "rehab_type": int(autype),
            "begin_time": begin,
            "end_time": end,
            "max_ack_kl_num": min(max(int(num), 1), 1000),
        }
        if next_req_key:
            body["next_req_key"] = next_req_key
        return self._post("/api/history-kline", body)

    def stock_quote(self, codes: list[str]) -> list[dict[str, Any]]:
        """批量快照，返回 ``snapshot_list``（无需订阅）。"""
        unique = list(dict.fromkeys(codes))
        out: list[dict[str, Any]] = []
        for i in range(0, len(unique), _MAX_QUOTE_BATCH):
            chunk = unique[i : i + _MAX_QUOTE_BATCH]
            data = self._post("/api/security-snapshot", {"symbol": chunk})
            rows = data.get("snapshot_list")
            if isinstance(rows, list):
                out.extend(row for row in rows if isinstance(row, dict))
        return out

    def rt_data(self, symbol: str) -> list[dict[str, Any]]:
        """取当日分时，返回平铺的 ``rt_list``（自动订阅 SubType=5）。"""
        data = self._call_subscribed(
            "/api/get-rt", {"security": parse_symbol(symbol)}, symbol=symbol, sub_type=_SUB_RT
        )
        rows = data.get("rt_list")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    def rt_ticker(self, symbol: str, num: int = 500) -> dict[str, Any]:
        """取当日逐笔，返回含 ``ticker_list`` 的 ``s2c``（自动订阅 SubType=4）。"""
        return self._call_subscribed(
            "/api/get-ticker",
            {
                "security": parse_symbol(symbol),
                "max_ret_num": min(max(int(num), 1), 1000),
            },
            symbol=symbol,
            sub_type=_SUB_TICKER,
        )

    def _call_subscribed(
        self,
        path: str,
        body: dict[str, Any],
        *,
        symbol: str,
        sub_type: int,
    ) -> dict[str, Any]:
        """订阅后调用；桌面端重启丢了订阅（-1002）时补订阅再试一次。"""
        self._ensure_subscribed(symbol, sub_type)
        try:
            return self._post(path, body)
        except FutuApiError as exc:
            if exc.code != -1002:
                raise
        self._ensure_subscribed(symbol, sub_type, force=True)
        return self._post(path, body)

    def _ensure_subscribed(self, symbol: str, sub_type: int, *, force: bool = False) -> None:
        """同一标的/类型只订阅一次；订阅额度不足时由调用方回落 TDX。"""
        key = (symbol, sub_type)
        with self._sub_lock:
            if key in self._subscribed and not force:
                return
            self._post(
                "/api/subscribe",
                {
                    "security_list": [parse_symbol(symbol)],
                    "sub_type_list": [sub_type],
                    "is_sub_or_un_sub": True,
                },
            )
            self._subscribed.add(key)
