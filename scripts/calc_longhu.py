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


def is_convertible_bond(ticker: Any) -> bool:
    """可转债代码规则：沪市 11xxxx / 深市 12xxxx（如 113712 圣晖转债）；正股为 00/30/60/68 等。"""
    code = str(ticker or "").strip()
    return len(code) == 6 and code[:2] in ("11", "12")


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
        "isBond": is_convertible_bond(item.get("ticker")),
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


def build_summary(boards: Dict[str, Any], exclude_bond: bool = False) -> Dict[str, Any]:
    """4 个指标卡口径（示例页同款）：

    - 上榜股票：全部榜去重标的数（默认含可转债，与接口 stock_count 一致；exclude_bond=True 时剔除）
    - 全榜净额：全部榜去重标的 net_value 之和（= 买入额 − 卖出额）
    - 机构净额：全部榜去重标的 org_net_value 之和（缺失按 0）
    - 活跃游资买入：hot_money 席位中 buying 最大者；席位标签数 = 席位数
    exclude_bond=True 时使用 enrich_boards 预计算的 buyingExBond / stockCountExBond。
    """
    all_stocks = boards.get("all", {}).get("stocks") or []
    org_stocks = boards.get("org", {}).get("stocks") or []
    hot_stocks = boards.get("hotMoney", {}).get("stocks") or []
    all_seats = boards.get("hotMoney", {}).get("seats") or []
    if exclude_bond:
        all_stocks = [s for s in all_stocks if not s.get("isBond")]
        org_stocks = [s for s in org_stocks if not s.get("isBond")]
        hot_stocks = [s for s in hot_stocks if not s.get("isBond")]
        all_seats = [s for s in all_seats if (s.get("stockCountExBond") or 0) > 0]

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
    active_buying = None
    active_stock_count = None
    if active:
        if exclude_bond:
            active_buying = active.get("buyingExBond", active.get("buying"))
            active_stock_count = active.get("stockCountExBond", active.get("stockCount"))
        else:
            active_buying = active.get("buying")
            active_stock_count = active.get("stockCount")
    return {
        "stockCount": len(all_stocks),
        "totalNet": _round(total_net, 2),
        "totalBuy": _round(total_buy, 2),
        "totalSell": _round(total_sell, 2),
        "orgNet": _round(org_net, 2),
        "hotMoneyNet": _round(hot_net, 2),
        "seatCount": len(all_seats),
        "orgStockCount": len(org_stocks),
        "hotStockCount": len(hot_stocks),
        "activeSeat": (
            {
                "name": active.get("name"),
                "buying": active_buying,
                "stockCount": active_stock_count,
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


# ---------------------------------------------------------------------------
# 机构 vs 游资「同台博弈」标签
# ---------------------------------------------------------------------------
GAME_TAG_LABELS = {
    "resonance_buy": "机构游资共振",
    "org_buy_hot_sell": "机构买·游资砸",
    "hot_buy_org_sell": "游资接·机构砸",
    "resonance_sell": "机构游资共振卖出",
}


def game_tag(org_value: Optional[float], hot_value: Optional[float]) -> Optional[Dict[str, str]]:
    """机构净额与游资净额符号组合；任一缺失或为 0 时不打标签。"""
    if org_value is None or hot_value is None:
        return None
    if org_value == 0 or hot_value == 0:
        return None
    if org_value > 0 and hot_value > 0:
        key = "resonance_buy"
    elif org_value > 0 and hot_value < 0:
        key = "org_buy_hot_sell"
    elif org_value < 0 and hot_value > 0:
        key = "hot_buy_org_sell"
    else:
        key = "resonance_sell"
    return {"key": key, "label": GAME_TAG_LABELS[key]}


# ---------------------------------------------------------------------------
# 涨跌停 / 炸板池 → 每股封板质量
# ---------------------------------------------------------------------------
def _empty_limit(status: str) -> Dict[str, Any]:
    return {
        "status": status,
        "limitUpTime": None,
        "openTimes": None,
        "sealMoney": None,
        "maxSealMoney": None,
        "continueDayText": None,
        "continueDayCnt": None,
        "limitUpReason": None,
        "isSt": None,
        "isNew": None,
        "turnoverRatioPct": None,
        "turnover": None,
        "firstSealTime": None,
        "lastSealTime": None,
    }


def _bool_or_none(value: Any) -> Optional[bool]:
    return value if isinstance(value, bool) else None


def build_limit_board(
    up_items: Sequence[Dict[str, Any]],
    break_items: Sequence[Dict[str, Any]],
    down_items: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """把涨停池 / 炸板池 / 跌停池按 ticker 合并为每股封板质量（优先级：涨停 > 炸板 > 跌停）。"""
    board: Dict[str, Dict[str, Any]] = {}

    for item in down_items or []:
        key = stock_key(item)
        if not key:
            continue
        rec = _empty_limit("limitDown")
        rec["turnoverRatioPct"] = _round(_to_float(item.get("turnover_ratio_pct")), 4)
        rec["firstSealTime"] = item.get("first_limit_time") or None
        rec["lastSealTime"] = item.get("last_limit_time") or None
        board[key] = rec

    for item in break_items or []:
        key = stock_key(item)
        if not key:
            continue
        rec = _empty_limit("limitBreak")
        rec["openTimes"] = _int_or_none(item.get("open_times"))
        rec["turnoverRatioPct"] = _round(_to_float(item.get("turnover_ratio_pct")), 4)
        rec["turnover"] = _round(_to_float(item.get("turnover")), 2)
        rec["firstSealTime"] = item.get("first_seal_time") or None
        rec["lastSealTime"] = item.get("last_seal_time") or None
        board[key] = rec

    for item in up_items or []:
        key = stock_key(item)
        if not key:
            continue
        rec = _empty_limit("limitUp")
        rec["limitUpTime"] = item.get("limit_up_time") or None
        rec["firstSealTime"] = item.get("limit_up_time") or None
        rec["openTimes"] = _int_or_none(item.get("open_times"))
        rec["sealMoney"] = _round(_to_float(item.get("seal_money")), 2)
        rec["maxSealMoney"] = _round(_to_float(item.get("max_seal_money")), 2)
        rec["continueDayText"] = item.get("continue_day_text") or None
        rec["continueDayCnt"] = _int_or_none(item.get("continue_day_cnt"))
        rec["limitUpReason"] = item.get("limit_up_reason") or None
        rec["isSt"] = _bool_or_none(item.get("is_st"))
        rec["isNew"] = _bool_or_none(item.get("is_new"))
        board[key] = rec
    return board


def _attach_enrich(stock: Dict[str, Any], limit_board: Dict[str, Dict[str, Any]]) -> None:
    stock["gameTag"] = game_tag(stock.get("orgNetValue"), stock.get("hotMoneyNetValue"))
    stock["limitBoard"] = limit_board.get(str(stock.get("ticker") or "")) or None


def enrich_boards(boards: Dict[str, Any], limit_board: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """给三榜股票与席位 rows 挂 gameTag / limitBoard，并预计算席位剔除可转债口径。

    席位 buying 实测等于其 rows 的 hot_money_item_net_value 之和，因此剔除可转债后的
    buyingExBond / stockCountExBond 可直接由 rows 精确计算。
    """
    for key in ("all", "org", "hotMoney"):
        board = boards.get(key)
        if not isinstance(board, dict):
            continue
        for stock in board.get("stocks") or []:
            _attach_enrich(stock, limit_board)

    for seat in (boards.get("hotMoney") or {}).get("seats") or []:
        rows = seat.get("rows") or []
        ex_bond_buying = 0.0
        ex_bond_count = 0
        for row in rows:
            _attach_enrich(row, limit_board)
            if not row.get("isBond"):
                ex_bond_count += 1
                ex_bond_buying += _to_float(row.get("hotMoneyItemNetValue")) or 0.0
        seat["buyingExBond"] = round(ex_bond_buying, 4) if rows else seat.get("buying")
        seat["stockCountExBond"] = ex_bond_count
    return boards


# ---------------------------------------------------------------------------
# 市场情绪（涨停强度 / 封板率 / 连板分布）
# ---------------------------------------------------------------------------
def build_sentiment(
    statistics: Optional[Dict[str, Any]],
    up_items: Sequence[Dict[str, Any]],
    break_items: Sequence[Dict[str, Any]],
    down_items: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """市场情绪条：优先用 limit-up-statistics 官方口径，缺失时由三池数量兜底。"""
    stats = statistics or {}
    up_count = len(up_items or [])
    break_count = len(break_items or [])
    down_count = len(down_items or [])

    seal_rate = _to_float(stats.get("seal_rate"))
    limit_up_count = _int_or_none(stats.get("limit_up_stock_count"))
    open_count = _int_or_none(stats.get("open_stock_count"))
    touched = _int_or_none(stats.get("touched_limit_up_stock_count"))
    if limit_up_count is None:
        limit_up_count = up_count
    if open_count is None:
        open_count = break_count
    if touched is None:
        touched = up_count + break_count
    if seal_rate is None and (up_count + break_count) > 0:
        seal_rate = up_count / (up_count + break_count)

    page_boards = []
    for item in stats.get("page_boards") or []:
        page_boards.append({
            "boardLevel": item.get("board_level"),
            "stockCount": _int_or_none(item.get("stock_count")),
            "promotionRate": _round(_to_float(item.get("promotion_rate")), 4),
        })
    exact_boards = []
    for item in stats.get("exact_boards") or []:
        exact_boards.append({
            "boardNum": _int_or_none(item.get("board_num")),
            "stockCount": _int_or_none(item.get("stock_count")),
        })
    if not exact_boards:
        counts: Dict[int, int] = {}
        for item in up_items or []:
            cnt = _int_or_none(item.get("continue_day_cnt")) or 1
            if cnt >= 2:
                counts[cnt] = counts.get(cnt, 0) + 1
        exact_boards = [{"boardNum": k, "stockCount": v} for k, v in sorted(counts.items(), reverse=True)]

    return {
        "sealRate": _round(seal_rate, 4),
        "limitUpCount": limit_up_count,
        "touchedCount": touched,
        "openCount": open_count,
        "limitUpPoolCount": up_count,
        "breakCount": break_count,
        "downCount": down_count,
        "pageBoards": page_boards,
        "exactBoards": exact_boards,
    }


# ---------------------------------------------------------------------------
# 历史走势（longhu_history.json）
# ---------------------------------------------------------------------------
def pick_recent_trading_days(calendar_days: Sequence[str], end_compact: str, count: int) -> List[str]:
    """从交易日历（yyyyMMdd 升序）取 <= end_compact 的最近 count 个交易日（升序返回）。"""
    if not calendar_days or count <= 0:
        return []
    days = [d for d in calendar_days if d and d <= end_compact]
    return list(days[-count:])


def history_entry_from_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """由完整 payload 生成 history 条目（用于当前交易日与明细回补）。"""
    summary = payload.get("summary") or {}
    sentiment = payload.get("sentiment") or {}
    return {
        "tradeDate": payload.get("tradeDate"),
        "stockCount": summary.get("stockCount"),
        "totalNet": summary.get("totalNet"),
        "orgNet": summary.get("orgNet"),
        "hotMoneyNet": summary.get("hotMoneyNet"),
        "seatCount": summary.get("seatCount"),
        "limitUpCount": sentiment.get("limitUpCount"),
        "breakCount": sentiment.get("breakCount"),
        "downCount": sentiment.get("downCount"),
        "sealRate": sentiment.get("sealRate"),
    }


def history_entry_from_boards(trade_date: str, boards: Dict[str, Any]) -> Dict[str, Any]:
    """由三榜数据生成 history 条目（历史回补只抓龙虎榜，不含涨跌停池）。"""
    summary = build_summary(boards)
    return {
        "tradeDate": trade_date,
        "stockCount": summary.get("stockCount"),
        "totalNet": summary.get("totalNet"),
        "orgNet": summary.get("orgNet"),
        "hotMoneyNet": summary.get("hotMoneyNet"),
        "seatCount": summary.get("seatCount"),
        "limitUpCount": None,
        "breakCount": None,
        "downCount": None,
        "sealRate": None,
    }


def upsert_history_day(days: Sequence[Dict[str, Any]], entry: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按 tradeDate upsert（新覆盖旧），结果按 tradeDate 升序。"""
    by_date: Dict[str, Dict[str, Any]] = {}
    for item in days or []:
        key = str(item.get("tradeDate") or "")
        if key:
            by_date[key] = dict(item)
    key = str(entry.get("tradeDate") or "")
    if key:
        by_date[key] = dict(entry)
    return [by_date[k] for k in sorted(by_date.keys())]


# ---------------------------------------------------------------------------
# 营业部席位标签 / Top N 买卖前五席位（北向仅能由此观察）
# ---------------------------------------------------------------------------
NORTHBOUND_KEYWORDS = ("深股通专用", "沪股通专用", "港股通专用")


def classify_department(name: Any) -> Dict[str, str]:
    """营业部名称 → 标签（启发式）：北向 / 机构 / 拉萨系 / 营业部。"""
    text = str(name or "").strip()
    if any(keyword in text for keyword in NORTHBOUND_KEYWORDS):
        return {"tag": "northbound", "label": "北向"}
    if text == "机构专用":
        return {"tag": "institution", "label": "机构"}
    if "拉萨" in text:
        return {"tag": "lhasa", "label": "拉萨系"}
    return {"tag": "branch", "label": "营业部"}


def group_departments(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把同名席位合并计数（保持首次出现顺序）并附加标签。"""
    grouped: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for item in items or []:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        if name not in grouped:
            meta = classify_department(name)
            grouped[name] = {"name": name, "tag": meta["tag"], "label": meta["label"], "count": 0}
            order.append(name)
        grouped[name]["count"] += 1
    return [grouped[name] for name in order]


def build_seat_detail(items: Optional[Sequence[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """由 dragon-tiger-stock-institution 的 data.item 生成席位明细（多个区间时取最小 range_days）。"""
    if not items:
        return None
    valid = [it for it in items if isinstance(it, dict)]
    if not valid:
        return None
    chosen = min(valid, key=lambda it: (_int_or_none(it.get("range_days")) or 1))
    buy_depts = group_departments(chosen.get("buy_departments") or [])
    sell_depts = group_departments(chosen.get("sell_departments") or [])
    return {
        "rangeDays": _int_or_none(chosen.get("range_days")),
        "startDate": chosen.get("start_date"),
        "endDate": chosen.get("end_date"),
        "buyDepartments": buy_depts,
        "sellDepartments": sell_depts,
        "northbound": {
            "buy": any(d["tag"] == "northbound" for d in buy_depts),
            "sell": any(d["tag"] == "northbound" for d in sell_depts),
        },
    }


def attach_seat_details(boards: Dict[str, Any], seat_details: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """把席位明细挂到三榜股票（仅 Top N 抽样覆盖的股票会有 seatDetail）。"""
    for key in ("all", "org", "hotMoney"):
        board = boards.get(key)
        if not isinstance(board, dict):
            continue
        for stock in board.get("stocks") or []:
            detail = seat_details.get(str(stock.get("ticker") or ""))
            if detail:
                stock["seatDetail"] = detail
    return boards


def build_seat_detail_meta(boards: Dict[str, Any], top_n: Optional[int] = None) -> Dict[str, Any]:
    """Top N 席位抽样覆盖度与北向现身统计。"""
    stocks = (boards.get("all") or {}).get("stocks") or []
    covered = [s for s in stocks if isinstance(s.get("seatDetail"), dict)]
    north_buy = 0
    north_sell = 0
    north_any = 0
    for stock in covered:
        nb = stock["seatDetail"].get("northbound") or {}
        if nb.get("buy"):
            north_buy += 1
        if nb.get("sell"):
            north_sell += 1
        if nb.get("buy") or nb.get("sell"):
            north_any += 1
    return {
        "topN": top_n,
        "covered": len(covered),
        "northboundCount": north_any,
        "northboundBuyCount": north_buy,
        "northboundSellCount": north_sell,
    }


# ---------------------------------------------------------------------------
# 连板天梯（近 30 个交易日）
# ---------------------------------------------------------------------------
LADDER_BOARD_LEVELS = (
    ("two_board", 2),
    ("three_board", 3),
    ("four_board", 4),
    ("five_board", 5),
    ("six_board", 6),
    ("seven_over", 7),
)


def build_ladder(raw: Optional[Dict[str, Any]], trade_date: str) -> Optional[Dict[str, Any]]:
    """把 limit-up-ladder 压缩为每日统计（连板家数/最高板/次日封板率）+ 当日梯队明细。"""
    if not isinstance(raw, dict):
        return None
    items = [it for it in (raw.get("item") or []) if isinstance(it, dict)]
    if not items:
        return None
    days: List[Dict[str, Any]] = []
    today_boards: List[Dict[str, Any]] = []
    today_max = 0
    for day_item in items:
        date_str = str(day_item.get("date") or "")
        boards = day_item.get("boards") or {}
        counts: Dict[str, int] = {}
        total = 0
        max_board = 0
        promo_true = 0
        promo_known = 0
        flat: List[Dict[str, Any]] = []
        for key, level in LADDER_BOARD_LEVELS:
            stocks = boards.get(key) or []
            counts[str(level)] = len(stocks)
            total += len(stocks)
            for st in stocks:
                board_num = _int_or_none(st.get("board_num")) or level
                max_board = max(max_board, board_num)
                seal_next = st.get("seal_nextday")
                if isinstance(seal_next, bool):
                    promo_known += 1
                    if seal_next:
                        promo_true += 1
                flat.append({
                    "boardNum": board_num,
                    "ticker": st.get("ticker"),
                    "thscode": st.get("thscode"),
                    "name": st.get("name") or st.get("ticker") or "—",
                    "sealNextday": seal_next if isinstance(seal_next, bool) else None,
                })
        days.append({
            "tradeDate": date_str,
            "total": total,
            "maxBoard": max_board,
            "counts": counts,
            "promotionRate": _round(promo_true / promo_known, 4) if promo_known > 0 else None,
        })
        if date_str == trade_date:
            today_max = max_board
            grouped: Dict[int, List[Dict[str, Any]]] = {}
            for row in flat:
                grouped.setdefault(row["boardNum"], []).append({
                    "ticker": row["ticker"],
                    "thscode": row["thscode"],
                    "name": row["name"],
                    "sealNextday": row["sealNextday"],
                })
            today_boards = [
                {"boardNum": level, "stocks": grouped[level]}
                for level in sorted(grouped.keys(), reverse=True)
            ]
    days.sort(key=lambda d: d["tradeDate"])
    return {
        "windowLength": len(days),
        "days": days,
        "today": (
            {"tradeDate": trade_date, "maxBoard": today_max, "boards": today_boards}
            if today_boards
            else None
        ),
    }
