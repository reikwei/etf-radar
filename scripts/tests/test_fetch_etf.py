"""fetch_etf 核心计算逻辑的离线单元测试（不访问网络）。

运行：python -m unittest discover -s scripts/tests -v
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import etf_universe as U  # noqa: E402
import fetch_etf as F  # noqa: E402

BEIJING = timezone(timedelta(hours=8))


def make_snapshot(scale: float = 1.0):
    snapshot = {}
    for i, etf in enumerate(U.ETF_UNIVERSE):
        snapshot[etf["thscode"]] = {
            "thscode": etf["thscode"],
            "ticker": etf["code"],
            "last_price": 2.0 + i * 0.01,
            "open_price": 2.0,
            "high_price": 2.1,
            "low_price": 1.95,
            "prev_price": 2.0,
            "price_change_ratio_pct": 1.0 + i * 0.02,
            "volume": 1_000_000 * (i + 1),
            "turnover": 1e8 * (1 + i * 0.1) * scale,
        }
    return snapshot


def make_history(days: int = 20):
    history = {}
    for i, etf in enumerate(U.ETF_UNIVERSE):
        bars = []
        for d in range(days):
            day = (datetime(2025, 11, 1, tzinfo=BEIJING) + timedelta(days=d)).strftime("%Y-%m-%d")
            bars.append({
                "date": day,
                "open": 2.0,
                "high": 2.1,
                "low": 1.95,
                "close": 2.0,
                "volume": 1_000_000 * (i + 1),
                "turnover": 1e8 * (1 + i * 0.1),
            })
        history[etf["thscode"]] = bars
    return history


SH_INDEX = {"code": U.SH_INDEX_THSCODE, "name": U.SH_INDEX_NAME, "last": 3800.0, "pct": 0.5}


class BuildMarketDataTest(unittest.TestCase):
    def test_first_sample(self):
        now = datetime(2025, 12, 15, 10, 0, tzinfo=BEIJING)  # 已开市 30 分钟
        latest, intraday = F.build_market_data(
            now, make_snapshot(), make_history(), {"samples": []}, SH_INDEX
        )
        self.assertEqual(latest["schemaVersion"], 1)
        self.assertFalse(latest["isMock"])
        self.assertEqual(latest["tradingDate"], "2025-12-15")
        self.assertEqual(latest["marketStatus"], "trading")
        self.assertEqual(len(latest["etfList"]), 25)
        self.assertEqual(len(latest["broadGroupStats"]), 9)
        self.assertEqual(latest["marketSummary"]["elapsedMinutes"], 30)
        self.assertEqual(latest["marketSummary"]["shIndex"]["last"], 3800.0)
        self.assertEqual(len(intraday["samples"]), 1)

        first = latest["etfList"][0]
        # 成交额最大的是最后一只（1 + 24*0.1 = 3.4 亿），avg20 = 3.4 亿
        self.assertEqual(first["thscode"], U.ETF_UNIVERSE[-1]["thscode"])
        self.assertAlmostEqual(first["avg20Turnover"], 3.4, places=2)
        # pace = 3.4 / (3.4 × 30/240) = 8.0
        self.assertAlmostEqual(first["paceRatio"], 8.0, places=2)
        # 首个采样：增量 = 全部成交额，30 分钟基准 → 8.0，且 10:00 时段系数 1.0
        self.assertAlmostEqual(first["burstRatio"], 8.0, places=2)
        self.assertEqual(first["surgeLevel"], 3)
        self.assertGreaterEqual(len(first["sparkline"]), 2)
        total = sum(e["turnover"] for e in latest["etfList"])
        self.assertAlmostEqual(first["turnoverShare"], first["turnover"] / total, places=5)

        sample = latest["intradaySeries"]["samples"][0]
        self.assertEqual(set(sample.keys()), set(F.INTRADAY_PUBLIC_FIELDS))
        self.assertEqual(sample["t"], "10:00")
        self.assertAlmostEqual(
            sample["expectedCum"], latest["marketSummary"]["avg20TotalTurnover"] * 30 / 240, places=2
        )

    def test_second_sample_uses_previous_state(self):
        now1 = datetime(2025, 12, 15, 10, 0, tzinfo=BEIJING)
        _, intraday1 = F.build_market_data(now1, make_snapshot(), make_history(), {"samples": []}, SH_INDEX)

        now2 = datetime(2025, 12, 15, 10, 5, tzinfo=BEIJING)  # 已开市 35 分钟
        latest2, intraday2 = F.build_market_data(
            now2, make_snapshot(scale=1.01), make_history(), intraday1, SH_INDEX
        )
        self.assertEqual(len(intraday2["samples"]), 2)
        self.assertEqual(intraday2["samples"][-1]["t"], "10:05")
        # 第二次采样的 Sparkline 应包含 2 个价格点
        self.assertEqual(len(latest2["etfList"][0]["sparkline"]), 2)
        sample = intraday2["samples"][-1]
        # 增量应严格小于累计成交额（相对上一采样点计算）
        self.assertLess(sample["turnoverDelta"], sample["cumTurnover"])
        self.assertGreater(sample["turnoverDelta"], 0)
        self.assertEqual(sample["elapsedMinutes"], 35)

    def test_explicit_trade_date_excludes_same_day_history_bar(self):
        # 休市日 --force 联调：快照对应 2025-12-19（周五），历史缓存里也含 12-19 那根完整 bar，
        # 计算 20 日均线时必须把它排除，避免重复计入
        now = datetime(2025, 12, 21, 16, 0, tzinfo=BEIJING)  # 周日
        history = {}
        for etf in U.ETF_UNIVERSE:
            bars = []
            for d in range(20):
                day = (datetime(2025, 11, 30, tzinfo=BEIJING) + timedelta(days=d)).strftime("%Y-%m-%d")
                bars.append({
                    "date": day, "open": 2.0, "high": 2.1, "low": 1.95, "close": 2.0,
                    "volume": 1_000_000, "turnover": 10e8 if d == 19 else 1e8,  # 12-19 那根特别大
                })
            history[etf["thscode"]] = bars

        latest, intraday = F.build_market_data(
            now, make_snapshot(), history, {"samples": []}, SH_INDEX, trade_date="2025-12-19"
        )
        first = latest["etfList"][0]
        self.assertAlmostEqual(first["avg20Turnover"], 1.0, places=4)  # 仅 12-19 之前的 19 根
        self.assertEqual(latest["tradingDate"], "2025-12-19")
        self.assertEqual(latest["marketStatus"], "non_trading")  # 周日强制运行，非交易日
        self.assertEqual(intraday["date"], "2025-12-19")

    def test_duplicate_minute_replaces_previous_sample(self):
        now1 = datetime(2025, 12, 15, 10, 0, tzinfo=BEIJING)
        _, intraday1 = F.build_market_data(now1, make_snapshot(), make_history(), {"samples": []}, SH_INDEX)

        latest2, intraday2 = F.build_market_data(
            now1, make_snapshot(scale=1.02), make_history(), intraday1, SH_INDEX
        )
        # 同一分钟重复运行：替换而非追加
        self.assertEqual(len(intraday2["samples"]), 1)
        self.assertEqual(len(latest2["intradaySeries"]["samples"]), 1)
        self.assertEqual(intraday2["samples"][0]["t"], "10:00")

    def test_missing_snapshot_skips_etf(self):
        snapshot = make_snapshot()
        removed = U.ALL_THSCODES[0]
        snapshot.pop(removed)
        latest, _ = F.build_market_data(
            datetime(2025, 12, 15, 10, 0, tzinfo=BEIJING),
            snapshot,
            make_history(),
            {"samples": []},
            SH_INDEX,
        )
        self.assertEqual(len(latest["etfList"]), 24)
        self.assertNotIn(removed, [e["thscode"] for e in latest["etfList"]])

    def test_empty_snapshot_raises(self):
        from ths_client import ThsApiError

        with self.assertRaises(ThsApiError):
            F.build_market_data(
                datetime(2025, 12, 15, 10, 0, tzinfo=BEIJING), {}, make_history(), {"samples": []}, SH_INDEX
            )


class ParseShIndexTest(unittest.TestCase):
    def test_parse_sh_index(self):
        data = {
            "timestamp": 1,
            "item": [{
                "thscode": "000001.SH",
                "last_price": 3827.56,
                "prev_price": 3800.0,
                "price_change_ratio_pct": 0.726,
            }],
        }
        parsed = F.parse_sh_index(data)
        self.assertEqual(parsed["code"], "000001.SH")
        self.assertEqual(parsed["last"], 3827.56)
        self.assertEqual(parsed["pct"], 0.73)

    def test_parse_sh_index_fallback_and_empty(self):
        parsed = F.parse_sh_index({"item": [{"last_price": 100.0, "prev_price": 80.0}]})
        self.assertAlmostEqual(parsed["pct"], 25.0)
        empty = F.parse_sh_index({"item": []})
        self.assertIsNone(empty["last"])
        self.assertIsNone(empty["pct"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
