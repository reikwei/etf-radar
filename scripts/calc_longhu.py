"""龙虎榜（机构与游资观察）指标计算纯函数（无 IO，便于单元测试）。

数据来源：同花顺 `/api/a-share/special-data/dragon-tiger-list`（board_type = all / org / hot_money）。
口径约定：
- 金额保留原始「元」，比例/涨跌幅保留「小数」（与示例展示逻辑一致，避免精度与符号丢失）；
- 同一标的可能同时出现当日榜(1)/3日榜(3)/10日榜(10)：按 ticker 去重，保留 range_days 最小的一条；
- `thscode` 可能为 null（真实数据里混有可转债，如 113712）：去重键优先 ticker。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

try:  # 允许作为脚本或包导入
    import etf_universe as U
except ImportError:  # pragma: no cover
    from . import etf_universe as U  # type: ignore[no-redef]


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result:  # NaN
        return None
    return result


def _int_or_none(value: Any) -> Optional[int]:
    result = _to_float(value)
    return int(result) if result is not None else None


def _round(value: Optional[float], digits: int) -> Optional[float]:
    return None if value is None else round(value, digits)


def to_yi(value: Optional[float]) -> float:
    """元 -> 亿元（仅用于日志/提示）。"""
    return round((value or 0.0) / 1e8, 2)


def stock_key(item: Dict[str, Any]) -> str:
    """去重键：优先 6 位 ticker（thscode 可能为 null），兜底 thscode。"""
    ticker = str(item.get("ticker") or "").strip()
    if ticker:
        return ticker
    return str(item.get("thscode") or "").strip()


def _range_days(item: Dict[str, Any]) -> int:
    value = _int_or_none(item.get("range_days"))
    return value if value is not None else 0


def dedupe_stocks(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按 ticker 去重：同一标的多条记录保留 range_days 最小（1 > 3 > 10）的一条。

    保留首次出现的顺序；无 ticker 且无 thscode 的记录丢弃。
    """
    picked: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for item in items or []:
        key = stock_key(item)
        if not key:
            continue
        current = picked.get(key)
        if current is None:
            picked[key] = item
            order.append(key)
        elif _range_days(item) and _range_days(item) < _range_days(current):
            picked[key] = item
    return [picked[key] for key in order]


def normalize_concepts(raw: Any) -> List[str]:
    result: List[str] = []
    for concept in raw or []:
        if isinstance(concept, dict):
            name = concept.get("name")
            if name and str(name) not in result:
                result.append(str(name))
        elif isinstance(concept, str) and concept and concept not in result:
            result.append(concept)
    return result


def normalize_stock(item: Dict[str, Any]) -> Dict[str, Any]:
    """统一为 camelCase 字段；缺失/null 一律保留 None（前端显示“—”）。"""
    return {
        "thscode": item.get("thscode"),
        "ticker": item.get("ticker"),
        "name": item.get("name") or item.get("ticker") or "—",
        "change": _round(_to_float(item.get("change")), 6),
        "netValue": _round(_to_float(item.get("net_value")), 4),
        "netRate": _round(_to_float(item.get("net_rate")), 8),
        "buyValue": _round(_to_float(item.get("buy_value")), 4),
        "sellValue": _round(_to_float(item.get("sell_value")), 4),
        "amount": _round(_to_float(item.get("amount")), 4),
        "orgNetValue": _round(_to_float(item.get("org_net_value")), 4),
        "orgNetRate": _round(_to_float(item.get("org_net_rate")), 8),
        "orgBuyNum": _int_or_none(item.get("org_buy_num")),
        "orgSellNum": _int_or_none(item.get("org_sell_num")),
        "hotMoneyNetValue": _round(_to_float(item.get("hot_money_net_value")), 4),
        "hotMoneyNetRate": _round(_to_float(item.get("hot_money_net_rate")), 8),
        "hotMoneyItemNetValue": _round(_to_float(item.get("hot_money_item_net_value")), 4),
        "hotMoneyItemNetRate": _round(_to_float(item.get("hot_money_item_net_rate")), 8),
        "hotRank": _int_or_none(item.get("hot_rank")),
        "rangeDays": _int_or_none(item.get("range_days")),
        "limitReason": item.get("limit_reason") or None,
        "concepts": normalize_concepts(item.get("concept_list")),
    }


# ---------------------------------------------------------------------------
# 游资榜（hot_money）：接口的 stock_items 为空，用各席位 rows 按标的聚合
# ---------------------------------------------------------------------------
def build_hot_money_stocks(hot_items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把 hot_money_items[].rows 按标的聚合为“游资榜”股票列表。

    - 同一席位内同一标的若有多条 range_days 记录，先按 dedupe 规则保留最小 range_days；
    - 跨席位：基础字段（net_value/buy_value/change...）取首次出现的值（同一标的口径一致），
      `hotMoneyItemNetValue` 累加各席位在该标的的净买入；`seats` 记录涉及席位名（按出现顺序去重）。
    - 结果按 hotMoneyItemNetValue 降序。
    """
    merged: Dict[str, Dict[str, Any]] = {}
    seat_map: Dict[str, List[str]] = {}
    order: List[str] = []
    for seat in hot_items or []:
        seat_name = str(seat.get("name") or "").strip()
        for row in dedupe_stocks(seat.get("rows") or []):
            key = stock_key(row)
            if not key:
                continue
            if key not in merged:
                item = normalize_stock(row)
                item["hotMoneyItemNetValue"] = 0.0
                merged[key] = item
                seat_map[key] = []
                order.append(key)
            item_net = _to_float(row.get("hot_money_item_net_value")) or 0.0
            merged[key]["hotMoneyItemNetValue"] = (merged[key]["hotMoneyItemNetValue"] or 0.0) + item_net
            if seat_name and seat_name not in seat_map[key]:
                seat_map[key].append(seat_name)

    result: List[Dict[str, Any]] = []
    for key in order:
        item = merged[key]
        item["hotMoneyItemNetValue"] = round(item["hotMoneyItemNetValue"] or 0.0, 4)
        item["seats"] = seat_map[key]
        result.append(item)
    result.sort(key=lambda s: s.get("hotMoneyItemNetValue") or 0.0, reverse=True)
    return result


def normalize_seat(seat: Dict[str, Any]) -> Dict[str, Any]:
    """单个游资席位：rows 先去重再归一化，按该席位在该股的净买入降序。"""
    rows = [normalize_stock(row) for row in dedupe_stocks(seat.get("rows") or [])]
    rows.sort(key=lambda s: s.get("hotMoneyItemNetValue") or 0.0, reverse=True)
    return {
        "name": seat.get("name") or "—",
        "buying": _round(_to_float(seat.get("buying")), 4) or 0.0,
        "stockCount": len(rows),
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# 榜单组装与汇总
# ---------------------------------------------------------------------------
def build_boards(
    all_items: Sequence[Dict[str, Any]],
    org_items: Sequence[Dict[str, Any]],
    hot_items: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """组装 全部榜 / 机构榜 / 游资榜（均已完成去重与归一化）。"""
    all_stocks = [normalize_stock(item) for item in dedupe_stocks(all_items)]
    all_stocks.sort(key=lambda s: s.get("netValue") or 0.0, reverse=True)

    org_stocks = [normalize_stock(item) for item in dedupe_stocks(org_items)]
    org_stocks.sort(key=lambda s: s.get("orgNetValue") or 0.0, reverse=True)

    hot_stocks = build_hot_money_stocks(hot_items)
    seats = [normalize_seat(seat) for seat in hot_items or []]
    seats.sort(key=lambda s: s.get("buying") or 0.0, reverse=True)

    return {
        "all": {
            "count": len(all_items or []),
            "stockCount": len(all_stocks),
            "stocks": all_stocks,
        },
        "org": {
            "count": len(org_items or []),
            "stockCount": len(org_stocks),
            "stocks": org_stocks,
        },
        "hotMoney": {
            "count": len(hot_items or []),
            "stockCount": len(hot_stocks),
            "stocks": hot_stocks,
            "seats": seats,
        },
    }


def build_summary(boards: Dict[str, Any]) -> Dict[str, Any]:
    """4 个指标卡口径（示例页同款）：

    - 上榜股票：全部榜去重标的数（含可转债，与接口 stock_count 一致）
    - 全榜净额：全部榜去重标的 net_value 之和（= 买入额 − 卖出额）
    - 机构净额：全部榜去重标的 org_net_value 之和（缺失按 0）
    - 活跃游资买入：hot_money 席位中 buying 最大者；席位标签数 = 席位数
    """
    all_stocks = boards.get("all", {}).get("stocks") or []
    all_seats = boards.get("hotMoney", {}).get("seats") or []

    total_net = sum(s.get("netValue") or 0.0 for s in all_stocks)
    total_buy = sum(s.get("buyValue") or 0.0 for s in all_stocks)
    total_sell = sum(s.get("sellValue") or 0.0 for s in all_stocks)
    org_net = sum(
        s.get("orgNetValue") or 0.0 for s in all_stocks if s.get("orgNetValue") is not None
    )
    hot_net = sum(
        s.get("hotMoneyNetValue") or 0.0
        for s in all_stocks
        if s.get("hotMoneyNetValue") is not None
    )
    active = all_seats[0] if all_seats else None
    return {
        "stockCount": len(all_stocks),
        "totalNet": _round(total_net, 2),
        "totalBuy": _round(total_buy, 2),
        "totalSell": _round(total_sell, 2),
        "orgNet": _round(org_net, 2),
        "hotMoneyNet": _round(hot_net, 2),
        "seatCount": len(all_seats),
        "orgStockCount": boards.get("org", {}).get("stockCount", 0),
        "hotStockCount": boards.get("hotMoney", {}).get("stockCount", 0),
        "activeSeat": (
            {
                "name": active.get("name"),
                "buying": active.get("buying"),
                "stockCount": active.get("stockCount"),
            }
            if active
            else None
        ),
    }


def evaluate_readiness(
    all_stock_count: int,
    trade_date: str,
    now_date: str,
    hour: int,
) -> tuple[bool, str]:
    """判断本次抓取结果是否可写入 longhu.json（避免 16:00 半成品覆盖旧快照）。

    - 无有效标的 → 拒绝；
    - 历史交易日（回补）→ 接受；
    - 当天 19:00 及以后（最终轮）→ 接受；
    - 当天 16:00~19:00 早轮：全部榜去重标的数需 >= LONGHU_EARLY_MIN_STOCK_COUNT。
    """
    if all_stock_count <= 0:
        return False, "全部榜无有效数据"
    if trade_date != now_date:
        return True, "ok"
    if hour >= U.LONGHU_FINAL_RUN_HOUR:
        return True, "ok"
    if all_stock_count < U.LONGHU_EARLY_MIN_STOCK_COUNT:
        return (
            False,
            f"数据可能尚未发布完整（全部榜 {all_stock_count} 只 < {U.LONGHU_EARLY_MIN_STOCK_COUNT}），保留旧快照等待后续轮次",
        )
    return True, "ok"
