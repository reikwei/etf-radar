"""阶段 2：指标计算单元测试（stdlib unittest，无第三方依赖）。

运行：python -m unittest discover -s scripts/tests -v
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import calc_indicators as C  # noqa: E402
import etf_universe as U  # noqa: E402


class TradingTimeTest(unittest.TestCase):
    def test_trading_minutes_elapsed(self):
        cases = [
            ((9, 25), 0),
            ((9, 30), 0),
            ((9, 35), 5),
            ((10, 30), 60),
            ((11, 29), 119),
            ((11, 30), 120),
            ((12, 0), 120),
            ((13, 0), 120),
            ((13, 1), 121),
            ((13, 30), 150),
            ((14, 0), 180),
            ((14, 59), 239),
            ((15, 0), 240),
            ((15, 30), 240),
        ]
        for (hour, minute), expected in cases:
            with self.subTest(time=f"{hour:02d}:{minute:02d}"):
                self.assertEqual(C.trading_minutes_elapsed(hour, minute), expected)

    def test_market_status(self):
        self.assertEqual(C.market_status(9, 29), "pre_open")
        self.assertEqual(C.market_status(9, 30), "trading")
        self.assertEqual(C.market_status(11, 29), "trading")
        self.assertEqual(C.market_status(11, 30), "lunch_break")
        self.assertEqual(C.market_status(12, 59), "lunch_break")
        self.assertEqual(C.market_status(13, 0), "trading")
        self.assertEqual(C.market_status(14, 59), "trading")
        self.assertEqual(C.market_status(15, 0), "closed")
        self.assertEqual(C.market_status(10, 0, is_trading_day=False), "non_trading")

    def test_is_in_fetch_window(self):
        self.assertFalse(C.is_in_fetch_window(9, 29))
        self.assertTrue(C.is_in_fetch_window(9, 30))
        self.assertTrue(C.is_in_fetch_window(11, 30))
        self.assertFalse(C.is_in_fetch_window(11, 31))
        self.assertFalse(C.is_in_fetch_window(12, 0))
        self.assertFalse(C.is_in_fetch_window(12, 59))
        self.assertTrue(C.is_in_fetch_window(13, 0))
        self.assertTrue(C.is_in_fetch_window(15, 0))
        self.assertTrue(C.is_in_fetch_window(15, 3))  # 收盘后 5 分钟缓冲
        self.assertFalse(C.is_in_fetch_window(15, 6))
        self.assertFalse(C.is_in_fetch_window(20, 0))
        # 收盘缓冲区（生产使用 SESSION_BUFFER_END_MINUTES=30，容忍 Actions 定时延迟）
        self.assertTrue(C.is_in_fetch_window(15, 20, U.SESSION_BUFFER_END_MINUTES))
        self.assertFalse(C.is_in_fetch_window(15, 31, U.SESSION_BUFFER_END_MINUTES))

    def test_window_factor(self):
        self.assertEqual(C.window_factor(9, 30), 1.8)
        self.assertEqual(C.window_factor(9, 34), 1.8)
        self.assertEqual(C.window_factor(9, 35), 1.3)
        self.assertEqual(C.window_factor(9, 59), 1.3)
        self.assertEqual(C.window_factor(10, 0), 1.0)
        self.assertEqual(C.window_factor(11, 0), 1.0)
        self.assertEqual(C.window_factor(13, 0), 1.8)
        self.assertEqual(C.window_factor(13, 4), 1.8)
        self.assertEqual(C.window_factor(13, 5), 1.0)
        self.assertEqual(C.window_factor(14, 29), 1.0)
        self.assertEqual(C.window_factor(14, 30), 1.2)
        self.assertEqual(C.window_factor(14, 59), 1.2)
        self.assertEqual(C.window_factor(15, 0), 1.0)


class SurgeTest(unittest.TestCase):
    def test_classify_surge_thresholds(self):
        self.assertEqual(C.classify_surge(0.0), (0, "正常"))
        self.assertEqual(C.classify_surge(1.49), (0, "正常"))
        self.assertEqual(C.classify_surge(1.5), (1, "温和放量"))
        self.assertEqual(C.classify_surge(2.49), (1, "温和放量"))
        self.assertEqual(C.classify_surge(2.5), (2, "显著爆量"))
        self.assertEqual(C.classify_surge(3.99), (2, "显著爆量"))
        self.assertEqual(C.classify_surge(4.0), (3, "极端爆量"))
        self.assertEqual(C.classify_surge(None), (0, "正常"))

    def test_compute_burst_ratio(self):
        # 20 日日均 48 亿 → 每分钟 0.2 亿 → 5 分钟基准 1 亿
        self.assertAlmostEqual(C.compute_burst_ratio(1.0, 48.0, 5, 10, 0), 1.0)  # 盘中 factor=1.0
        self.assertAlmostEqual(C.compute_burst_ratio(2.0, 48.0, 5, 10, 0), 2.0)
        # 开盘首 5 分钟 factor=1.8
        self.assertAlmostEqual(C.compute_burst_ratio(1.8, 48.0, 5, 9, 30), 1.0)
        # 尾盘 factor=1.2
        self.assertAlmostEqual(C.compute_burst_ratio(1.2, 48.0, 5, 14, 30), 1.0)
        # 间隔 10 分钟：基准 2 亿
        self.assertAlmostEqual(C.compute_burst_ratio(2.0, 48.0, 10, 10, 0), 1.0)
        # 间隔为 0 时按 1 分钟下限：基准 0.2 亿
        self.assertAlmostEqual(C.compute_burst_ratio(1.0, 48.0, 0, 10, 0), 5.0)
        # 异常输入
        self.assertEqual(C.compute_burst_ratio(1.0, 0.0, 5, 10, 0), 0.0)
        self.assertEqual(C.compute_burst_ratio(-3.0, 48.0, 5, 10, 0), 0.0)


class NetInflowTest(unittest.TestCase):
    def test_estimate_net_inflow_extremes(self):
        # 涨 2% 且收在最高价 → 方向项与位置项均为 1 → 强度 1 → 成交额 * 0.35
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 2.0, last=10.5, high=10.5, low=10.0), 35.0)
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, -2.0, last=10.0, high=10.5, low=10.0), -35.0)
        # 超出 ±2% 时方向项裁剪到 ±1（同时收在最高/最低 → 位置项也为 ±1）
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 9.0, 10.5, 10.5, 10.0), 35.0)
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, -9.0, 10.0, 10.5, 10.0), -35.0)
        # 一字板（high == low）时位置项为 0，仅剩方向项：0.35 × 0.6 × 1 = 0.21
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 9.0, 10.0, 10.0, 10.0), 21.0)

    def test_estimate_net_inflow_position_only(self):
        # 平盘但收在日内最高 → 仅位置项 0.4
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 0.0, 10.0, 10.0, 9.0), 14.0)
        # 平盘且收在日内最低 → -0.4
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 0.0, 9.0, 10.0, 9.0), -14.0)
        # 一字板（high == low）→ 位置项为 0
        self.assertAlmostEqual(C.estimate_net_inflow(100.0, 1.0, 10.0, 10.0, 10.0), 100.0 * 0.35 * 0.6 * 0.5)

    def test_estimate_net_inflow_guards(self):
        self.assertEqual(C.estimate_net_inflow(0.0, 2.0, 10.0, 10.0, 9.0), 0.0)
        self.assertEqual(C.estimate_net_inflow(100.0, None), 0.0)


class VolumeMetricsTest(unittest.TestCase):
    def test_average_last(self):
        self.assertEqual(C.average_last([1, 2, 3, None, 4], 2), 3.5)
        self.assertEqual(C.average_last([5], 20), 5.0)
        self.assertIsNone(C.average_last([None, None], 5))
        self.assertIsNone(C.average_last([], 5))

    def test_avg20_turnover(self):
        history = [float(i) for i in range(1, 26)]  # 1..25，最近 20 个为 6..25，均值 15.5
        self.assertAlmostEqual(C.avg20_turnover(history), 15.5)
        self.assertAlmostEqual(C.avg20_turnover([10, 20, 30]), 20.0)  # 不足 20 日用可用天数

    def test_compute_volume_ratio(self):
        hist = [2400.0] * 5  # 万股：过去 5 日日均 2400 万股 → 每分钟 10 万股
        self.assertAlmostEqual(C.compute_volume_ratio(600.0, hist, 60), 1.0)
        self.assertAlmostEqual(C.compute_volume_ratio(1200.0, hist, 60), 2.0)
        # 只取最近 5 日
        hist_extra = [999999.0, 2400.0, 2400.0, 2400.0, 2400.0, 2400.0]
        self.assertAlmostEqual(C.compute_volume_ratio(600.0, hist_extra, 60), 1.0)
        # 已开市 0 分钟按 1 分钟下限
        self.assertAlmostEqual(C.compute_volume_ratio(10.0, hist, 0), 1.0)
        # 异常输入
        self.assertIsNone(C.compute_volume_ratio(0.0, hist, 60))
        self.assertIsNone(C.compute_volume_ratio(None, hist, 60))
        self.assertIsNone(C.compute_volume_ratio(600.0, [], 60))
        self.assertIsNone(C.compute_volume_ratio(600.0, [0.0], 60))

    def test_compute_pace_ratio(self):
        # 20 日均 240 亿：120 分钟预期 120 亿，240 分钟预期 240 亿
        self.assertAlmostEqual(C.compute_pace_ratio(120.0, 240.0, 120), 1.0)
        self.assertAlmostEqual(C.compute_pace_ratio(240.0, 240.0, 120), 2.0)
        self.assertAlmostEqual(C.compute_pace_ratio(240.0, 240.0, 240), 1.0)
        self.assertAlmostEqual(C.compute_pace_ratio(1.0, 240.0, 0), 1.0)  # 0 分钟按 1 分钟下限
        self.assertEqual(C.compute_pace_ratio(100.0, 0.0, 100), 0.0)
        self.assertEqual(C.compute_pace_ratio(None, 240.0, 100), 0.0)


class RadarTest(unittest.TestCase):
    def test_normalize_piecewise(self):
        curve = U.VOLUME_STRENGTH_CURVE
        self.assertEqual(C.normalize_piecewise(0.5, curve), 0.0)
        self.assertAlmostEqual(C.normalize_piecewise(0.7, curve), 0.0)
        self.assertAlmostEqual(C.normalize_piecewise(1.0, curve), 0.3)
        self.assertAlmostEqual(C.normalize_piecewise(1.25, curve), 0.45)
        self.assertAlmostEqual(C.normalize_piecewise(2.0, curve), 0.75)
        self.assertAlmostEqual(C.normalize_piecewise(3.5, curve), 1.0)
        self.assertAlmostEqual(C.normalize_piecewise(9.9, curve), 1.0)

    def test_normalize_signed(self):
        self.assertAlmostEqual(C.normalize_signed(0.0, 0.1), 0.5)
        self.assertAlmostEqual(C.normalize_signed(0.1, 0.1), 1.0)
        self.assertAlmostEqual(C.normalize_signed(-0.1, 0.1), 0.0)
        self.assertAlmostEqual(C.normalize_signed(0.5, 0.1), 1.0)
        self.assertAlmostEqual(C.normalize_signed(-0.5, 0.1), 0.0)
        self.assertAlmostEqual(C.normalize_signed(0.05, 0.1), 0.75)

    def test_radar_level_boundaries(self):
        cases = [
            (0, "低迷"), (30, "低迷"), (30.1, "观望"), (50, "观望"),
            (50.1, "活跃"), (70, "活跃"), (70.1, "爆量"), (85, "爆量"),
            (85.1, "极热"), (100, "极热"),
        ]
        for score, label in cases:
            with self.subTest(score=score):
                self.assertEqual(C.radar_level(score), label)

    def test_compute_radar_all_max(self):
        items = [{"turnover": 100.0, "surge_level": 3, "pct": 2.0, "est_net_inflow": 10.0}]
        radar = C.compute_radar(items, total_turnover=100.0, total_est_net=10.0, pace_ratio=4.0)
        self.assertAlmostEqual(radar["components"]["volumeStrength"], 1.0)
        self.assertAlmostEqual(radar["components"]["burstBreadth"], 1.0)
        self.assertAlmostEqual(radar["components"]["flowIntensity"], 1.0)
        self.assertAlmostEqual(radar["components"]["priceMomentum"], 1.0)
        self.assertAlmostEqual(radar["components"]["flowBreadth"], 1.0)
        self.assertEqual(radar["score"], 100.0)
        self.assertEqual(radar["level"], "极热")

    def test_compute_radar_all_min(self):
        items = [{"turnover": 100.0, "surge_level": 0, "pct": -2.0, "est_net_inflow": -10.0}]
        radar = C.compute_radar(items, 100.0, -10.0, 0.5)
        self.assertEqual(radar["components"]["volumeStrength"], 0.0)
        self.assertEqual(radar["components"]["burstBreadth"], 0.0)
        self.assertEqual(radar["components"]["flowIntensity"], 0.0)
        self.assertEqual(radar["components"]["priceMomentum"], 0.0)
        self.assertEqual(radar["components"]["flowBreadth"], 0.0)
        self.assertEqual(radar["score"], 0.0)
        self.assertEqual(radar["level"], "低迷")

    def test_compute_radar_mixed(self):
        items = [
            {"turnover": 75.0, "surge_level": 2, "pct": 1.0, "est_net_inflow": 3.0},
            {"turnover": 25.0, "surge_level": 0, "pct": -1.0, "est_net_inflow": -1.0},
        ]
        radar = C.compute_radar(items, 100.0, 2.0, 1.0)
        self.assertAlmostEqual(radar["components"]["burstBreadth"], 0.525)
        self.assertAlmostEqual(radar["components"]["flowBreadth"], 0.5)
        self.assertAlmostEqual(radar["components"]["flowIntensity"], 0.6)
        self.assertAlmostEqual(radar["components"]["priceMomentum"], 0.6667, places=4)
        self.assertAlmostEqual(radar["components"]["volumeStrength"], 0.3)
        expected_score = 0.3 * 30 + 0.525 * 20 + 0.6 * 20 + 0.6667 * 15 + 0.5 * 15
        self.assertAlmostEqual(radar["score"], round(expected_score, 1), places=1)

    def test_compute_radar_empty(self):
        radar = C.compute_radar([], 0.0, 0.0, 0.0)
        self.assertEqual(radar["score"], 0.0)
        self.assertEqual(radar["level"], "低迷")


class AggregationTest(unittest.TestCase):
    def _items(self):
        return [
            {"group_key": "hs300", "turnover": 60.0, "avg20_turnover": 50.0, "est_net_inflow": 6.0, "pct": 1.0, "surge_level": 2},
            {"group_key": "hs300", "turnover": 20.0, "avg20_turnover": 30.0, "est_net_inflow": -2.0, "pct": -0.5, "surge_level": 0},
            {"group_key": "star50", "turnover": 20.0, "avg20_turnover": 20.0, "est_net_inflow": -4.0, "pct": 2.0, "surge_level": 1},
        ]

    def test_aggregate_groups(self):
        groups = C.aggregate_groups(self._items(), elapsed_minutes=240)
        self.assertEqual(len(groups), len(U.GROUPS))
        by_key = {g["key"]: g for g in groups}
        hs = by_key["hs300"]
        self.assertEqual(hs["name"], "沪深300")
        self.assertEqual(hs["etfCount"], 2)
        self.assertAlmostEqual(hs["turnover"], 80.0)
        self.assertAlmostEqual(hs["avg20Turnover"], 80.0)
        self.assertAlmostEqual(hs["shareTurnover"], 0.8)
        self.assertAlmostEqual(hs["estNetInflow"], 4.0)
        self.assertAlmostEqual(hs["shareNetInflow"], 4.0 / 12.0, places=5)  # 结果保留 6 位小数
        self.assertAlmostEqual(hs["weightedPct"], (60 * 1.0 + 20 * -0.5) / 80.0)
        self.assertAlmostEqual(hs["paceRatio"], 1.0)
        self.assertEqual(hs["surgeCount"], 1)
        self.assertEqual(hs["upCount"], 1)
        self.assertEqual(hs["downCount"], 1)
        # 无数据的空分组保留且数值为 0
        empty = by_key["csi500"]
        self.assertEqual(empty["etfCount"], 0)
        self.assertEqual(empty["turnover"], 0.0)
        self.assertEqual(empty["paceRatio"], 0.0)

    def test_aggregate_groups_intraday_pace(self):
        groups = C.aggregate_groups(self._items(), elapsed_minutes=120)
        self.assertAlmostEqual(groups[0]["paceRatio"], 2.0)  # 80 亿 / (80 亿 × 120/240)

    def test_aggregate_market_summary(self):
        summary = C.aggregate_market_summary(self._items(), elapsed_minutes=240)
        self.assertAlmostEqual(summary["totalTurnover"], 100.0)
        self.assertAlmostEqual(summary["totalEstNetInflow"], 0.0)
        self.assertAlmostEqual(summary["avg20TotalTurnover"], 100.0)
        self.assertAlmostEqual(summary["paceRatio"], 1.0)
        self.assertEqual(summary["upCount"], 2)
        self.assertEqual(summary["downCount"], 1)
        self.assertEqual(summary["flatCount"], 0)
        self.assertEqual(summary["surgeCount"], 2)
        self.assertEqual(summary["elapsedMinutes"], 240)
        self.assertEqual(summary["totalMinutes"], 240)

    def test_aggregate_empty(self):
        summary = C.aggregate_market_summary([], 0)
        self.assertEqual(summary["totalTurnover"], 0.0)
        self.assertEqual(summary["paceRatio"], 0.0)


class UniverseTest(unittest.TestCase):
    def test_universe_integrity(self):
        self.assertEqual(len(U.ETF_UNIVERSE), 25)
        self.assertEqual(len(set(U.ALL_THSCODES)), 25)
        self.assertEqual(len(U.GROUPS), 9)
        self.assertEqual(sum(U.RADAR_WEIGHTS.values()), 100)
        for etf in U.ETF_UNIVERSE:
            self.assertIn(etf["group_key"], U.GROUP_NAME_BY_KEY)
            self.assertTrue(etf["thscode"].endswith((".SH", ".SZ")))
            self.assertEqual(etf["code"], etf["thscode"].split(".")[0])
        used = {e["group_key"] for e in U.ETF_UNIVERSE}
        self.assertEqual(used, set(U.GROUP_NAME_BY_KEY))


class MockPayloadTest(unittest.TestCase):
    MOCK_PATH = PROJECT_ROOT / "public" / "data" / "latest.json"

    @unittest.skipUnless(MOCK_PATH.exists(), "尚未生成 Mock 数据（运行 python scripts/gen_mock.py）")
    def test_mock_payload_contract(self):
        data = json.loads(self.MOCK_PATH.read_text(encoding="utf-8"))
        required_top = {
            "schemaVersion", "generatedAt", "tradingDate", "marketStatus", "isMock",
            "radar", "marketSummary", "broadGroupStats", "intradaySeries", "etfList",
        }
        self.assertTrue(required_top.issubset(data.keys()))
        self.assertEqual(data["schemaVersion"], 1)
        self.assertEqual(len(data["etfList"]), 25)
        self.assertEqual(len(data["broadGroupStats"]), 9)
        self.assertEqual(len(data["intradaySeries"]["samples"]), 48)
        self.assertIn(data["marketStatus"], {"pre_open", "trading", "lunch_break", "closed", "non_trading"})
        self.assertTrue(0 <= data["radar"]["score"] <= 100)

        for etf in data["etfList"]:
            for key in (
                "code", "thscode", "name", "groupKey", "groupName", "last", "pct",
                "turnover", "turnoverShare", "avg20Turnover", "paceRatio",
                "volumeRatio", "burstRatio", "surgeLevel", "surgeLabel",
                "estNetInflow", "sparkline",
            ):
                self.assertIn(key, etf, f"etf {etf.get('code')} 缺少字段 {key}")
            self.assertEqual(etf["surgeLabel"], U.SURGE_LABELS[etf["surgeLevel"]])
            self.assertGreaterEqual(len(etf["sparkline"]), 2)

        total = sum(e["turnover"] for e in data["etfList"])
        self.assertAlmostEqual(total, data["marketSummary"]["totalTurnover"], places=2)
        sample_keys = {"t", "turnoverDelta", "avg20Delta", "burstRatio", "cumTurnover", "expectedCum", "radarScore"}
        for sample in data["intradaySeries"]["samples"]:
            self.assertTrue(sample_keys.issubset(sample.keys()))


if __name__ == "__main__":
    unittest.main(verbosity=2)

