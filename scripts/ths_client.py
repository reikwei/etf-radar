"""同花顺金融数据 API（fuyao.aicubes.cn）轻量客户端。

- 统一响应信封：{"code": 0, "message": "success", "data": {...}}
- 请求头认证：X-api-key
- 限流：HTTP 429 或信封 code=4001，message 为 rate_limited / daily_limited
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence

import requests

try:  # 允许既作为脚本（scripts/ 在 sys.path）也作为包导入
    from etf_universe import API_BASE_URL
except ImportError:  # pragma: no cover
    from .etf_universe import API_BASE_URL


class ThsApiError(RuntimeError):
    """业务错误（信封 code != 0）或网络/协议错误。"""

    def __init__(self, code: int, message: str, request_id: Optional[str] = None, path: Optional[str] = None):
        self.code = code
        self.message = message
        self.request_id = request_id
        self.path = path
        super().__init__(f"[code={code}] {message} (path={path}, request_id={request_id})")


class ThsAuthError(ThsApiError):
    """code=2001 未认证 / code=2003 权限不足。"""


class ThsRateLimitError(ThsApiError):
    """秒级限流（rate_limited）。"""


class ThsDailyLimitError(ThsApiError):
    """当日额度用尽（daily_limited），不应自动重试。"""


def chunked(items: Sequence[Any], size: int) -> List[List[Any]]:
    """按固定大小切分序列，保留原始顺序。"""
    return [list(items[i:i + size]) for i in range(0, len(items), size)]


class ThsClient:
    """同花顺开放 API 同步客户端（带超时、429 退避重试）。"""

    def __init__(
        self,
        api_key: str,
        base_url: str = API_BASE_URL,
        timeout: float = 15.0,
        max_retries: int = 3,
        backoff_base: float = 1.5,
        sleep=time.sleep,
    ) -> None:
        if not api_key:
            raise ValueError("api_key 不能为空，请在 .env 中配置 THS_API_KEY")
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._sleep = sleep
        self._session = requests.Session()
        self._session.headers.update({
            "X-api-key": self.api_key,
            "Accept": "application/json",
            "User-Agent": "etf-radar/1.0 (+https://github.com)",
        })

    # ------------------------------------------------------------------ core
    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """发起 GET 请求并返回信封中的 data 字段（dict）。"""
        url = f"{self.base_url}{path}"
        last_error: Optional[ThsApiError] = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = self._session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = ThsApiError(-1, f"网络错误: {exc}", path=path)
                if attempt >= self.max_retries:
                    raise last_error from exc
                self._sleep(self._backoff(attempt))
                continue

            payload: Optional[Dict[str, Any]] = None
            try:
                payload = resp.json()
            except ValueError:
                payload = None

            # HTTP 429：限流
            if resp.status_code == 429:
                message = str((payload or {}).get("message") or "rate_limited")
                request_id = (payload or {}).get("request_id")
                if "daily_limited" in message:
                    raise ThsDailyLimitError(4001, message, request_id, path)
                last_error = ThsRateLimitError(4001, f"HTTP 429 {message}", request_id, path)
                if attempt >= self.max_retries:
                    raise last_error
                retry_after = self._parse_retry_after(resp.headers.get("Retry-After"))
                self._sleep(retry_after if retry_after is not None else self._backoff(attempt))
                continue

            if resp.status_code >= 500 or payload is None:
                code = resp.status_code if payload is None else -1
                last_error = ThsApiError(code, f"HTTP {resp.status_code} 或响应非 JSON", path=path)
                if attempt >= self.max_retries:
                    raise last_error
                self._sleep(self._backoff(attempt))
                continue

            code = payload.get("code")
            message = str(payload.get("message", ""))
            request_id = payload.get("request_id")
            if code == 0:
                return payload.get("data") or {}

            if code == 4001:
                if "daily_limited" in message:
                    raise ThsDailyLimitError(code, message, request_id, path)
                last_error = ThsRateLimitError(code, message, request_id, path)
                if attempt >= self.max_retries:
                    raise last_error
                self._sleep(self._backoff(attempt))
                continue

            if code in (2001, 2003):
                raise ThsAuthError(code, message, request_id, path)

            raise ThsApiError(code, message, request_id, path)

        assert last_error is not None  # 理论上不可达
        raise last_error

    def _backoff(self, attempt: int) -> float:
        return min(self.backoff_base * (2 ** attempt), 10.0)

    @staticmethod
    def _parse_retry_after(value: Optional[str]) -> Optional[float]:
        if not value:
            return None
        try:
            seconds = float(value)
        except ValueError:
            return None
        return max(0.0, min(seconds, 30.0))

    # --------------------------------------------------------------- helpers
    def search_ticker(self, keyword: str, asset_type: Optional[str] = None, limit: int = 10) -> Dict[str, Any]:
        """标的检索：GET /api/meta/tickers/search"""
        params: Dict[str, Any] = {"q": keyword, "limit": limit}
        if asset_type:
            params["asset_type"] = asset_type
        return self.get("/api/meta/tickers/search", params)

    def fund_snapshot(self, thscodes: Sequence[str]) -> Dict[str, Any]:
        """场内基金行情快照：GET /api/fund/market/snapshot（单次最多 100 个）"""
        return self.get("/api/fund/market/snapshot", {"thscode": ",".join(thscodes)})

    def fund_snapshot_chunks(self, thscodes: Sequence[str], chunk_size: int = 100) -> List[Dict[str, Any]]:
        """分批调用快照接口，返回各批次 data。"""
        return [self.fund_snapshot(chunk) for chunk in chunked(thscodes, chunk_size)]

    def fund_historical_batch(self, thscodes: Sequence[str], start_ms: int, end_ms: int) -> Dict[str, Any]:
        """场内基金批量历史日线：GET /api/fund/market/historical-batch（单次最多 10 个，仅 1d）"""
        return self.get("/api/fund/market/historical-batch", {
            "thscodes": ",".join(thscodes),
            "interval": "1d",
            "start": int(start_ms),
            "end": int(end_ms),
        })

    def index_snapshot(self, thscodes: Sequence[str]) -> Dict[str, Any]:
        """指数行情快照：GET /api/a-share-index/prices/snapshot（thscodes 必填）"""
        return self.get("/api/a-share-index/prices/snapshot", {"thscodes": ",".join(thscodes)})

    def dragon_tiger_list(self, board_type: str = "all", date: Optional[str] = None) -> Dict[str, Any]:
        """龙虎榜榜单：GET /api/a-share/special-data/dragon-tiger-list

        board_type: all 全部榜 / org 机构榜 / hot_money 游资榜；
        date: yyyy-MM-dd 且必须是交易日（省略时“今天是交易日则取上一个交易日”，盘后抓当日必须显式传）。
        """
        params: Dict[str, Any] = {"board_type": board_type}
        if date:
            params["date"] = date
        return self.get("/api/a-share/special-data/dragon-tiger-list", params)

    def limit_up_pool(self, date_ms: int, page: int = 1, size: int = 200) -> Dict[str, Any]:
        """涨停股票池：GET /api/a-share/special-data/limit-up-pool（含涨停时间/开板次数/封单额/连板/涨停原因）"""
        return self.get("/api/a-share/special-data/limit-up-pool", {
            "date_ms": int(date_ms), "page": page, "size": size,
        })

    def limit_break_pool(self, date_ms: int, page: int = 1, size: int = 200) -> Dict[str, Any]:
        """炸板股票池：GET /api/a-share/special-data/limit-break-pool（含开板次数/首末封板时间/换手率）"""
        return self.get("/api/a-share/special-data/limit-break-pool", {
            "date_ms": int(date_ms), "page": page, "size": size,
        })

    def limit_down_pool(self, date_ms: int, page: int = 1, size: int = 200) -> Dict[str, Any]:
        """跌停股票池：GET /api/a-share/special-data/limit-down-pool（含首末跌停时间/换手率）"""
        return self.get("/api/a-share/special-data/limit-down-pool", {
            "date_ms": int(date_ms), "page": page, "size": size,
        })

    def limit_up_statistics(self, date_ms: int) -> Dict[str, Any]:
        """涨停强度与晋级统计：GET /api/a-share/special-data/limit-up-statistics（封板率/开板家数/连板分布）"""
        return self.get("/api/a-share/special-data/limit-up-statistics", {"date_ms": int(date_ms)})

    def limit_up_ladder(self) -> Dict[str, Any]:
        """连板天梯：GET /api/a-share/special-data/limit-up-ladder（无入参，返回近 30 个交易日连板梯队）"""
        return self.get("/api/a-share/special-data/limit-up-ladder")

    def dragon_tiger_stock_institution(
        self, thscode: str, date: Optional[str] = None, range_days: Optional[int] = None
    ) -> Dict[str, Any]:
        """个股买卖前五席位明细：GET /api/a-share/special-data/dragon-tiger-stock-institution（无单席位金额）"""
        params: Dict[str, Any] = {"thscode": thscode}
        if date:
            params["date"] = date
        if range_days:
            params["range_days"] = range_days
        return self.get("/api/a-share/special-data/dragon-tiger-stock-institution", params)

    def trading_days(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> Dict[str, Any]:
        """A 股交易日历：GET /api/a-share/calendar/trading-days（yyyyMMdd）"""
        params: Dict[str, Any] = {}
        if start_date and end_date:
            params = {"start_date": start_date, "end_date": end_date}
        return self.get("/api/a-share/calendar/trading-days", params)
