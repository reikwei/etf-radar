"""生成演示用 Mock 数据（public/data/latest.json）。

- 完全由本地随机种子生成，不依赖任何外部接口；
- 指标口径直接复用 calc_indicators.py，确保 Mock 与真实数据同构。
用法：python scripts/gen_mock.py
"""
from __future__ import annotations

import json
import math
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

import calc_indicators as C  # noqa: E402
import etf_universe as U  # noqa: E402

BEIJING = timezone(timedelta(hours=8))
SEED = 20251215
MOCK_SH_INDEX_LAST = 3827.56

# 各分组“全天基准成交额”（亿元），用于生成合理的 Mock 规模
GROUP_BASE_TURNOVER = {
    "hs300": 56.0,
    "sse50": 14.0,
    "csi500": 13.0,
    "csi1000": 22.0,
    "csi_a500": 17.0,
    "chinext": 28.0,
    "star50": 22.0,
    "csi2000": 4.0,
    "sse_index": 5.0,
}


def build_bucket_ends() -> List[int]:
    """48 个 5 分钟采样点（以分钟计的结束时刻）：09:35..11:30、13:05..15:00。"""
    ends: List[int] = []
    ends.extend(range(9 * 60 + 35, 11 * 60 + 30 + 1, 5))
    ends.extend(range(13 * 60 + 5, 15 * 60 + 1, 5))
    return ends


def minute_label(total_minutes: int) -> str:
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def u_shaped_profile(n: int) -> List[float]:
    """日内成交额 U 型分布（开盘/尾盘高、午间低），归一化到和为 1。"""
    raw: List[float] = []
    for i in range(n):
        u = (i + 1) / n
        raw.append(0.6 + 1.5 * math.exp(-4.0 * u) + 0.9 * math.exp(-4.0 * (1.0 - u)))
    total = sum(raw)
    return [w / total for w in raw]


def build_profiles(rng: random.Random) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for etf in U.ETF_UNIVERSE:
        counts[etf["group_key"]] = counts.get(etf["group_key"], 0) + 1

    profiles: List[Dict[str, Any]] = []
    for etf in U.ETF_UNIVERSE:
        group_base = GROUP_BASE_TURNOVER.get(etf["group_key"], 10.0)
        per_etf_base = group_base / counts[etf["group_key"]] * rng.uniform(0.6, 1.5)
        avg20 = per_etf_base * rng.uniform(0.85, 1.15)
        pace = 1.12 * rng.uniform(0.82, 1.22)
        profiles.append({
            "etf": etf,
            "avg20": avg20,
            "turnover": avg20 * pace,
            "prev_close": round(rng.uniform(0.8, 4.8), 3),
            "pct": max(-2.5, min(3.0, 0.25 + rng.gauss(0.0, 0.95))),
            # 固定让一只 ETF 出现“极端爆量”，便于演示全部徽章
            "force_extreme": etf["code"] == "510330",
        })
    return profiles


def simulate_profile(
    rng: random.Random,
    profile: Dict[str, Any],
    base_weights: List[float],
    ends: List[int],
) -> Dict[str, Any]:
    """模拟单只 ETF 的分时成交额增量与价格路径。"""
    n = len(ends)
    weights = list(base_weights)

    # 约 38% 的 ETF 在盘中/午后出现一次瞬时放量；指定 ETF 强制“极端爆量”
    if profile.get("force_extreme"):
        candidates = list(range(3, 20)) + list(range(25, 38))
        weights[rng.choice(candidates)] *= rng.uniform(4.6, 5.4)
    elif rng.random() < 0.38:
        candidates = list(range(3, 20)) + list(range(25, 38))
        idx = rng.choice(candidates)
        weights[idx] *= rng.uniform(2.0, 4.5)

    total_w = sum(weights)
    day_total = profile["turnover"]
    deltas = [day_total * w / total_w for w in weights]
    cums: List[float] = []
    acc = 0.0
    for d in deltas:
        acc += d
        cums.append(acc)

    prev_close = profile["prev_close"]
    pct = profile["pct"]
    open_gap = rng.uniform(-0.35, 0.35)
    start = prev_close * (1.0 + open_gap / 100.0)
    end = prev_close * (1.0 + pct / 100.0)
    noise_scale = prev_close * (0.0025 + abs(pct) / 100.0 * 0.35)
    path: List[float] = []
    for i in range(n):
        frac = (i + 1) / n
        base = start + (end - start) * frac
        noise = rng.gauss(0.0, 1.0) * noise_scale * (0.35 + 0.65 * math.sin(math.pi * frac))
        path.append(max(prev_close * 0.5, base + noise))
    path[-1] = end
    return {"deltas": deltas, "cums": cums, "path": path}


def generate() -> Dict[str, Any]:
    rng = random.Random(SEED)
    ends = build_bucket_ends()
    n = len(ends)
    base_weights = u_shaped_profile(n)
    profiles = build_profiles(rng)
    for p in profiles:
        p["sim"] = simulate_profile(rng, p, base_weights, ends)
        p["sim"]["bursts"] = []
        p["sim"]["levels"] = []

    total_avg20 = sum(p["avg20"] for p in profiles)

    # ---------------- 逐采样点：市场级分时序列 + 逐点雷达分 ----------------
    samples: List[Dict[str, Any]] = []
    for idx, end_minute in enumerate(ends):
        hour, minute = divmod(end_minute, 60)
        start_hour, start_min = divmod(end_minute - 5, 60)
        elapsed = C.trading_minutes_elapsed(hour, minute)

        delta_total = 0.0
        cum_total = 0.0
        bucket_items: List[Dict[str, Any]] = []
        for p in profiles:
            sim = p["sim"]
            delta = sim["deltas"][idx]
            cum = sim["cums"][idx]
            path = sim["path"]
            price = path[idx]
            prev_close = p["prev_close"]
            pct_t = (price - prev_close) / prev_close * 100.0
            high_t = max(path[: idx + 1])
            low_t = min(path[: idx + 1])
            est = C.estimate_net_inflow(cum, pct_t, price, high_t, low_t)
            burst = C.compute_burst_ratio(delta, p["avg20"], 5.0, start_hour, start_min)
            level, _ = C.classify_surge(burst)
            sim["bursts"].append(burst)
            sim["levels"].append(level)
            delta_total += delta
            cum_total += cum
            bucket_items.append({
                "turnover": cum,
                "surge_level": level,
                "pct": pct_t,
                "est_net_inflow": est,
            })

        total_net = sum(it["est_net_inflow"] for it in bucket_items)
        pace = C.compute_pace_ratio(cum_total, total_avg20, elapsed)
        radar_t = C.compute_radar(bucket_items, cum_total, total_net, pace)
        expected_cum = total_avg20 * elapsed / U.TOTAL_TRADING_MINUTES
        burst_total = C.compute_burst_ratio(delta_total, total_avg20, 5.0, start_hour, start_min)
        samples.append({
            "t": minute_label(end_minute),
            "turnoverDelta": round(delta_total, 4),
            "avg20Delta": round(total_avg20 / U.TOTAL_TRADING_MINUTES * 5.0, 4),
            "burstRatio": round(burst_total, 4),
            "cumTurnover": round(cum_total, 4),
            "expectedCum": round(expected_cum, 4),
            "radarScore": radar_t["score"],
        })

    # ------------------------ 收盘快照：25 只 ETF 明细 + 汇总 + 雷达 ------------------------
    elapsed_final = U.TOTAL_TRADING_MINUTES
    raw_items: List[Dict[str, Any]] = []
    etf_list: List[Dict[str, Any]] = []
    for p in profiles:
        etf = p["etf"]
        sim = p["sim"]
        path = sim["path"]
        prev_close = p["prev_close"]
        last = path[-1]
        pct = (last - prev_close) / prev_close * 100.0
        high = max(path)
        low = min(path)
        turnover = sim["cums"][-1]
        avg20 = p["avg20"]

        # 量比：用模拟的历史 5 日成交量（股）与今日累计成交量
        hist_volumes = [
            avg20 * (1.0 + rng.uniform(-0.15, 0.15)) * 1e8 / prev_close
            for _ in range(U.VOLUME_RATIO_DAYS)
        ]
        today_volume = turnover * 1e8 / last
        volume_ratio = C.compute_volume_ratio(today_volume, hist_volumes, elapsed_final) or 0.0

        bursts = sim["bursts"]
        max_burst = max(bursts) if bursts else 0.0
        surge_level, surge_label = C.classify_surge(max_burst)
        est = C.estimate_net_inflow(turnover, pct, last, high, low)

        raw_items.append({
            "group_key": etf["group_key"],
            "turnover": turnover,
            "avg20_turnover": avg20,
            "est_net_inflow": est,
            "pct": pct,
            "surge_level": surge_level,
        })
        etf_list.append({
            "code": etf["code"],
            "thscode": etf["thscode"],
            "name": etf["name"],
            "groupKey": etf["group_key"],
            "groupName": U.GROUP_NAME_BY_KEY.get(etf["group_key"], etf["group_key"]),
            "last": round(last, 3),
            "pct": round(pct, 2),
            "turnover": round(turnover, 4),
            "turnoverShare": 0.0,  # 稍后回填
            "avg20Turnover": round(avg20, 4),
            "paceRatio": round(C.compute_pace_ratio(turnover, avg20, elapsed_final), 4),
            "volumeRatio": round(volume_ratio, 2),
            "burstRatio": round(max_burst, 4),
            "surgeLevel": surge_level,
            "surgeLabel": surge_label,
            "estNetInflow": round(est, 4),
            "sparkline": [round(v, 3) for v in path],
        })

    total_turnover_final = sum(it["turnover"] for it in etf_list) or 1.0
    for item in etf_list:
        item["turnoverShare"] = round(item["turnover"] / total_turnover_final, 6)
    etf_list.sort(key=lambda it: it["turnover"], reverse=True)

    summary = C.aggregate_market_summary(raw_items, elapsed_final)
    summary["totalTurnover"] = round(summary["totalTurnover"], 2)
    summary["totalEstNetInflow"] = round(summary["totalEstNetInflow"], 2)
    summary["avg20TotalTurnover"] = round(summary["avg20TotalTurnover"], 2)
    weight_pct = (
        sum(it["turnover"] * it["pct"] for it in etf_list) / total_turnover_final
        if etf_list
        else 0.0
    )
    summary["shIndex"] = {
        "code": U.SH_INDEX_THSCODE,
        "name": U.SH_INDEX_NAME,
        "last": MOCK_SH_INDEX_LAST,
        "pct": round(weight_pct * 0.85, 2),
    }

    groups = C.aggregate_groups(raw_items, elapsed_final)
    radar = C.compute_radar(raw_items, summary["totalTurnover"], summary["totalEstNetInflow"], summary["paceRatio"])

    now = datetime.now(BEIJING)
    trading_day = now
    if now.weekday() >= 5:  # 周末则回退到最近周五
        trading_day = now - timedelta(days=now.weekday() - 4)
    latest: Dict[str, Any] = {
        "schemaVersion": 1,
        "generatedAt": now.isoformat(timespec="seconds"),
        "tradingDate": trading_day.strftime("%Y-%m-%d"),
        "marketStatus": C.market_status(now.hour, now.minute, is_trading_day=now.weekday() < 5),
        "isMock": True,
        "source": "mock-generator",
        "estimator": U.ESTIMATOR_ID,
        "notes": "演示数据：由 scripts/gen_mock.py 以固定随机种子生成，非真实行情。",
        "radar": radar,
        "marketSummary": summary,
        "broadGroupStats": groups,
        "intradaySeries": {"samples": samples},
        "etfList": etf_list,
    }
    return latest


if __name__ == "__main__":
    data = generate()
    out_path = PROJECT_ROOT / "public" / "data" / "latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ Mock 数据已写入：{out_path}")
    print(f"  股票池：{len(data['etfList'])} 只 ETF / {len(data['broadGroupStats'])} 个宽基分组")
    print(f"  雷达评分：{data['radar']['score']}（{data['radar']['level']}）")
    print(f"  采样点：{len(data['intradaySeries']['samples'])} 个")

