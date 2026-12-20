"""阶段 3：抓取同花顺行情 → 计算指标 → 写入 latest.json（供 GitHub Pages 前端读取）。

用法：
    python scripts/fetch_etf.py --data-dir data-branch --api-key <key>
    python scripts/fetch_etf.py --data-dir data-branch --force --dry-run   # 非交易时段本地联调

退出码：
    0  成功 / 非交易日或非抓取时段跳过 / 当日额度用尽（保留旧数据）
    1  其他抓取或计算失败（保留旧数据，写入 fetch_status.json）
    3  API Key 认证 / 权限失败
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(errors="replace")  # Windows GBK 控制台兜底，避免 ✓/✗ 等字符报错
        except Exception:  # pragma: no cover
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import calc_indicators as C  # noqa: E402
import etf_universe as U  # noqa: E402
from ths_client import (  # noqa: E402
    ThsApiError,
    ThsAuthError,
    ThsClient,
    ThsDailyLimitError,
    chunked,
)

BEIJING = timezone(timedelta(hours=8))
INTRADAY_PUBLIC_FIELDS = (
    "t",
    "turnoverDelta",
    "avg20Delta",
    "burstRatio",
    "cumTurnover",
    "expectedCum",
    "radarScore",
)


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def now_beijing() -> datetime:
    return datetime.now(BEIJING)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def ms_of(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def date_str_from_ms(value: int) -> str:
    return datetime.fromtimestamp(value / 1000, BEIJING).strftime("%Y-%m-%d")


def load_json(path: Path, default: Any = None) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"! 读取 {path} 失败：{exc}")
    return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def resolve_api_key(cli_key: Optional[str]) -> Optional[str]:
    if cli_key and cli_key.strip():
        return cli_key.strip()
    env_key = os.environ.get("THS_API_KEY", "").strip()
    if env_key:
        return env_key
    dotenv = PROJECT_ROOT / ".env"
    if dotenv.exists():
        for raw_line in dotenv.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key.strip() == "THS_API_KEY":
                return value.strip().strip('"').strip("'") or None
    return None


def extract_snapshot(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    for item in data.get("item") or []:
        thscode = item.get("thscode")
        if thscode:
            result[thscode] = item
    return result


# ---------------------------------------------------------------------------
# 交易日历
# ---------------------------------------------------------------------------
def ensure_trading_days(
    client: ThsClient,
    data_dir: Path,
    now: datetime,
    refresh: bool = False,
) -> Optional[List[str]]:
    """返回覆盖今日的交易日列表（yyyyMMdd）；接口失败且无缓存时返回 None。"""
    cache_path = data_dir / "trading_days.json"
    cache = load_json(cache_path, None)
    today = now.strftime("%Y%m%d")
    covered = (
        isinstance(cache, dict)
        and isinstance(cache.get("days"), list)
        and cache.get("start", "") <= today <= cache.get("end", "")
    )
    if (not refresh) and covered:
        return cache["days"]

    start = (now - timedelta(days=40)).strftime("%Y%m%d")
    end = (now + timedelta(days=20)).strftime("%Y%m%d")
    try:
        data = client.trading_days(start, end)
    except ThsAuthError:
        raise
    except ThsApiError as exc:
        print(f"! 交易日历获取失败：{exc}")
        if isinstance(cache, dict) and isinstance(cache.get("days"), list):
            print("  继续使用旧的交易日历缓存")
            return cache["days"]
        return None

    days = [it.get("date") for it in (data.get("item") or []) if it.get("date")]
    if not days:
        print("! 交易日历返回为空，按工作日判断")
        return None
    save_json(cache_path, {"fetchedAt": iso(now), "start": start, "end": end, "days": days})
    print(f"  交易日历已刷新：{start}~{end}，共 {len(days)} 个交易日")
    return days


# ---------------------------------------------------------------------------
# 历史日线（每日缓存一次）
# ---------------------------------------------------------------------------
def fetch_history(
    client: ThsClient,
    data_dir: Path,
    now: datetime,
    thscodes: List[str],
    refresh: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """返回 {thscode: [bars...]}，仅包含今日之前的完整交易日（按日期升序）。"""
    cache_path = data_dir / "history.json"
    today = now.strftime("%Y-%m-%d")
    cache = load_json(cache_path, None)
    if (
        not refresh
        and isinstance(cache, dict)
        and cache.get("asOfDate") == today
        and isinstance(cache.get("items"), dict)
    ):
        print(f"  使用当日历史日线缓存（{today}，{len(cache['items'])} 只）")
        return cache["items"]

    start_dt = (now - timedelta(days=U.HISTORY_FETCH_CALENDAR_DAYS)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_ms, end_ms = ms_of(start_dt), ms_of(now)
    items: Dict[str, List[Dict[str, Any]]] = {}
    chunks = chunked(thscodes, U.HISTORY_CHUNK_SIZE)
    for idx, chunk in enumerate(chunks, 1):
        data = client.fund_historical_batch(chunk, start_ms, end_ms)
        for group in data.get("item") or []:
            thscode = group.get("thscode")
            if not thscode:
                continue
            bars: List[Dict[str, Any]] = []
            for bar in group.get("item") or []:
                d = date_str_from_ms(int(bar.get("date_ms") or 0))
                if not d or d >= today:  # 排除今日未完成 bar
                    continue
                bars.append({
                    "date": d,
                    "open": bar.get("open_price"),
                    "high": bar.get("high_price"),
                    "low": bar.get("low_price"),
                    "close": bar.get("close_price"),
                    "volume": bar.get("volume"),
                    "turnover": bar.get("turnover"),
                })
            items[thscode] = bars[-40:]
        print(f"  历史日线第 {idx}/{len(chunks)} 批完成（累计覆盖 {len(items)} 只）")

    if not items:
        if isinstance(cache, dict) and isinstance(cache.get("items"), dict) and cache["items"]:
            print("  ! 历史日线返回为空，回退到旧缓存")
            return cache["items"]
        raise ThsApiError(-1, "历史日线返回为空，无法计算 20 日均线")

    save_json(cache_path, {"asOfDate": today, "fetchedAt": iso(now), "items": items})
    return items


# ---------------------------------------------------------------------------
# 上证指数
# ---------------------------------------------------------------------------
def parse_sh_index(data: Dict[str, Any]) -> Dict[str, Any]:
    items = data.get("item") or []
    if not items:
        return {"code": U.SH_INDEX_THSCODE, "name": U.SH_INDEX_NAME, "last": None, "pct": None}
    it = items[0]
    last = it.get("last_price") or it.get("close_price") or it.get("prev_price")
    prev = it.get("prev_price")
    pct = it.get("price_change_ratio_pct")
    if pct is None and prev and last:
        pct = (float(last) - float(prev)) / float(prev) * 100.0
    return {
        "code": it.get("thscode") or U.SH_INDEX_THSCODE,
        "name": U.SH_INDEX_NAME,
        "last": round(float(last), 2) if last is not None else None,
        "pct": round(float(pct), 2) if pct is not None else None,
    }


# ---------------------------------------------------------------------------
# 核心计算：快照 + 历史 + 当日采样 → latest.json 数据
# ---------------------------------------------------------------------------
def build_market_data(
    now: datetime,
    snapshot: Dict[str, Dict[str, Any]],
    history_items: Dict[str, List[Dict[str, Any]]],
    intraday_state: Dict[str, Any],
    sh_index: Dict[str, Any],
    trade_date: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    # trade_date 取快照对应的交易日（正常交易时段即今天；休市日 --force 调试时为上一个交易日）
    if not trade_date:
        trade_date = now.strftime("%Y-%m-%d")
    elapsed = C.trading_minutes_elapsed(now.hour, now.minute)
    minute_of_day = now.hour * 60 + now.minute
    sample_label = now.strftime("%H:%M")

    samples: List[Dict[str, Any]] = list(intraday_state.get("samples") or [])
    # 同一分钟重复运行：弹出上一次同分钟采样，避免重复与重复累计
    base: Optional[Dict[str, Any]] = samples[-1] if samples else None
    if base is not None and base.get("t") == sample_label:
        samples.pop()
        base = samples[-1] if samples else None

    prev_elapsed = int(base.get("elapsedMinutes", 0)) if base else 0
    prev_turnover_map: Dict[str, Any] = dict(base.get("etfTurnover") or {}) if base else {}

    raw_items: List[Dict[str, Any]] = []
    etf_list: List[Dict[str, Any]] = []
    etf_turnover_map: Dict[str, float] = {}
    prices_map: Dict[str, float] = {}

    for etf in U.ETF_UNIVERSE:
        thscode = etf["thscode"]
        snap = snapshot.get(thscode)
        if not snap:
            continue
        bars = history_items.get(thscode) or []
        # 只用 trade_date 之前的完整交易日，避免把当日/快照对应日 bar 重复计入 20 日均线
        bars = [b for b in bars if not b.get("date") or b["date"] < trade_date]
        hist_turnovers = [float(b["turnover"]) / 1e8 for b in bars if b.get("turnover")]
        hist_volumes = [b.get("volume") for b in bars if b.get("volume")]

        avg20 = C.avg20_turnover(hist_turnovers) or 0.0
        turnover = float(snap.get("turnover") or 0.0) / 1e8
        last = float(snap.get("last_price") or snap.get("prev_price") or 0.0)
        prev_close = float(snap.get("prev_price") or last)
        pct = snap.get("price_change_ratio_pct")
        if pct is None and prev_close:
            pct = (last - prev_close) / prev_close * 100.0
        high = snap.get("high_price")
        low = snap.get("low_price")

        pace_ratio = C.compute_pace_ratio(turnover, avg20, elapsed)
        volume_ratio = C.compute_volume_ratio(snap.get("volume"), hist_volumes, elapsed) or 0.0

        prev_turnover = prev_turnover_map.get(thscode)
        if prev_turnover is None:
            delta_turnover = turnover
            delta_minutes = max(elapsed, 1)
        else:
            delta_turnover = max(turnover - float(prev_turnover), 0.0)
            delta_minutes = max(elapsed - prev_elapsed, 1)
        burst_ratio = C.compute_burst_ratio(delta_turnover, avg20, delta_minutes, now.hour, now.minute)
        surge_level, surge_label = C.classify_surge(burst_ratio)
        est_net = C.estimate_net_inflow(turnover, pct, last, high, low)

        spark = [
            float(s["prices"][thscode])
            for s in samples
            if isinstance(s.get("prices"), dict) and thscode in s["prices"]
        ]
        spark.append(last)
        spark = spark[-48:]
        if len(spark) < 2:
            spark = [float(snap.get("open_price") or last), last]

        raw_items.append({
            "group_key": etf["group_key"],
            "turnover": turnover,
            "avg20_turnover": avg20,
            "est_net_inflow": est_net,
            "pct": float(pct or 0.0),
            "surge_level": surge_level,
        })
        etf_list.append({
            "code": etf["code"],
            "thscode": thscode,
            "name": etf["name"],
            "groupKey": etf["group_key"],
            "groupName": U.GROUP_NAME_BY_KEY.get(etf["group_key"], etf["group_key"]),
            "last": round(last, 3),
            "pct": round(float(pct or 0.0), 2),
            "turnover": round(turnover, 4),
            "turnoverShare": 0.0,
            "avg20Turnover": round(avg20, 4),
            "paceRatio": round(pace_ratio, 4),
            "volumeRatio": round(volume_ratio, 2),
            "burstRatio": round(burst_ratio, 4),
            "surgeLevel": surge_level,
            "surgeLabel": surge_label,
            "estNetInflow": round(est_net, 4),
            "sparkline": [round(v, 3) for v in spark],
        })
        etf_turnover_map[thscode] = round(turnover, 6)
        prices_map[thscode] = round(last, 4)

    if not raw_items:
        raise ThsApiError(-1, "没有可用的 ETF 快照数据")

    total_turnover = sum(it["turnover"] for it in raw_items)
    total_avg20 = sum(it["avg20_turnover"] for it in raw_items)
    total_net = sum(it["est_net_inflow"] for it in raw_items)
    pace_total = C.compute_pace_ratio(total_turnover, total_avg20, elapsed)

    share_base = total_turnover or 1.0
    for item in etf_list:
        item["turnoverShare"] = round(item["turnover"] / share_base, 6)
    etf_list.sort(key=lambda x: x["turnover"], reverse=True)

    summary = C.aggregate_market_summary(raw_items, elapsed)
    summary["totalTurnover"] = round(summary["totalTurnover"], 2)
    summary["totalEstNetInflow"] = round(summary["totalEstNetInflow"], 2)
    summary["avg20TotalTurnover"] = round(summary["avg20TotalTurnover"], 2)
    summary["shIndex"] = sh_index

    groups = C.aggregate_groups(raw_items, elapsed)
    radar = C.compute_radar(raw_items, total_turnover, total_net, pace_total)

    # 市场级分时采样（增量相对上一个采样点）
    prev_total = float(base.get("cumTurnover", 0.0)) if base else 0.0
    delta_total = max(total_turnover - prev_total, 0.0)
    delta_minutes_total = max(elapsed - prev_elapsed, 1) if base else max(elapsed, 1)
    avg20_delta = total_avg20 / U.TOTAL_TRADING_MINUTES * delta_minutes_total
    burst_total = C.compute_burst_ratio(delta_total, total_avg20, delta_minutes_total, now.hour, now.minute)
    expected_cum = total_avg20 * elapsed / U.TOTAL_TRADING_MINUTES
    public_sample = {
        "t": sample_label,
        "turnoverDelta": round(delta_total, 4),
        "avg20Delta": round(avg20_delta, 4),
        "burstRatio": round(burst_total, 4),
        "cumTurnover": round(total_turnover, 4),
        "expectedCum": round(expected_cum, 4),
        "radarScore": radar["score"],
    }
    full_sample = {
        **public_sample,
        "minuteOfDay": minute_of_day,
        "elapsedMinutes": elapsed,
        "etfTurnover": etf_turnover_map,
        "prices": prices_map,
    }
    samples.append(full_sample)

    trading_date = trade_date
    is_today = trading_date == now.strftime("%Y-%m-%d")
    latest: Dict[str, Any] = {
        "schemaVersion": 1,
        "generatedAt": iso(now),
        "tradingDate": trading_date,
        "marketStatus": C.market_status(now.hour, now.minute, is_trading_day=is_today),
        "isMock": False,
        "source": "ths-fuyao",
        "estimator": U.ESTIMATOR_ID,
        "radar": radar,
        "marketSummary": summary,
        "broadGroupStats": groups,
        "intradaySeries": {
            "samples": [{k: s.get(k) for k in INTRADAY_PUBLIC_FIELDS} for s in samples],
        },
        "etfList": etf_list,
    }
    intraday_out = {"date": trading_date, "updatedAt": iso(now), "samples": samples}
    return latest, intraday_out


# ---------------------------------------------------------------------------
# 清理过期的日内采样文件
# ---------------------------------------------------------------------------
def cleanup_old_intraday(data_dir: Path, now: datetime, keep_days: int = 30) -> None:
    intraday_dir = data_dir / "intraday"
    if not intraday_dir.is_dir():
        return
    cutoff = (now - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    for path in intraday_dir.glob("*.json"):
        if path.stem < cutoff:
            try:
                path.unlink()
                print(f"  清理过期采样文件：{path.name}")
            except OSError:
                pass


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取同花顺 ETF 行情并生成 latest.json")
    parser.add_argument(
        "--data-dir",
        default=str(PROJECT_ROOT / "data-branch"),
        help="数据目录（data 分支检出目录，默认 ./data-branch）",
    )
    parser.add_argument("--api-key", default=None, help="同花顺 API Key（默认读取 THS_API_KEY 或 .env）")
    parser.add_argument("--force", action="store_true", help="忽略非交易日 / 非交易时段限制（本地联调）")
    parser.add_argument("--dry-run", action="store_true", help="只抓取与计算，不写任何文件")
    parser.add_argument("--refresh-history", action="store_true", help="强制刷新历史日线缓存")
    parser.add_argument("--refresh-calendar", action="store_true", help="强制刷新交易日历缓存")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    now = now_beijing()
    data_dir = Path(args.data_dir).resolve()
    status_path = data_dir / "fetch_status.json"
    api_key = resolve_api_key(args.api_key)

    def write_status(ok: bool, message: str) -> None:
        if args.dry_run:
            return
        prev = load_json(status_path, {}) or {}
        save_json(status_path, {
            "lastAttemptAt": iso(now),
            "lastSuccessAt": iso(now) if ok else prev.get("lastSuccessAt"),
            "ok": ok,
            "message": message,
        })

    if not api_key:
        print("✗ 未找到 API Key：请设置环境变量 THS_API_KEY 或在项目根目录 .env 中配置")
        return 3

    client = ThsClient(api_key=api_key)
    print(f"[{iso(now)}] 开始抓取（data-dir={data_dir}，force={args.force}，dry-run={args.dry_run}）")

    try:
        # 1) 交易日历
        days = ensure_trading_days(client, data_dir, now, refresh=args.refresh_calendar)
        today_compact = now.strftime("%Y%m%d")
        is_trading_day = (today_compact in days) if days is not None else (now.weekday() < 5)
        if not is_trading_day and not args.force:
            print(f"  {today_compact} 非交易日，跳过")
            return 0

        # 2) 交易时段
        if not C.is_in_fetch_window(now.hour, now.minute, U.SESSION_BUFFER_END_MINUTES) and not args.force:
            print(f"  {now.strftime('%H:%M')} 不在抓取时段（09:30-11:30 / 13:00-15:00），跳过")
            return 0

        # 3) 历史日线（每日缓存一次）
        try:
            history_items = fetch_history(client, data_dir, now, U.ALL_THSCODES, refresh=args.refresh_history)
        except ThsApiError as exc:
            cache = load_json(data_dir / "history.json", None)
            if isinstance(cache, dict) and isinstance(cache.get("items"), dict) and cache["items"]:
                print(f"  ! 历史日线刷新失败（{exc}），回退旧缓存（asOfDate={cache.get('asOfDate')}）")
                history_items = cache["items"]
            else:
                raise

        # 4) 行情快照（一次请求覆盖 25 只）
        snapshot: Dict[str, Dict[str, Any]] = {}
        for chunk in client.fund_snapshot_chunks(U.ALL_THSCODES, U.SNAPSHOT_CHUNK_SIZE):
            snapshot.update(extract_snapshot(chunk))
        missing = [code for code in U.ALL_THSCODES if code not in snapshot]
        if missing:
            print(f"  ! 快照缺失 {len(missing)} 只：{', '.join(missing)}")
        print(f"  快照返回 {len(snapshot)}/{len(U.ALL_THSCODES)} 只")

        # 5) 上证指数
        try:
            sh_index = parse_sh_index(client.index_snapshot([U.SH_INDEX_THSCODE]))
        except ThsApiError as exc:
            print(f"  ! 上证指数快照失败（{exc}），指数信息留空")
            sh_index = {"code": U.SH_INDEX_THSCODE, "name": U.SH_INDEX_NAME, "last": None, "pct": None}

        # 6) 读取当日采样 → 计算
        # 交易日以交易日历为准：今天开市则为今天；休市日（--force 调试）取最近一个交易日
        if days:
            past_days = [d for d in days if d <= today_compact]
            last_compact = past_days[-1] if past_days else today_compact
            trade_date = datetime.strptime(last_compact, "%Y%m%d").strftime("%Y-%m-%d")
        else:
            trade_date = now.strftime("%Y-%m-%d")
        intraday_path = data_dir / "intraday" / f"{trade_date}.json"
        intraday_state = load_json(intraday_path, {"date": trade_date, "samples": []})
        if not isinstance(intraday_state, dict) or not isinstance(intraday_state.get("samples"), list):
            intraday_state = {"date": trade_date, "samples": []}

        latest, intraday_out = build_market_data(
            now, snapshot, history_items, intraday_state, sh_index, trade_date=trade_date
        )
        print(f"  行情日期 {trade_date}（{'今日' if trade_date == now.strftime('%Y-%m-%d') else '最近交易日'}）")

        # 7) 写入（失败时不会覆盖旧 latest.json）
        if not args.dry_run:
            save_json(intraday_path, intraday_out)
            save_json(data_dir / "latest.json", latest)
            cleanup_old_intraday(data_dir, now)
        write_status(True, "ok")

        radar = latest["radar"]
        summary = latest["marketSummary"]
        print(
            f"  ✓ 完成：雷达 {radar['score']}（{radar['level']}）| 总成交额 {summary['totalTurnover']} 亿 | "
            f"预估净申购 {summary['totalEstNetInflow']} 亿 | pace {summary['paceRatio']}x"
        )
        print(
            f"    采样点 {len(latest['intradaySeries']['samples'])} 个；爆量 ETF {summary['surgeCount']} 只；"
            f"ETF {len(latest['etfList'])} 只"
        )
        if args.dry_run:
            print("    （dry-run：未写入任何文件）")
        return 0

    except ThsAuthError as exc:
        print(f"✗ 认证/权限失败：{exc}")
        write_status(False, str(exc))
        return 3
    except ThsDailyLimitError as exc:
        print(f"! 今日 API 额度已用尽：{exc}，保留上次数据")
        write_status(False, str(exc))
        return 0
    except ThsApiError as exc:
        print(f"✗ 抓取或计算失败：{exc}，保留上次数据")
        write_status(False, str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())


