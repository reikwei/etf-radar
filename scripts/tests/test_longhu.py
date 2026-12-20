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
        pools_raw = {
            "limit_up": [{
                "ticker": "002119", "limit_up_time": "10:13", "seal_money": 100.0,
                "continue_day_cnt": 1, "continue_day_text": "首板",
            }],
            "limit_break": [],
            "limit_down": [],
            "statistics": {},
        }
        extras_raw = {
            "seat_detail_top": 20,
            "seat_details": {
                "002119": [{
                    "range_days": 1, "start_date": "2026-12-21", "end_date": "2026-12-21",
                    "buy_departments": [{"name": "深股通专用"}, {"name": "机构专用"}, {"name": "机构专用"}],
                    "sell_departments": [{"name": "国泰海通证券股份有限公司上海松江区中山东路证券营业部"}],
                }],
            },
            "ladder": {
                "window": {"length": 1, "date_list": ["20261221"]},
                "item": [{
                    "date": "2026-12-21",
                    "boards": {
                        "two_board": [
                            {"thscode": "002119.SZ", "ticker": "002119", "name": "康强电子", "board_num": 2, "seal_nextday": None, "sign_level": 0},
                        ],
                        "three_board": [], "four_board": [], "five_board": [], "six_board": [], "seven_over": [],
                    },
                }],
            },
        }
        payload = F.build_payload("2026-12-21", now, boards_raw, pools_raw, extras_raw)
        self.assertEqual(payload["schemaVersion"], 1)
        self.assertEqual(payload["tradeDate"], "2026-12-21")
        self.assertEqual(payload["generatedAt"], "2026-12-21T16:00:00+08:00")
        self.assertFalse(payload["isMock"])
        self.assertEqual(payload["summary"]["stockCount"], 1)
        self.assertEqual(payload["boards"]["all"]["stocks"][0]["netValue"], 258028874.45)
        self.assertEqual(payload["boards"]["hotMoney"]["seats"][0]["name"], "席位")
        # Phase A/B 新增字段
        self.assertIn("sentiment", payload)
        self.assertIn("summaryExBond", payload)
        self.assertEqual(payload["sentiment"]["limitUpCount"], 1)
        stock = payload["boards"]["all"]["stocks"][0]
        self.assertEqual(stock["limitBoard"]["status"], "limitUp")
        self.assertEqual(stock["gameTag"]["key"], "resonance_buy")
        self.assertFalse(stock["isBond"])
        self.assertIn("buyingExBond", payload["boards"]["hotMoney"]["seats"][0])
        # Phase C 新增字段：Top N 席位明细 + 连板天梯
        self.assertEqual(payload["seatDetailMeta"]["covered"], 1)
        self.assertEqual(payload["seatDetailMeta"]["topN"], 20)
        self.assertEqual(payload["seatDetailMeta"]["northboundCount"], 1)
        self.assertEqual(payload["seatDetailMeta"]["northboundBuyCount"], 1)
        self.assertEqual(payload["seatDetailMeta"]["northboundSellCount"], 0)
        self.assertEqual(stock["seatDetail"]["buyDepartments"][1]["count"], 2)
        self.assertTrue(stock["seatDetail"]["northbound"]["buy"])
        self.assertFalse(stock["seatDetail"]["northbound"]["sell"])
        self.assertEqual(payload["ladder"]["today"]["maxBoard"], 2)
        self.assertEqual(payload["ladder"]["days"][0]["total"], 1)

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
        # Phase A/B 契约：情绪 / 排除可转债 / 封板质量 / 博弈标签
        self.assertIn("sentiment", data)
        self.assertIn("summaryExBond", data)
        self.assertEqual(data["sentiment"]["limitUpPoolCount"], data["sentiment"]["limitUpCount"])
        self.assertTrue(any(s.get("isBond") for s in boards["all"]["stocks"]))
        self.assertTrue(any(s.get("limitBoard") for s in boards["all"]["stocks"]))
        self.assertTrue(any(s.get("gameTag") for s in boards["all"]["stocks"]))
        self.assertLess(data["summaryExBond"]["stockCount"], data["summary"]["stockCount"])
        # Phase C 契约：席位明细 / 北向抽样 / 连板天梯
        self.assertIn("seatDetailMeta", data)
        self.assertEqual(data["seatDetailMeta"]["topN"], 20)
        self.assertGreater(data["seatDetailMeta"]["covered"], 0)
        self.assertGreater(data["seatDetailMeta"]["northboundCount"], 0)
        self.assertTrue(any(s.get("seatDetail") for s in boards["all"]["stocks"]))
        ladder = data.get("ladder")
        self.assertIsInstance(ladder, dict)
        self.assertEqual(ladder["windowLength"], 30)
        self.assertEqual(len(ladder["days"]), 30)
        self.assertEqual([d["tradeDate"] for d in ladder["days"]], sorted(d["tradeDate"] for d in ladder["days"]))
        self.assertIsInstance(ladder["today"], dict)

    @unittest.skipUnless(
        (PROJECT_ROOT / "public" / "longhu" / "mock-history.json").exists(),
        "尚未生成 Mock 历史（运行 python scripts/gen_longhu_mock.py）",
    )
    def test_mock_history_contract(self):
        data = json.loads((PROJECT_ROOT / "public" / "longhu" / "mock-history.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schemaVersion"], 1)
        days = data["days"]
        self.assertEqual(len(days), 10)
        self.assertEqual([d["tradeDate"] for d in days], sorted(d["tradeDate"] for d in days))
        for day in days:
            for key in ("stockCount", "totalNet", "orgNet", "hotMoneyNet", "seatCount"):
                self.assertIn(key, day)
            self.assertIsInstance(day["totalNet"], (int, float))
        self.assertIsInstance(data.get("detailDates"), list)


class GameTagTest(unittest.TestCase):
    def test_sign_combinations(self):
        self.assertEqual(L.game_tag(10, 20)["key"], "resonance_buy")
        self.assertEqual(L.game_tag(10, -20)["key"], "org_buy_hot_sell")
        self.assertEqual(L.game_tag(-10, 20)["key"], "hot_buy_org_sell")
        self.assertEqual(L.game_tag(-10, -20)["key"], "resonance_sell")
        self.assertIsNone(L.game_tag(None, 5))
        self.assertIsNone(L.game_tag(5, None))
        self.assertIsNone(L.game_tag(0, 5))
        self.assertIsNone(L.game_tag(5, 0))


class LimitBoardTest(unittest.TestCase):
    def test_build_limit_board(self):
        up = [{
            "ticker": "002119", "thscode": "002119.SZ", "limit_up_time": "10:13", "open_times": 1,
            "seal_money": 105740217.0, "max_seal_money": 1421874491.04, "continue_day_text": "2连板",
            "continue_day_cnt": 2, "limit_up_reason": "存储芯片", "is_st": False, "is_new": False,
        }]
        brk = [{
            "ticker": "300001", "thscode": "300001.SZ", "open_times": 3, "turnover_ratio_pct": 13.76,
            "turnover": 299869270.0, "first_seal_time": "11:00", "last_seal_time": "11:05",
        }]
        down = [{
            "ticker": "600001", "thscode": "600001.SH", "first_limit_time": "14:53",
            "last_limit_time": "15:00", "turnover_ratio_pct": 4.2,
        }]
        board = L.build_limit_board(up, brk, down)
        self.assertEqual(set(board.keys()), {"002119", "300001", "600001"})
        self.assertEqual(board["002119"]["status"], "limitUp")
        self.assertEqual(board["002119"]["limitUpTime"], "10:13")
        self.assertEqual(board["002119"]["continueDayCnt"], 2)
        self.assertEqual(board["002119"]["limitUpReason"], "存储芯片")
        self.assertEqual(board["300001"]["status"], "limitBreak")
        self.assertEqual(board["300001"]["openTimes"], 3)
        self.assertEqual(board["300001"]["turnoverRatioPct"], 13.76)
        self.assertEqual(board["600001"]["status"], "limitDown")
        self.assertEqual(board["600001"]["firstSealTime"], "14:53")
        # 同一 ticker 优先级：涨停 > 炸板 > 跌停
        board2 = L.build_limit_board(
            up,
            [{"ticker": "002119", "open_times": 2}],
            [{"ticker": "002119", "turnover_ratio_pct": 1.0}],
        )
        self.assertEqual(board2["002119"]["status"], "limitUp")
        self.assertEqual(L.build_limit_board([], [], []), {})

    def test_enrich_and_exbond_summary(self):
        all_items = [
            raw_stock(ticker="000001", thscode="000001.SZ", net_value=100.0, buy_value=300.0, sell_value=200.0, org_net_value=50.0, hot_money_net_value=30.0, change=0.10),
            raw_stock(ticker="113712", thscode=None, name="圣晖转债", net_value=-2.0, buy_value=10.0, sell_value=12.0, org_net_value=None, hot_money_net_value=-1.0),
        ]
        hot_items = [{
            "name": "席位A",
            "buying": 39.0,
            "rows": [
                raw_stock(ticker="000001", thscode="000001.SZ", hot_money_item_net_value=30.0, org_net_value=50.0, hot_money_net_value=30.0),
                raw_stock(ticker="113712", thscode=None, name="圣晖转债", hot_money_item_net_value=9.0, hot_money_net_value=-1.0),
            ],
        }]
        boards = L.build_boards(all_items, [], hot_items)
        limit_board = L.build_limit_board([{"ticker": "000001", "limit_up_time": "09:35", "continue_day_cnt": 1}], [], [])
        L.enrich_boards(boards, limit_board)

        stock = boards["all"]["stocks"][0]
        self.assertEqual(stock["gameTag"]["key"], "resonance_buy")
        self.assertEqual(stock["limitBoard"]["status"], "limitUp")
        self.assertTrue(boards["all"]["stocks"][1]["isBond"])
        seat = boards["hotMoney"]["seats"][0]
        self.assertEqual(seat["stockCount"], 2)
        self.assertEqual(seat["stockCountExBond"], 1)
        self.assertAlmostEqual(seat["buyingExBond"], 30.0)

        s_all = L.build_summary(boards, exclude_bond=False)
        s_ex = L.build_summary(boards, exclude_bond=True)
        self.assertEqual(s_all["stockCount"], 2)
        self.assertEqual(s_ex["stockCount"], 1)
        self.assertAlmostEqual(s_all["totalNet"], 98.0)
        self.assertAlmostEqual(s_ex["totalNet"], 100.0)
        self.assertEqual(s_ex["activeSeat"]["name"], "席位A")
        self.assertAlmostEqual(s_ex["activeSeat"]["buying"], 30.0)


class SentimentTest(unittest.TestCase):
    def test_from_statistics(self):
        stats = {
            "seal_rate": 0.746, "limit_up_stock_count": 50, "touched_limit_up_stock_count": 67,
            "open_stock_count": 17,
            "page_boards": [{"board_level": "one", "stock_count": 40, "promotion_rate": None}],
            "exact_boards": [{"board_num": 3, "stock_count": 2}],
        }
        s = L.build_sentiment(stats, [{}] * 57, [{}] * 17, [{}] * 20)
        self.assertAlmostEqual(s["sealRate"], 0.746)
        self.assertEqual(s["limitUpCount"], 50)
        self.assertEqual(s["limitUpPoolCount"], 57)
        self.assertEqual(s["breakCount"], 17)
        self.assertEqual(s["downCount"], 20)
        self.assertEqual(s["touchedCount"], 67)
        self.assertEqual(s["pageBoards"][0]["boardLevel"], "one")
        self.assertEqual(s["exactBoards"][0]["boardNum"], 3)

    def test_fallback_from_pools(self):
        up = [{"continue_day_cnt": 1}, {"continue_day_cnt": 2}, {"continue_day_cnt": 3}]
        s = L.build_sentiment({}, up, [{}], [])
        self.assertEqual(s["limitUpCount"], 3)
        self.assertEqual(s["openCount"], 1)
        self.assertEqual(s["touchedCount"], 4)
        self.assertAlmostEqual(s["sealRate"], 0.75)
        self.assertEqual(s["exactBoards"], [{"boardNum": 3, "stockCount": 1}, {"boardNum": 2, "stockCount": 1}])
        empty = L.build_sentiment(None, [], [], [])
        self.assertIsNone(empty["sealRate"])
        self.assertEqual(empty["limitUpCount"], 0)


class HistoryTest(unittest.TestCase):
    def test_pick_recent_trading_days(self):
        cal = ["20261215", "20261216", "20261217", "20261218", "20261221"]
        self.assertEqual(L.pick_recent_trading_days(cal, "20261218", 3), ["20261216", "20261217", "20261218"])
        self.assertEqual(L.pick_recent_trading_days(cal, "20261218", 10), cal[:4])
        self.assertEqual(L.pick_recent_trading_days(cal, "20261218", 0), [])
        self.assertEqual(L.pick_recent_trading_days([], "20261218", 3), [])

    def test_upsert_history_day(self):
        days = [{"tradeDate": "2026-12-17", "totalNet": 1.0}, {"tradeDate": "2026-12-18", "totalNet": 2.0}]
        out = L.upsert_history_day(days, {"tradeDate": "2026-12-18", "totalNet": 3.0})
        self.assertEqual([d["tradeDate"] for d in out], ["2026-12-17", "2026-12-18"])
        self.assertEqual(out[1]["totalNet"], 3.0)
        out2 = L.upsert_history_day(out, {"tradeDate": "2026-12-16", "totalNet": 0.5})
        self.assertEqual([d["tradeDate"] for d in out2], ["2026-12-16", "2026-12-17", "2026-12-18"])

    def test_history_entry_from_payload(self):
        payload = {
            "tradeDate": "2026-12-18",
            "summary": {"stockCount": 72, "totalNet": 10.0, "orgNet": -2.0, "hotMoneyNet": 5.0, "seatCount": 15},
            "sentiment": {"limitUpCount": 50, "breakCount": 17, "downCount": 20, "sealRate": 0.746},
        }
        entry = L.history_entry_from_payload(payload)
        self.assertEqual(entry["tradeDate"], "2026-12-18")
        self.assertEqual(entry["stockCount"], 72)
        self.assertEqual(entry["limitUpCount"], 50)
        self.assertAlmostEqual(entry["sealRate"], 0.746)


class DepartmentSeatTest(unittest.TestCase):
    def test_classify_department(self):
        self.assertEqual(L.classify_department("深股通专用"), {"tag": "northbound", "label": "北向"})
        self.assertEqual(L.classify_department("沪股通专用")["tag"], "northbound")
        self.assertEqual(L.classify_department("机构专用")["tag"], "institution")
        self.assertEqual(L.classify_department("东方财富证券股份有限公司拉萨金融城南环路证券营业部")["tag"], "lhasa")
        self.assertEqual(L.classify_department("国泰海通证券股份有限公司上海松江区中山东路证券营业部")["tag"], "branch")
        self.assertEqual(L.classify_department("")["tag"], "branch")
        self.assertEqual(L.classify_department(None)["tag"], "branch")

    def test_group_departments(self):
        grouped = L.group_departments([
            {"name": "机构专用"}, {"name": "深股通专用"}, {"name": "机构专用"},
            {"name": ""}, {"name": "平安证券股份有限公司浙江分公司"},
        ])
        self.assertEqual([d["name"] for d in grouped], ["机构专用", "深股通专用", "平安证券股份有限公司浙江分公司"])
        self.assertEqual(grouped[0]["count"], 2)
        self.assertEqual(grouped[1]["tag"], "northbound")
        self.assertEqual(grouped[2]["tag"], "branch")

    def test_build_seat_detail_prefers_min_range(self):
        items = [
            {"range_days": 3, "buy_departments": [{"name": "深股通专用"}], "sell_departments": []},
            {"range_days": 1, "buy_departments": [{"name": "机构专用"}], "sell_departments": [{"name": "深股通专用"}]},
        ]
        detail = L.build_seat_detail(items)
        self.assertEqual(detail["rangeDays"], 1)
        self.assertEqual(detail["northbound"], {"buy": False, "sell": True})
        self.assertEqual(detail["buyDepartments"][0]["name"], "机构专用")
        self.assertIsNone(L.build_seat_detail([]))
        self.assertIsNone(L.build_seat_detail(None))

    def test_attach_and_meta(self):
        boards = L.build_boards(
            [raw_stock(ticker="000001", thscode="000001.SZ"), raw_stock(ticker="000002", thscode="000002.SZ")],
            [],
            [],
        )
        details = {
            "000001": {
                "rangeDays": 1,
                "buyDepartments": [{"name": "深股通专用", "tag": "northbound", "label": "北向", "count": 1}],
                "sellDepartments": [],
                "northbound": {"buy": True, "sell": False},
            },
            "000002": {
                "rangeDays": 1,
                "buyDepartments": [],
                "sellDepartments": [{"name": "机构专用", "tag": "institution", "label": "机构", "count": 1}],
                "northbound": {"buy": False, "sell": False},
            },
        }
        L.attach_seat_details(boards, details)
        meta = L.build_seat_detail_meta(boards, 20)
        self.assertEqual(meta, {
            "topN": 20, "covered": 2, "northboundCount": 1,
            "northboundBuyCount": 1, "northboundSellCount": 0,
        })
        self.assertTrue(boards["all"]["stocks"][0]["seatDetail"]["northbound"]["buy"])
        self.assertIn("seatDetail", boards["all"]["stocks"][1])


class LadderTest(unittest.TestCase):
    def _raw(self):
        return {
            "window": {"length": 2},
            "item": [
                {
                    "date": "2026-12-18",
                    "boards": {
                        "two_board": [
                            {"thscode": "000001.SZ", "ticker": "000001", "name": "甲", "board_num": 2, "seal_nextday": None},
                            {"thscode": "000002.SZ", "ticker": "000002", "name": "乙", "board_num": 2, "seal_nextday": None},
                        ],
                        "three_board": [
                            {"thscode": "000003.SZ", "ticker": "000003", "name": "丙", "board_num": 3, "seal_nextday": None},
                        ],
                        "four_board": [], "five_board": [], "six_board": [], "seven_over": [],
                    },
                },
                {
                    "date": "2026-12-17",
                    "boards": {
                        "two_board": [
                            {"thscode": "000004.SZ", "ticker": "000004", "name": "丁", "board_num": 2, "seal_nextday": True},
                            {"thscode": "000005.SZ", "ticker": "000005", "name": "戊", "board_num": 2, "seal_nextday": False},
                        ],
                        "three_board": [], "four_board": [], "five_board": [], "six_board": [], "seven_over": [],
                    },
                },
            ],
        }

    def test_build_ladder(self):
        ladder = L.build_ladder(self._raw(), "2026-12-18")
        self.assertEqual(ladder["windowLength"], 2)
        self.assertEqual([d["tradeDate"] for d in ladder["days"]], ["2026-12-17", "2026-12-18"])
        d17, d18 = ladder["days"]
        self.assertEqual(d17["total"], 2)
        self.assertEqual(d17["maxBoard"], 2)
        self.assertAlmostEqual(d17["promotionRate"], 0.5)
        self.assertEqual(d18["total"], 3)
        self.assertEqual(d18["maxBoard"], 3)
        self.assertEqual(d18["counts"]["2"], 2)
        self.assertEqual(d18["counts"]["3"], 1)
        self.assertIsNone(d18["promotionRate"])
        self.assertEqual([b["boardNum"] for b in ladder["today"]["boards"]], [3, 2])
        self.assertEqual(ladder["today"]["maxBoard"], 3)
        self.assertEqual([s["name"] for s in ladder["today"]["boards"][1]["stocks"]], ["甲", "乙"])

    def test_build_ladder_missing(self):
        self.assertIsNone(L.build_ladder(None, "2026-12-18"))
        ladder = L.build_ladder(self._raw(), "2026-12-21")
        self.assertIsNone(ladder["today"])
        self.assertEqual(len(ladder["days"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
