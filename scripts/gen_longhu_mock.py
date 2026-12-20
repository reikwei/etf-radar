"""生成龙虎榜演示 Mock 数据（public/longhu/mock.json）。

- 固定随机种子，不联网；结构与真实 longhu.json 完全一致（复用 calc_longhu 口径）；
- 本地开发 `npm run dev` 与线上远端 data 分支不可用时兜底。
用法：python scripts/gen_longhu_mock.py
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(errors="replace")
        except Exception:  # pragma: no cover
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import calc_longhu as L  # noqa: E402

BEIJING = timezone(timedelta(hours=8))
SEED = 20261220
STOCK_COUNT = 72
SEAT_NAMES = [f"示例游资{i:02d}" for i in range(1, 16)]
INDUSTRIES = ["科技", "电子", "材料", "智能", "医药", "能源", "环保", "传媒", "机械", "化工"]
CONCEPTS = [
    "先进封装", "芯片概念", "存储芯片", "预制菜", "猴痘概念", "光伏概念",
    "锂电池", "人工智能", "机器人概念", "低空经济", "国企改革", "数据中心",
]
REASONS = [
    "芯片概念+先进封装", "光伏概念+储能", "机器人概念+减速器",
    "低空经济+飞行汽车", "国企改革+资产注入",
]


def _make_stock(rng: random.Random, index: int) -> Dict[str, Any]:
    ticker = f"6{index:05d}" if index % 3 else f"3{index:05d}"
    market = ".SH" if ticker.startswith("6") else ".SZ"
    change = rng.choice([0.0998, 0.1001, 0.1005, 0.2, 0.15, 0.05, 0.03, 0.08, -0.02, -0.05])
    scale = 1.0 if index <= 12 else 0.35
    net = 2.58e8 if index == 1 else rng.uniform(-0.6, 2.4) * 1e8 * scale
    buy = abs(net) * rng.uniform(1.4, 3.2) + rng.uniform(0.5e8, 2.5e8)
    sell = buy - net
    has_org = rng.random() < 0.62
    has_hot = rng.random() < 0.85
    item: Dict[str, Any] = {
        "thscode": ticker + market,
        "ticker": ticker,
        "name": f"示例{INDUSTRIES[index % len(INDUSTRIES)]}{index:02d}",
        "change": round(change, 6),
        "concept_list": [{"name": c} for c in rng.sample(CONCEPTS, rng.randint(1, 3))],
        "net_value": round(net, 2),
        "net_rate": round(net / (buy + sell + 1.0), 8),
        "hot_rank": rng.randint(1, 400),
        "buy_value": round(buy, 2),
        "sell_value": round(sell, 2),
        "limit_reason": rng.choice(REASONS) if rng.random() < 0.55 else None,
        "range_days": 1,
        "hot_money_net_value": round(rng.uniform(-0.3, 0.8) * 1e8, 2) if has_hot else None,
    }
    if has_org:
        item["org_net_value"] = round(rng.uniform(-0.3, 0.6) * 1e8, 2)
    return item


def build_raw(rng: random.Random):
    """构造原始 snake_case 数据（全部榜含重复区间 + 1 只可转债；机构榜为子集；15 个游资席位）。"""
    stocks = [_make_stock(rng, i) for i in range(1, STOCK_COUNT + 1)]

    # 预留 2 只跌停股（给跌停池 / 封板质量演示）
    down_candidates = stocks[-2:]
    down_candidates[0]["change"] = -0.0998
    down_candidates[1]["change"] = -0.0504

    # 同一标的的 3 日榜 / 10 日榜重复记录（去重时应保留 range_days 最小的一条）
    duplicates: List[Dict[str, Any]] = []
    for idx in (2, 5, 9):
        dup = dict(stocks[idx])
        dup["range_days"] = 3
        dup["net_value"] = round(rng.uniform(-0.1, 0.1) * 1e8, 2)
        duplicates.append(dup)
    dup10 = dict(stocks[7])
    dup10["range_days"] = 10
    duplicates.append(dup10)

    # 可转债：thscode 为 null（真实数据同样存在）
    bond = {
        "thscode": None,
        "ticker": "113712",
        "name": "示例转债",
        "change": 0.158056,
        "concept_list": [],
        "net_value": -502940.0,
        "net_rate": -0.00006174,
        "hot_rank": 800,
        "buy_value": 1143307040.0,
        "sell_value": 1143809980.0,
        "range_days": 1,
        "hot_money_net_value": -353610.0,
    }
    all_items = stocks[:20] + duplicates[:2] + stocks[20:] + duplicates[2:] + [bond]

    org_items: List[Dict[str, Any]] = []
    for stock in stocks:
        if stock.get("org_net_value") is None:
            continue
        org = dict(stock)
        org["org_net_rate"] = round(rng.uniform(-0.05, 0.08), 8)
        org["org_buy_num"] = rng.randint(0, 4)
        org["org_sell_num"] = rng.randint(0, 4)
        org_items.append(org)

    seats: List[Dict[str, Any]] = []
    for seat_index, seat_name in enumerate(SEAT_NAMES):
        picks = rng.sample(stocks, rng.randint(1, 9))
        rows: List[Dict[str, Any]] = []
        total = 0.0
        for stock in picks:
            item_net = round(rng.uniform(-0.15, 0.35) * 1e8, 2)
            if seat_index == 0:
                item_net = round(abs(item_net) + 0.05e8, 2)  # 让首个席位成为“活跃游资”
            total += item_net
            row = dict(stock)
            row["amount"] = round((stock["buy_value"] + stock["sell_value"]) * 1.2, 2)
            row["hot_money_item_net_value"] = item_net
            row["hot_money_item_net_rate"] = round(item_net / max(row["amount"], 1.0), 8)
            rows.append(row)
        seats.append({"name": seat_name, "buying": round(total, 2), "rows": rows})

    # 可转债混入一个席位（演示“排除可转债”开关）
    bond_row = dict(bond)
    bond_row["amount"] = round(bond["buy_value"] + bond["sell_value"], 2)
    bond_row["hot_money_item_net_value"] = -353610.0
    bond_row["hot_money_item_net_rate"] = round(-353610.0 / max(bond_row["amount"], 1.0), 8)
    seats[-1]["rows"].append(bond_row)
    seats[-1]["buying"] = round(seats[-1]["buying"] + bond_row["hot_money_item_net_value"], 2)

    # 涨停 / 炸板 / 跌停池（供封板质量与情绪条使用）
    up_candidates = [s for s in stocks if s["change"] >= 0.0998]
    up_items: List[Dict[str, Any]] = []
    for i, st in enumerate(up_candidates[:18]):
        cnt = rng.choice([1, 1, 1, 2, 3])
        seal = round(rng.uniform(0.2, 5.0) * 1e8, 2)
        up_items.append({
            "thscode": st["thscode"], "ticker": st["ticker"], "name": st["name"],
            "is_st": False, "is_new": False,
            "last_price": round(abs(st["net_value"]) % 40 + 5, 2),
            "price_change_ratio_pct": round(st["change"] * 100, 4),
            "limit_up_time": f"09:{10 + i % 45:02d}" if i % 3 else f"10:{10 + i % 40:02d}",
            "limit_up_reason": rng.choice(REASONS),
            "continue_day_text": "首板" if cnt == 1 else f"{cnt}连板",
            "continue_day_cnt": cnt,
            "seal_money": seal,
            "max_seal_money": round(seal * rng.uniform(1.0, 2.5), 2),
            "open_times": rng.choice([0, 0, 1, None]),
        })
    up_tickers = {it["ticker"] for it in up_items}
    break_candidates = [s for s in stocks if s["ticker"] not in up_tickers and 0.02 <= s["change"] < 0.0998][:2]
    break_items: List[Dict[str, Any]] = []
    for st in break_candidates:
        break_items.append({
            "thscode": st["thscode"], "ticker": st["ticker"], "name": st["name"],
            "last_price": round(abs(st["net_value"]) % 30 + 4, 2),
            "price_change_ratio_pct": round(st["change"] * 100, 4),
            "open_times": rng.choice([1, 2, 3]),
            "turnover_ratio_pct": round(rng.uniform(5, 22), 4),
            "turnover": round(st["buy_value"] + st["sell_value"], 2),
            "first_seal_time": "09:48", "last_seal_time": "14:12",
        })
    down_items: List[Dict[str, Any]] = []
    for i, st in enumerate(down_candidates):
        down_items.append({
            "thscode": st["thscode"], "ticker": st["ticker"], "name": st["name"],
            "last_price": round(abs(st["net_value"]) % 20 + 2, 2),
            "price_change_ratio_pct": round(st["change"] * 100, 4),
            "first_limit_time": "09:52" if i == 0 else "13:41",
            "last_limit_time": "10:05" if i == 0 else "14:55",
            "turnover_ratio_pct": round(rng.uniform(2, 12), 4),
        })
    pools = {"limit_up": up_items, "limit_break": break_items, "limit_down": down_items, "statistics": {}}
    return all_items, org_items, seats, pools


MOCK_BRANCHES = [
    "国泰海通证券股份有限公司上海松江区中山东路证券营业部",
    "平安证券股份有限公司浙江分公司",
    "国信证券股份有限公司四川分公司",
    "东方财富证券股份有限公司拉萨金融城南环路证券营业部",
    "中国银河证券股份有限公司无锡梁溪路证券营业部",
]


def build_mock_seat_details(rng: random.Random, all_items: List[Dict[str, Any]], trade_date: str) -> Dict[str, Any]:
    """Mock：按 |净额| 取前 20 只 A 股，生成买卖前五席位（含北向/机构/拉萨系）。"""
    unique: Dict[str, Dict[str, Any]] = {}
    for item in all_items:
        if item.get("thscode") and L._int_or_none(item.get("ticker")) is not None:
            unique.setdefault(str(item["ticker"]), item)
    picked = sorted(unique.values(), key=lambda s: abs(s.get("net_value") or 0.0), reverse=True)[:20]
    details: Dict[str, Any] = {}
    for idx, stock in enumerate(picked):
        buy: List[Dict[str, Any]] = []
        sell: List[Dict[str, Any]] = []
        if idx % 3 in (0, 1):
            buy.append({"name": "深股通专用", "department_id": "a3f4c2ec68cc685c"})
        buy.append({"name": rng.choice(MOCK_BRANCHES), "department_id": f"T{idx:06d}"})
        for _ in range(rng.randint(0, 2)):
            buy.append({"name": "机构专用", "department_id": "THS59"})
        if idx % 2 == 0:
            sell.append({"name": "深股通专用", "department_id": "a3f4c2ec68cc685c"})
        sell.append({"name": rng.choice(MOCK_BRANCHES), "department_id": f"S{idx:06d}"})
        for _ in range(rng.randint(1, 3)):
            sell.append({"name": "机构专用", "department_id": "THS59"})
        details[str(stock["ticker"])] = [{
            "range_days": stock.get("range_days", 1),
            "start_date": trade_date,
            "end_date": trade_date,
            "buy_departments": buy,
            "sell_departments": sell,
        }]
    return details


def build_mock_ladder(rng: random.Random, trade_day: datetime, up_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Mock：近 30 个交易日连板天梯（今日由涨停池连板生成，历史随机）。"""
    picked = []
    cursor = trade_day
    while len(picked) < 30:
        if cursor.weekday() < 5:
            picked.append(cursor)
        cursor -= timedelta(days=1)
    picked.reverse()
    days = []
    for day in picked[:-1]:
        counts = {
            "2": rng.randint(2, 9), "3": rng.randint(0, 4), "4": rng.randint(0, 2),
            "5": rng.randint(0, 1), "6": 1 if rng.random() < 0.15 else 0, "7": 1 if rng.random() < 0.08 else 0,
        }
        total = sum(counts.values())
        max_board = max([int(k) for k, v in counts.items() if v > 0] or [2])
        days.append({
            "tradeDate": day.strftime("%Y-%m-%d"), "total": total, "maxBoard": max_board,
            "counts": counts, "promotionRate": round(rng.uniform(0.2, 0.6), 4),
        })
    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for item in up_items or []:
        cnt = int(item.get("continue_day_cnt") or 1)
        if cnt < 2:
            continue
        grouped.setdefault(cnt, []).append({
            "ticker": item.get("ticker"), "thscode": item.get("thscode"),
            "name": item.get("name"), "sealNextday": None,
        })
    today_boards = [{"boardNum": lvl, "stocks": grouped[lvl]} for lvl in sorted(grouped.keys(), reverse=True)]
    today_total = sum(len(v) for v in grouped.values())
    today_counts = {str(lvl): len(grouped.get(lvl, [])) for lvl in (2, 3, 4, 5, 6, 7)}
    today_max = max(grouped.keys()) if grouped else 0
    today_str = trade_day.strftime("%Y-%m-%d")
    days.append({
        "tradeDate": today_str, "total": today_total, "maxBoard": today_max,
        "counts": today_counts, "promotionRate": None,
    })
    return {
        "windowLength": len(days),
        "days": days,
        "today": {"tradeDate": today_str, "maxBoard": today_max, "boards": today_boards},
    }


def generate() -> Dict[str, Any]:
    rng = random.Random(SEED)
    all_items, org_items, seats, pools = build_raw(rng)
    boards = L.build_boards(all_items, org_items, seats)
    limit_board = L.build_limit_board(pools["limit_up"], pools["limit_break"], pools["limit_down"])
    L.enrich_boards(boards, limit_board)
    summary = L.build_summary(boards, exclude_bond=False)
    summary_ex_bond = L.build_summary(boards, exclude_bond=True)
    sentiment = L.build_sentiment(pools.get("statistics"), pools["limit_up"], pools["limit_break"], pools["limit_down"])

    now = datetime.now(BEIJING)
    trade_day = now
    if now.weekday() >= 5:  # 周末回退到最近周五
        trade_day = now - timedelta(days=now.weekday() - 4)
    trade_date = trade_day.strftime("%Y-%m-%d")

    seat_details: Dict[str, Any] = {}
    seat_raw = build_mock_seat_details(rng, all_items, trade_date)
    for ticker, items in seat_raw.items():
        detail = L.build_seat_detail(items)
        if detail:
            seat_details[ticker] = detail
    L.attach_seat_details(boards, seat_details)
    seat_detail_meta = L.build_seat_detail_meta(boards, 20)
    ladder = build_mock_ladder(rng, trade_day, pools["limit_up"])

    return {
        "schemaVersion": 1,
        "generatedAt": now.isoformat(timespec="seconds"),
        "tradeDate": trade_date,
        "isMock": True,
        "source": "mock-generator",
        "notes": "演示数据：由 scripts/gen_longhu_mock.py 生成，非真实龙虎榜。",
        "sentiment": sentiment,
        "summary": summary,
        "summaryExBond": summary_ex_bond,
        "seatDetailMeta": seat_detail_meta,
        "ladder": ladder,
        "boards": boards,
    }


def build_mock_history(trade_day: datetime) -> Dict[str, Any]:
    """近 10 个交易日演示走势（供本地预览折线图）。"""
    picked = []
    cursor = trade_day
    while len(picked) < 10:
        if cursor.weekday() < 5:
            picked.append(cursor)
        cursor -= timedelta(days=1)
    picked.reverse()
    rng = random.Random(SEED + 7)
    days = []
    for d in picked:
        days.append({
            "tradeDate": d.strftime("%Y-%m-%d"),
            "stockCount": rng.randint(45, 85),
            "totalNet": round(rng.uniform(-8e8, 1.6e9), 2),
            "orgNet": round(rng.uniform(-6e8, 4e8), 2),
            "hotMoneyNet": round(rng.uniform(-4e8, 8e8), 2),
            "seatCount": rng.randint(10, 18),
            "limitUpCount": None, "breakCount": None, "downCount": None, "sealRate": None,
        })
    return {
        "schemaVersion": 1,
        "updatedAt": datetime.now(BEIJING).isoformat(timespec="seconds"),
        "days": days,
        "detailDates": [],
    }


def main() -> int:
    data = generate()
    out_dir = PROJECT_ROOT / "public" / "longhu"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "mock.json"
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    history_path = out_dir / "mock-history.json"
    history_path.write_text(
        json.dumps(build_mock_history(datetime.now(BEIJING)), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary = data["summary"]
    sentiment = data["sentiment"]
    print(f"✓ 龙虎榜 Mock 数据已写入：{out_path}（+ mock-history.json）")
    print(
        f"  上榜 {summary['stockCount']} 只 | 总净额 {L.to_yi(summary['totalNet'])} 亿 | "
        f"机构净额 {L.to_yi(summary['orgNet'])} 亿 | 席位 {summary['seatCount']} 个"
    )
    print(
        f"  全部榜 {len(data['boards']['all']['stocks'])} / 机构榜 {len(data['boards']['org']['stocks'])} / "
        f"游资榜 {len(data['boards']['hotMoney']['stocks'])}"
    )
    print(
        f"  情绪：涨停 {sentiment['limitUpCount']} / 炸板 {sentiment['breakCount']} / "
        f"跌停 {sentiment['downCount']} / 封板率 {sentiment['sealRate']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

