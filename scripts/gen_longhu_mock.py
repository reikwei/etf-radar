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
    return all_items, org_items, seats


def generate() -> Dict[str, Any]:
    rng = random.Random(SEED)
    all_items, org_items, seats = build_raw(rng)
    boards = L.build_boards(all_items, org_items, seats)
    summary = L.build_summary(boards)

    now = datetime.now(BEIJING)
    trade_day = now
    if now.weekday() >= 5:  # 周末回退到最近周五
        trade_day = now - timedelta(days=now.weekday() - 4)

    return {
        "schemaVersion": 1,
        "generatedAt": now.isoformat(timespec="seconds"),
        "tradeDate": trade_day.strftime("%Y-%m-%d"),
        "isMock": True,
        "source": "mock-generator",
        "notes": "演示数据：由 scripts/gen_longhu_mock.py 生成，非真实龙虎榜。",
        "summary": summary,
        "boards": boards,
    }


def main() -> int:
    data = generate()
    out_path = PROJECT_ROOT / "public" / "longhu" / "mock.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = data["summary"]
    print(f"✓ 龙虎榜 Mock 数据已写入：{out_path}")
    print(
        f"  上榜 {summary['stockCount']} 只 | 总净额 {L.to_yi(summary['totalNet'])} 亿 | "
        f"机构净额 {L.to_yi(summary['orgNet'])} 亿 | 席位 {summary['seatCount']} 个"
    )
    print(
        f"  全部榜 {len(data['boards']['all']['stocks'])} / 机构榜 {len(data['boards']['org']['stocks'])} / "
        f"游资榜 {len(data['boards']['hotMoney']['stocks'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

