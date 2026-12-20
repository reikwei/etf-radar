"""龙虎榜（calc_longhu / fetch_longhu / mock 契约）单元测试。

运行：python -m unittest discover -s scripts/tests -v
"""
from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import calc_longhu as L  # noqa: E402
import etf_universe as U  # noqa: E402
import fetch_longhu as F  # noqa: E402

BEIJING = timezone(timedelta(hours=8))


def raw_stock(**over):
    base = {
        "thscode": "002119.SZ",
        "ticker": "002119",
        "name": "康强电子",
        "change": 0.0998,
        "concept_list": [{"name": "芯片概念"}],
        "net_value": 258028874.45,
        "net_rate": 0.1478,
        "hot_rank": 20,
        "buy_value": 381304262.6,
        "sell_value": 123275388.15,
        "range_days": 1,
        "hot_money_net_value": 137080147.64,
        "org_net_value": 39306747.71,
    }
    base.update(over)
    return base


class DedupeTest(unittest.TestCase):
    def test_prefer_smallest_range_days(self):
        items = [
            raw_stock(range_days=10, net_value=1.0),
            raw_stock(range_days=3, net_value=2.0),
            raw_stock(range_days=1, net_value=3.0),
        ]
        out = L.dedupe_stocks(items)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["range_days"], 1)
        self.assertEqual(out[0]["net_value"], 3.0)

    def test_order_preserved_and_null_thscode_bond(self):
        items = [
            raw_stock(ticker="113712", thscode=None, name="圣晖转债", net_value=-502940.0),
            raw_stock(ticker="002119", thscode="002119.SZ"),
            raw_stock(ticker="", thscode=""),
        ]
        out = L.dedupe_stocks(items)
        self.assertEqual([i["ticker"] for i in out], ["113712", "002119"])

    def test_empty(self):
        self.assertEqual(L.dedupe_stocks([]), [])
        self.assertEqual(L.dedupe_stocks(None), [])


class NormalizeTest(unittest.TestCase):
    def test_normalize_stock_missing_fields(self):
        item = {
            "ticker": "113712",
            "thscode": None,
            "name": "圣晖转债",
            "change": 0.158056,
            "concept_list": [],
            "net_value": -502940.0,
        }
        s = L.normalize_stock(item)
        self.assertEqual(s["ticker"], "113712")
        self.assertIsNone(s["thscode"])
        self.assertEqual(s["netValue"], -502940.0)
        self.assertIsNone(s["orgNetValue"])
        self.assertIsNone(s["orgBuyNum"])
        self.assertIsNone(s["limitReason"])
        self.assertEqual(s["concepts"], [])
        self.assertIsNone(s["hotMoneyItemNetValue"])

    def test_normalize_concepts(self):
        raw = [{"name": "A"}, {"name": "B"}, {"name": "A"}, "C", None, {}]
        self.assertEqual(L.normalize_concepts(raw), ["A", "B", "C"])
        self.assertEqual(L.normalize_concepts(None), [])

    def test_normalize_name_fallback(self):
        s = L.normalize_stock({"ticker": "000001"})
        self.assertEqual(s["name"], "000001")


class HotMoneyTest(unittest.TestCase):
    def test_build_hot_money_stocks_aggregates_seats(self):
        hot_items = [
            {
                "name": "席位A",
                "buying": 1e8,
                "rows": [
                    raw_stock(ticker="002119", thscode="002119.SZ", hot_money_item_net_value=6000.0, hot_money_net_value=9000.0, range_days=1),
                    raw_stock(ticker="002119", thscode="002119.SZ", hot_money_item_net_value=9999.0, range_days=3),
                    raw_stock(ticker="300001", thscode="300001.SZ", hot_money_item_net_value=-2000.0, hot_money_net_value=-3000.0),
                ],
            },
            {
                "name": "席位B",
                "buying": 5e7,
                "rows": [
                    raw_stock(ticker="002119", thscode="002119.SZ", hot_money_item_net_value=1000.0, hot_money_net_value=9000.0),
                ],
            },
        ]
        stocks = L.build_hot_money_stocks(hot_items)
        self.assertEqual([s["ticker"] for s in stocks], ["002119", "300001"])
        first = stocks[0]
        self.assertEqual(first["hotMoneyItemNetValue"], 7000.0)
        self.assertEqual(first["hotMoneyNetValue"], 9000.0)
        self.assertEqual(first["seats"], ["席位A", "席位B"])
        self.assertEqual(first["rangeDays"], 1)

    def test_normalize_seat(self):
        seat = {
            "name": "温州帮",
            "buying": 85129612.48,
            "rows": [
                raw_stock(ticker="A", hot_money_item_net_value=1.0),
                raw_stock(ticker="B", hot_money_item_net_value=5.0),
            ],
        }
        out = L.normalize_seat(seat)
        self.assertEqual(out["name"], "温州帮")
        self.assertEqual(out["stockCount"], 2)
        self.assertEqual([r["ticker"] for r in out["rows"]], ["B", "A"])

    def test_build_hot_money_stocks_empty(self):
        self.assertEqual(L.build_hot_money_stocks([]), [])


class BuildBoardsSummaryTest(unittest.TestCase):
    def _boards(self):
        all_items = [
            raw_stock(ticker="A", thscode="000001.SZ", net_value=100.0, buy_value=300.0, sell_value=200.0, org_net_value=50.0, hot_money_net_value=80.0),
            raw_stock(ticker="A", thscode="000001.SZ", net_value=999.0, range_days=3),  # 重复，应忽略
            raw_stock(ticker="B", thscode="000002.SZ", net_value=-40.0, buy_value=60.0, sell_value=100.0, org_net_value=-10.0, hot_money_net_value=None),
            raw_stock(ticker="C", thscode="000003.SZ", net_value=20.0, buy_value=30.0, sell_value=10.0, org_net_value=None, hot_money_net_value=None),
        ]
        org_items = [raw_stock(ticker="B", thscode="000002.SZ", org_net_value=-10.0)]
        hot_items = [{
            "name": "席位X",
            "buying": 30.0,
            "rows": [raw_stock(ticker="A", thscode="000001.SZ", hot_money_item_net_value=30.0)],
        }]
        return L.build_boards(all_items, org_items, hot_items)

    def test_boards(self):
        boards = self._boards()
        self.assertEqual(boards["all"]["stockCount"], 3)
        self.assertEqual(boards["all"]["count"], 4)
        self.assertEqual([s["ticker"] for s in boards["all"]["stocks"]], ["A", "C", "B"])
        self.assertEqual(boards["org"]["stockCount"], 1)
        self.assertEqual(boards["hotMoney"]["stockCount"], 1)
        self.assertEqual(boards["hotMoney"]["seats"][0]["name"], "席位X")

    def test_summary(self):
        s = L.build_summary(self._boards())
        self.assertEqual(s["stockCount"], 3)
        self.assertAlmostEqual(s["totalNet"], 80.0)
        self.assertAlmostEqual(s["totalBuy"], 390.0)
        self.assertAlmostEqual(s["totalSell"], 310.0)
        self.assertAlmostEqual(s["orgNet"], 40.0)  # 50 + (-10)，缺失不计
        self.assertAlmostEqual(s["hotMoneyNet"], 80.0)  # 80，缺失不计
        self.assertEqual(s["seatCount"], 1)
        self.assertEqual(s["activeSeat"]["name"], "席位X")
        self.assertAlmostEqual(s["activeSeat"]["buying"], 30.0)
        self.assertEqual(s["orgStockCount"], 1)
        self.assertEqual(s["hotStockCount"], 1)

    def test_summary_empty(self):
        s = L.build_summary({"all": {"stocks": []}, "hotMoney": {"seats": []}})
        self.assertEqual(s["stockCount"], 0)
        self.assertEqual(s["totalNet"], 0.0)
        self.assertIsNone(s["activeSeat"])
        self.assertEqual(s["seatCount"], 0)


class ReadinessTest(unittest.TestCase):
    def test_cases(self):
        self.assertFalse(L.evaluate_readiness(0, "2026-12-21", "2026-12-21", 16)[0])
        # 历史交易日回补：不设阈值
        self.assertTrue(L.evaluate_readiness(10, "2026-12-18", "2026-12-21", 16)[0])
        # 当天早轮：小于阈值拒绝，达到阈值接受
        self.assertFalse(L.evaluate_readiness(U.LONGHU_EARLY_MIN_STOCK_COUNT - 1, "2026-12-21", "2026-12-21", 16)[0])
        self.assertTrue(L.evaluate_readiness(U.LONGHU_EARLY_MIN_STOCK_COUNT, "2026-12-21", "2026-12-21", 16)[0])
        self.assertFalse(L.evaluate_readiness(5, "2026-12-21", "2026-12-21", 17)[0])
        # 19:00 最终轮：不再设门槛
        self.assertTrue(L.evaluate_readiness(5, "2026-12-21", "2026-12-21", U.LONGHU_FINAL_RUN_HOUR)[0])


class TargetDateTest(unittest.TestCase):
    @staticmethod
    def _now(y, m, d, h, mi=0):
        return datetime(y, m, d, h, mi, tzinfo=BEIJING)

    def test_explicit_date(self):
        target, _ = F.resolve_target_date(self._now(2026, 12, 20, 17), ["20261218"], "2026-12-18", False)
        self.assertEqual(target, "2026-12-18")
        target, reason = F.resolve_target_date(self._now(2026, 12, 20, 17), None, "2026/12/18", False)
        self.assertIsNone(target)
        self.assertIn("--date", reason)

    def test_trading_day_after_cutoff(self):
        days = ["20261218", "20261221"]
        self.assertEqual(F.resolve_target_date(self._now(2026, 12, 21, 16), days, None, False)[0], "2026-12-21")
        self.assertEqual(F.resolve_target_date(self._now(2026, 12, 21, 17, 30), days, None, False)[0], "2026-12-21")
        self.assertIsNone(F.resolve_target_date(self._now(2026, 12, 21, 15, 30), days, None, False)[0])

    def test_non_trading_day(self):
        days = ["20261218"]
        self.assertIsNone(F.resolve_target_date(self._now(2026, 12, 20, 17), days, None, False)[0])
        self.assertEqual(F.resolve_target_date(self._now(2026, 12, 20, 17), days, None, True)[0], "2026-12-18")

    def test_no_calendar(self):
        self.assertIsNone(F.resolve_target_date(self._now(2026, 12, 21, 17), None, None, False)[0])
        self.assertEqual(F.resolve_target_date(self._now(2026, 12, 21, 17), None, None, True)[0], "2026-12-21")


class PayloadAndMockTest(unittest.TestCase):
    MOCK_PATH = PROJECT_ROOT / "public" / "longhu" / "mock.json"

    def test_build_payload(self):
        now = datetime(2026, 12, 21, 16, 0, tzinfo=BEIJING)
        boards_raw = {
            "all": {"trade_date": "2026-12-21", "count": 2, "stock_count": 1, "stock_items": [raw_stock()]},
            "org": {"trade_date": "2026-12-21", "count": 1, "stock_count": 1, "stock_items": [raw_stock()]},
            "hot_money": {
                "trade_date": "2026-12-21",
                "count": 1,
                "stock_count": 1,
                "hot_money_items": [{
                    "name": "席位",
                    "buying": 10.0,
                    "rows": [raw_stock(hot_money_item_net_value=10.0)],
                }],
            },
        }
        payload = F.build_payload("2026-12-21", now, boards_raw)
        self.assertEqual(payload["schemaVersion"], 1)
        self.assertEqual(payload["tradeDate"], "2026-12-21")
        self.assertEqual(payload["generatedAt"], "2026-12-21T16:00:00+08:00")
        self.assertFalse(payload["isMock"])
        self.assertEqual(payload["summary"]["stockCount"], 1)
        self.assertEqual(payload["boards"]["all"]["stocks"][0]["netValue"], 258028874.45)
        self.assertEqual(payload["boards"]["hotMoney"]["seats"][0]["name"], "席位")

    @unittest.skipUnless(MOCK_PATH.exists(), "尚未生成 Mock 数据（运行 python scripts/gen_longhu_mock.py）")
    def test_mock_contract(self):
        data = json.loads(self.MOCK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schemaVersion"], 1)
        self.assertTrue(data["isMock"])
        boards = data["boards"]
        self.assertGreaterEqual(boards["all"]["stockCount"], 60)
        self.assertEqual(boards["all"]["stockCount"], data["summary"]["stockCount"])
        self.assertGreater(len(boards["org"]["stocks"]), 0)
        self.assertGreater(len(boards["hotMoney"]["seats"]), 0)
        self.assertGreater(len(boards["hotMoney"]["stocks"]), 0)

        stock_keys = {
            "thscode", "ticker", "name", "change", "netValue", "netRate",
            "buyValue", "sellValue", "orgNetValue", "hotMoneyNetValue",
            "rangeDays", "concepts", "hotRank",
        }
        for stock in boards["all"]["stocks"]:
            self.assertTrue(stock_keys.issubset(stock.keys()))
            self.assertEqual(stock["rangeDays"], 1)  # 去重后只剩最小 range_days
        # 可转债（thscode=null）保留
        self.assertTrue(any(s["thscode"] is None and s["ticker"] == "113712" for s in boards["all"]["stocks"]))
        seats = boards["hotMoney"]["seats"]
        self.assertEqual([s["buying"] for s in seats], sorted([s["buying"] for s in seats], reverse=True))
        for seat in seats:
            self.assertEqual(seat["stockCount"], len(seat["rows"]))
        self.assertEqual(data["summary"]["activeSeat"]["name"], seats[0]["name"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
