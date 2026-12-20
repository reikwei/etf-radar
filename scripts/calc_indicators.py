"""宽基 ETF 资金监控面板 —— 指标计算纯函数（无 IO，便于单元测试，前后端口径一致）。

所有阈值 / 权重来自 etf_universe.py，调整口径只改那里。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

try:  # 允许作为脚本或包导入
    import etf_universe as U
except ImportError:  # pragma: no cover
    from . import etf_universe as U  # type: ignore[no-redef]


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def clamp(value: float, low: float, high: float) -> float:
    """将数值裁剪到 [low, high]。"""
    if value < low:
        return low
    if value > high:
        return high
    return value


def _minutes_of_day(hour: int, minute: int) -> int:
    return hour * 60 + minute


# ---------------------------------------------------------------------------
# 交易时段
# ---------------------------------------------------------------------------
def trading_minutes_elapsed(hour: int, minute: int) -> int:
    """已开市交易分钟数（0-240）。

    09:30 -> 0；11:30 -> 120；11:31~13:00（午休）-> 120；13:30 -> 150；15:00 及以后 -> 240。
    """
    current = _minutes_of_day(hour, minute)
    m_open = _minutes_of_day(*U.MORNING_START)
    m_close = _minutes_of_day(*U.MORNING_END)
    a_open = _minutes_of_day(*U.AFTERNOON_START)
    a_close = _minutes_of_day(*U.AFTERNOON_END)
    if current <= m_open:
        return 0
    if current <= m_close:
        return current - m_open
    if current <= a_open:
        return m_close - m_open
    if current <= a_close:
        return (m_close - m_open) + (current - a_open)
    return U.TOTAL_TRADING_MINUTES


def market_status(hour: int, minute: int, is_trading_day: bool = True) -> str:
    """返回 pre_open / trading / lunch_break / closed / non_trading。"""
    if not is_trading_day:
        return "non_trading"
    current = _minutes_of_day(hour, minute)
    m_open = _minutes_of_day(*U.MORNING_START)
    m_close = _minutes_of_day(*U.MORNING_END)
    a_open = _minutes_of_day(*U.AFTERNOON_START)
    a_close = _minutes_of_day(*U.AFTERNOON_END)
    if current < m_open:
        return "pre_open"
    if current < m_close:
        return "trading"
    if current < a_open:
        return "lunch_break"
    if current < a_close:
        return "trading"
    return "closed"


def is_in_fetch_window(hour: int, minute: int, buffer_end_minutes: int = 5) -> bool:
    """是否处于抓取窗口：09:30-11:30、13:00-15:00（收盘后缓冲几分钟仍允许收盘快照）。"""
    current = _minutes_of_day(hour, minute)
    m_open = _minutes_of_day(*U.MORNING_START)
    m_close = _minutes_of_day(*U.MORNING_END)
    a_open = _minutes_of_day(*U.AFTERNOON_START)
    a_close = _minutes_of_day(*U.AFTERNOON_END)
    in_morning = m_open <= current <= m_close
    in_afternoon = a_open <= current <= a_close
    return in_morning or in_afternoon or (a_close < current <= a_close + buffer_end_minutes)


def window_factor(hour: int, minute: int) -> float:
    """爆量检测的时段系数（开盘/午后开盘/尾盘天然放量，阈值相应放大）。"""
    hhmm = hour * 100 + minute
    for start, end, factor in U.SURGE_WINDOW_FACTORS:
        if start <= hhmm < end:
            return float(factor)
    return float(U.SURGE_DEFAULT_WINDOW_FACTOR)


# ---------------------------------------------------------------------------
# 三级异常爆量
# ---------------------------------------------------------------------------
def classify_surge(adjusted_ratio: Optional[float]) -> Tuple[int, str]:
    """按调整后的爆量倍数分级：0 正常 / 1 温和放量 / 2 显著爆量 / 3 极端爆量。"""
    if adjusted_ratio is None:
        return 0, U.SURGE_LABELS[0]
    if adjusted_ratio >= U.SURGE_THRESHOLDS["extreme"]:
        level = 3
    elif adjusted_ratio >= U.SURGE_THRESHOLDS["significant"]:
        level = 2
    elif adjusted_ratio >= U.SURGE_THRESHOLDS["mild"]:
        level = 1
    else:
        level = 0
    return level, U.SURGE_LABELS[level]


def compute_burst_ratio(
    delta_turnover: float,
    avg20_turnover: float,
    delta_minutes: float,
    hour: int,
    minute: int,
) -> float:
    """5 分钟爆量倍数（已除以时段系数）。

    delta_turnover: 本采样区间成交额增量（与 avg20_turnover 同单位）
    avg20_turnover: 过去 20 日日均成交额（同单位）
    delta_minutes:  本采样区间对应的交易分钟数（>=1）
    """
    if avg20_turnover is None or avg20_turnover <= 0:
        return 0.0
    minutes = max(float(delta_minutes), 1.0)
    expected = avg20_turnover / U.TOTAL_TRADING_MINUTES * minutes
    if expected <= 0:
        return 0.0
    raw = max(float(delta_turnover), 0.0) / expected
    factor = window_factor(hour, minute)
    return raw / factor if factor > 0 else raw


# ---------------------------------------------------------------------------
# 预估净申购（heuristic 估算模型，非官方申赎数据）
# ---------------------------------------------------------------------------
def estimate_net_inflow(
    turnover: float,
    pct: Optional[float],
    last: Optional[float] = None,
    high: Optional[float] = None,
    low: Optional[float] = None,
) -> float:
    """基于成交额 + 涨跌幅 + 日内价格位置的净申购估算（单位与 turnover 一致）。

    strength = PRICE_W * clamp(pct / 2%, -1, 1) + POSITION_W * (2*pos - 1)
    est      = turnover * COEF * strength
    """
    if turnover is None or turnover <= 0 or pct is None:
        return 0.0
    price_term = clamp(float(pct) / U.NET_INFLOW_PCT_FULL_SCALE, -1.0, 1.0)
    position_term = 0.0
    if (
        last is not None
        and high is not None
        and low is not None
        and high > low
        and low <= last <= high
    ):
        pos = (last - low) / (high - low)
        position_term = 2.0 * pos - 1.0
    strength = U.NET_INFLOW_PRICE_WEIGHT * price_term + U.NET_INFLOW_POSITION_WEIGHT * position_term
    return turnover * U.NET_INFLOW_COEF * strength


# ---------------------------------------------------------------------------
# 量比 / 20 日均线 / pace
# ---------------------------------------------------------------------------
def average_last(values: Sequence[Optional[float]], days: int) -> Optional[float]:
    """取序列末尾 days 个有效数值的算术平均；无有效值为 None。"""
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    tail = valid[-days:] if days > 0 else valid
    return sum(tail) / len(tail)


def avg20_turnover(history_turnovers: Sequence[Optional[float]], days: int = U.HISTORY_DAYS) -> Optional[float]:
    """过去 20 个完整交易日的日均成交额。"""
    return average_last(history_turnovers, days)


def compute_volume_ratio(
    today_volume: Optional[float],
    history_volumes: Sequence[Optional[float]],
    elapsed_minutes: int,
    history_days: int = U.VOLUME_RATIO_DAYS,
) -> Optional[float]:
    """量比 = 当日累计成交量 / (过去 5 日日均每分钟成交量 × max(已开市分钟, 1))。"""
    if today_volume is None or today_volume <= 0:
        return None
    avg_daily = average_last(history_volumes, history_days)
    if not avg_daily or avg_daily <= 0:
        return None
    avg_per_min = avg_daily / U.TOTAL_TRADING_MINUTES
    elapsed = max(int(elapsed_minutes), 1)
    return float(today_volume) / (avg_per_min * elapsed)


def compute_pace_ratio(
    today_turnover: Optional[float],
    avg20: Optional[float],
    elapsed_minutes: int,
) -> float:
    """量能倍数 pace = 今日累计成交额 / (20 日日均成交额 × 已开市分钟/240)。"""
    if today_turnover is None or not avg20 or avg20 <= 0:
        return 0.0
    elapsed = max(int(elapsed_minutes), 1)
    expected = avg20 * elapsed / U.TOTAL_TRADING_MINUTES
    if expected <= 0:
        return 0.0
    return float(today_turnover) / expected


# ---------------------------------------------------------------------------
# 归一化与雷达评分
# ---------------------------------------------------------------------------
def normalize_piecewise(value: float, curve: Sequence[Tuple[float, float]]) -> float:
    """分段线性归一化到 [0, 1]（curve 为升序 (x, y) 控制点）。"""
    if not curve:
        return 0.0
    if value <= curve[0][0]:
        return float(curve[0][1])
    if value >= curve[-1][0]:
        return float(curve[-1][1])
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if x0 <= value <= x1:
            if x1 == x0:
                return float(y1)
            ratio = (value - x0) / (x1 - x0)
            return float(y0 + (y1 - y0) * ratio)
    return float(curve[-1][1])


def normalize_signed(value: float, bound: float) -> float:
    """把 [-bound, +bound] 线性映射到 [0, 1] 并裁剪。"""
    if bound <= 0:
        return 0.5
    return clamp((float(value) + bound) / (2.0 * bound), 0.0, 1.0)


def radar_level(score: float) -> str:
    """按 RADAR_LEVEL_RANGES 返回情绪等级标签。"""
    for item in U.RADAR_LEVEL_RANGES:
        if score <= item["max"]:
            return item["label"]
    return U.RADAR_LEVEL_RANGES[-1]["label"]


def compute_radar(
    etf_items: Sequence[Dict[str, Any]],
    total_turnover: float,
    total_est_net: float,
    pace_ratio: float,
) -> Dict[str, Any]:
    """动向雷达 0-100 分。

    etf_items 需包含：turnover, surge_level, pct, est_net_inflow。
    """
    items = [it for it in etf_items if (it.get("turnover") or 0) > 0]
    if not items:
        return {
            "score": 0.0,
            "level": radar_level(0.0),
            "components": {
                "volumeStrength": 0.0,
                "burstBreadth": 0.0,
                "flowIntensity": 0.0,
                "priceMomentum": 0.0,
                "flowBreadth": 0.0,
            },
        }
    turnover_sum = sum(float(it["turnover"]) for it in items) or total_turnover or 0.0

    # 1) 量能强度
    volume_strength = normalize_piecewise(pace_ratio, U.VOLUME_STRENGTH_CURVE)

    # 2) 爆量广度（按成交额加权的爆量等级）
    if turnover_sum > 0:
        weighted = sum(
            float(it["turnover"]) * U.SURGE_LEVEL_WEIGHT.get(int(it.get("surge_level") or 0), 0.0)
            for it in items
        )
        burst_breadth = clamp(weighted / turnover_sum, 0.0, 1.0)
    else:
        burst_breadth = 0.0

    # 3) 资金强度
    flow_intensity = normalize_signed(
        (total_est_net / total_turnover) if total_turnover > 0 else 0.0,
        U.FLOW_INTENSITY_BOUNDS,
    )

    # 4) 价格动能（成交额加权平均涨跌幅）
    if turnover_sum > 0:
        weighted_pct = sum(
            float(it["turnover"]) * float(it.get("pct") or 0.0) for it in items
        ) / turnover_sum
    else:
        weighted_pct = 0.0
    price_momentum = normalize_signed(weighted_pct, U.PRICE_MOMENTUM_BOUNDS)

    # 5) 资金广度
    if items:
        positive = sum(1 for it in items if float(it.get("est_net_inflow") or 0.0) > 0)
        flow_breadth = positive / len(items)
    else:
        flow_breadth = 0.0

    components = {
        "volumeStrength": round(volume_strength, 4),
        "burstBreadth": round(burst_breadth, 4),
        "flowIntensity": round(flow_intensity, 4),
        "priceMomentum": round(price_momentum, 4),
        "flowBreadth": round(flow_breadth, 4),
    }
    weights = U.RADAR_WEIGHTS
    total_weight = sum(weights.values()) or 100
    score = (
        components["volumeStrength"] * weights["volume_strength"]
        + components["burstBreadth"] * weights["burst_breadth"]
        + components["flowIntensity"] * weights["flow_intensity"]
        + components["priceMomentum"] * weights["price_momentum"]
        + components["flowBreadth"] * weights["flow_breadth"]
    ) / total_weight * 100.0
    score = round(clamp(score, 0.0, 100.0), 1)
    return {
        "score": score,
        "level": radar_level(score),
        "components": components,
    }


# ---------------------------------------------------------------------------
# 分组 / 市场汇总
# ---------------------------------------------------------------------------
def aggregate_groups(etf_items: Sequence[Dict[str, Any]], elapsed_minutes: int) -> List[Dict[str, Any]]:
    """按 9 大宽基汇总。

    etf_items 需包含：group_key, turnover, avg20_turnover, est_net_inflow, pct, surge_level。
    """
    total_turnover = sum(float(it.get("turnover") or 0.0) for it in etf_items)
    abs_net_sum = sum(abs(float(it.get("est_net_inflow") or 0.0)) for it in etf_items)

    buckets: Dict[str, Dict[str, Any]] = {}
    for group in U.GROUPS:
        buckets[group["key"]] = {
            "key": group["key"],
            "name": group["name"],
            "etfCount": 0,
            "turnover": 0.0,
            "avg20Turnover": 0.0,
            "estNetInflow": 0.0,
            "weightedPctNumer": 0.0,
            "surgeCount": 0,
            "upCount": 0,
            "downCount": 0,
        }

    for it in etf_items:
        bucket = buckets.get(it.get("group_key"))
        if bucket is None:
            continue
        turnover = float(it.get("turnover") or 0.0)
        pct = float(it.get("pct") or 0.0)
        bucket["etfCount"] += 1
        bucket["turnover"] += turnover
        bucket["avg20Turnover"] += float(it.get("avg20_turnover") or 0.0)
        bucket["estNetInflow"] += float(it.get("est_net_inflow") or 0.0)
        bucket["weightedPctNumer"] += turnover * pct
        if int(it.get("surge_level") or 0) >= 1:
            bucket["surgeCount"] += 1
        if pct > 0:
            bucket["upCount"] += 1
        elif pct < 0:
            bucket["downCount"] += 1

    result: List[Dict[str, Any]] = []
    for group in U.GROUPS:
        bucket = buckets[group["key"]]
        turnover = bucket["turnover"]
        result.append({
            "key": bucket["key"],
            "name": bucket["name"],
            "etfCount": bucket["etfCount"],
            "turnover": round(turnover, 4),
            "avg20Turnover": round(bucket["avg20Turnover"], 4),
            "shareTurnover": round(turnover / total_turnover, 6) if total_turnover > 0 else 0.0,
            "estNetInflow": round(bucket["estNetInflow"], 4),
            "shareNetInflow": round(bucket["estNetInflow"] / abs_net_sum, 6) if abs_net_sum > 0 else 0.0,
            "weightedPct": round(bucket["weightedPctNumer"] / turnover, 4) if turnover > 0 else 0.0,
            "paceRatio": round(
                compute_pace_ratio(turnover, bucket["avg20Turnover"], elapsed_minutes), 4
            ),
            "surgeCount": bucket["surgeCount"],
            "upCount": bucket["upCount"],
            "downCount": bucket["downCount"],
        })
    return result


def aggregate_market_summary(
    etf_items: Sequence[Dict[str, Any]],
    elapsed_minutes: int,
) -> Dict[str, Any]:
    """市场级汇总：总成交额、总估算净申购、20 日均总额、pace、涨跌家数、爆量家数。"""
    total_turnover = sum(float(it.get("turnover") or 0.0) for it in etf_items)
    total_avg20 = sum(float(it.get("avg20_turnover") or 0.0) for it in etf_items)
    total_net = sum(float(it.get("est_net_inflow") or 0.0) for it in etf_items)
    up_count = sum(1 for it in etf_items if float(it.get("pct") or 0.0) > 0)
    down_count = sum(1 for it in etf_items if float(it.get("pct") or 0.0) < 0)
    flat_count = len(etf_items) - up_count - down_count
    surge_count = sum(1 for it in etf_items if int(it.get("surge_level") or 0) >= 1)
    return {
        "totalTurnover": round(total_turnover, 4),
        "totalEstNetInflow": round(total_net, 4),
        "avg20TotalTurnover": round(total_avg20, 4),
        "paceRatio": round(compute_pace_ratio(total_turnover, total_avg20, elapsed_minutes), 4),
        "upCount": up_count,
        "downCount": down_count,
        "flatCount": flat_count,
        "surgeCount": surge_count,
        "elapsedMinutes": int(elapsed_minutes),
        "totalMinutes": U.TOTAL_TRADING_MINUTES,
    }

