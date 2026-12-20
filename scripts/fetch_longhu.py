"""龙虎榜（机构与游资观察）抓取脚本 —— 盘后 16:00 / 17:30 / 19:00 三轮抓取。

用法：
    python scripts/fetch_longhu.py --data-dir data-branch
    python scripts/fetch_longhu.py --data-dir .local-data --date 2026-12-18   # 回补/调试指定交易日
    python scripts/fetch_longhu.py --data-dir .local-data --force --dry-run   # 休市日调试

输出（写入 data 分支根目录）：
    longhu.json          最新快照（schemaVersion 1：summary / boards.all / org / hotMoney）
    longhu_status.json   最近一次抓取状态（与 fetch_status.json 同构）

退出码：
    0  成功 / 非交易日或未到发布时间跳过 / 数据未就绪 / 当日额度用尽（均保留旧数据）
    1  其他抓取或计算失败（保留旧数据，写入 longhu_status.json）
    3  API Key 认证 / 权限失败
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
import etf_universe as U  # noqa: E402
from fetch_etf import (  # noqa: E402
    BEIJING,
    ensure_trading_days,
    iso,
    load_json,
    now_beijing,
    resolve_api_key,
    save_json,
)
from ths_client import (  # noqa: E402
    ThsApiError,
    ThsAuthError,
    ThsClient,
    ThsDailyLimitError,
)

DATA_NOT_READY_CODE = 3002


# ---------------------------------------------------------------------------
# 目标交易日
# ---------------------------------------------------------------------------
def resolve_target_date(
    now: datetime,
    days: Optional[List[str]],
    explicit: Optional[str],
    force: bool,
) -> Tuple[Optional[str], str]:
    """确定要抓取的交易日（yyyy-MM-dd）；返回 (None, 跳过原因) 表示本轮跳过。"""
    today = now.strftime("%Y-%m-%d")
    today_compact = now.strftime("%Y%m%d")

    if explicit:
        try:
            datetime.strptime(explicit, "%Y-%m-%d")
        except ValueError:
            return None, f"--date 格式错误：{explicit}（需 yyyy-MM-dd）"
        return explicit, "显式指定"

    if days:
        if today_compact in days:
            if now.hour >= U.LONGHU_DEFAULT_DATE_CUTOFF_HOUR or force:
                return today, "今日（盘后）"
            return (
                None,
                f"现在 {now.strftime('%H:%M')} 早于 {U.LONGHU_DEFAULT_DATE_CUTOFF_HOUR}:00，龙虎榜尚未发布，跳过",
            )
        if not force:
            return None, f"{today_compact} 非交易日，跳过"
        past = [d for d in days if d <= today_compact]
        if not past:
            return None, "交易日历中找不到可用交易日"
        return datetime.strptime(past[-1], "%Y%m%d").strftime("%Y-%m-%d"), "最近交易日（force）"

    # 交易日历不可用
    if not force:
        return None, "交易日历不可用，跳过（可加 --force 强制）"
    return today, "今日（force，交易日历不可用）"


def build_payload(
    trade_date: str,
    now: datetime,
    boards_raw: Dict[str, Dict[str, Any]],
    pools_raw: Optional[Dict[str, Any]] = None,
    extras_raw: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """把三份榜单 + 涨跌停池/情绪统计 + Top N 席位明细 + 连板天梯组装为 longhu.json。"""
    pools = pools_raw or {}
    extras = extras_raw or {}
    up_items = pools.get("limit_up") or []
    break_items = pools.get("limit_break") or []
    down_items = pools.get("limit_down") or []

    boards = L.build_boards(
        boards_raw["all"].get("stock_items") or [],
        boards_raw["org"].get("stock_items") or [],
        boards_raw["hot_money"].get("hot_money_items") or [],
    )
    limit_board = L.build_limit_board(up_items, break_items, down_items)
    L.enrich_boards(boards, limit_board)

    seat_details: Dict[str, Dict[str, Any]] = {}
    for ticker, items in (extras.get("seat_details") or {}).items():
        detail = L.build_seat_detail(items)
        if detail:
            seat_details[str(ticker)] = detail
    if seat_details:
        L.attach_seat_details(boards, seat_details)

    summary = L.build_summary(boards, exclude_bond=False)
    summary_ex_bond = L.build_summary(boards, exclude_bond=True)
    sentiment = L.build_sentiment(pools.get("statistics"), up_items, break_items, down_items)
    seat_detail_meta = L.build_seat_detail_meta(boards, extras.get("seat_detail_top"))
    ladder = L.build_ladder(extras.get("ladder"), trade_date)
    return {
        "schemaVersion": 1,
        "generatedAt": iso(now),
        "tradeDate": trade_date,
        "isMock": False,
        "source": "ths-fuyao",
        "sentiment": sentiment,
        "summary": summary,
        "summaryExBond": summary_ex_bond,
        "seatDetailMeta": seat_detail_meta,
        "ladder": ladder,
        "boards": boards,
    }


def date_ms_of(trade_date: str) -> int:
    """交易日 yyyy-MM-dd（Asia/Shanghai 零点）→ 毫秒时间戳（涨跌停池接口的 date_ms 参数）。"""
    dt = datetime.strptime(trade_date, "%Y-%m-%d").replace(tzinfo=BEIJING)
    return int(dt.timestamp() * 1000)


def fetch_pool_items(client: ThsClient, method_name: str, date_ms: int) -> List[Dict[str, Any]]:
    """抓取涨停 / 炸板 / 跌停池全部分页（单页最多 200 条）。"""
    method = getattr(client, method_name)
    first = method(date_ms, page=1, size=U.LONGHU_POOL_PAGE_SIZE)
    items: List[Dict[str, Any]] = list(first.get("item") or [])
    pages = int((first.get("pagination") or {}).get("pages") or 1)
    for page in range(2, pages + 1):
        more = method(date_ms, page=page, size=U.LONGHU_POOL_PAGE_SIZE)
        items.extend(more.get("item") or [])
    return items


def fetch_pools(client: ThsClient, trade_date: str) -> Dict[str, Any]:
    """抓涨跌停/炸板池与涨停统计；单个失败不阻塞龙虎榜主体（情绪统计由三池数量兜底）。"""
    date_ms = date_ms_of(trade_date)
    pools: Dict[str, Any] = {"limit_up": [], "limit_break": [], "limit_down": [], "statistics": {}}
    for key, method_name in (
        ("limit_up", "limit_up_pool"),
        ("limit_break", "limit_break_pool"),
        ("limit_down", "limit_down_pool"),
    ):
        try:
            pools[key] = fetch_pool_items(client, method_name, date_ms)
        except ThsApiError as exc:
            print(f"  ! {key} 获取失败（{exc}），该池按空处理")
    try:
        pools["statistics"] = client.limit_up_statistics(date_ms)
    except ThsApiError as exc:
        print(f"  ! limit-up-statistics 获取失败（{exc}），情绪统计由三池数量兜底")
    return pools


def fetch_seat_details(
    client: ThsClient,
    boards_raw: Dict[str, Dict[str, Any]],
    trade_date: str,
    top_n: int,
) -> Dict[str, List[Dict[str, Any]]]:
    """按 |净额| 取前 N 只 A 股，抓买卖前五席位（每只 1 请求；失败逐只跳过，不阻塞主体）。"""
    if top_n <= 0:
        return {}
    boards = L.build_boards(
        boards_raw["all"].get("stock_items") or [],
        boards_raw["org"].get("stock_items") or [],
        boards_raw["hot_money"].get("hot_money_items") or [],
    )
    candidates = [
        s for s in (boards.get("all", {}).get("stocks") or [])
        if s.get("thscode") and not s.get("isBond")
    ]
    candidates.sort(key=lambda s: abs(s.get("netValue") or 0.0), reverse=True)
    picked = candidates[:top_n]
    result: Dict[str, List[Dict[str, Any]]] = {}
    for idx, stock in enumerate(picked):
        if idx > 0:
            time.sleep(U.LONGHU_SEAT_DETAIL_SLEEP_SEC)
        try:
            resp = client.dragon_tiger_stock_institution(str(stock["thscode"]), date=trade_date)
        except ThsDailyLimitError as exc:
            print(f"  ! 席位明细触发日限额（{exc}），已抓取 {len(result)} 只后停止")
            break
        except ThsApiError as exc:
            print(f"  ! 席位明细获取失败 {stock.get('ticker')}（{exc}），跳过")
            continue
        items = resp.get("item") or []
        if items:
            result[str(stock["ticker"])] = items
    return result


def fetch_boards_raw(client: ThsClient, trade_date: str) -> Dict[str, Dict[str, Any]]:
    """抓 全部榜 / 机构榜 / 游资榜 三份原始响应。"""
    boards_raw: Dict[str, Dict[str, Any]] = {}
    for board_type in U.LONGHU_BOARD_TYPES:
        boards_raw[board_type] = client.dragon_tiger_list(board_type, trade_date)
    return boards_raw


def fetch_summary_entry(client: ThsClient, trade_date: str) -> Dict[str, Any]:
    """历史走势回补：只抓三榜生成 summary 条目（3 个请求，不含涨跌停池）。"""
    boards_raw = fetch_boards_raw(client, trade_date)
    boards = L.build_boards(
        boards_raw["all"].get("stock_items") or [],
        boards_raw["org"].get("stock_items") or [],
        boards_raw["hot_money"].get("hot_money_items") or [],
    )
    return L.history_entry_from_boards(trade_date, boards)


def fetch_full_payload(client: ThsClient, trade_date: str, now: datetime) -> Dict[str, Any]:
    """历史明细回补：抓三榜 + 涨跌停池 + 统计，生成完整 payload（约 7 个请求）。"""
    boards_raw = fetch_boards_raw(client, trade_date)
    pools_raw = fetch_pools(client, trade_date)
    return build_payload(trade_date, now, boards_raw, pools_raw)


def load_history(data_dir: Path) -> List[Dict[str, Any]]:
    history = load_json(data_dir / "longhu_history.json", None)
    if isinstance(history, dict) and isinstance(history.get("days"), list):
        return history["days"]
    return []


def list_detail_dates(data_dir: Path) -> List[str]:
    archive_dir = data_dir / "longhu"
    if not archive_dir.is_dir():
        return []
    return sorted(p.stem for p in archive_dir.glob("*.json") if len(p.stem) == 10)


def cleanup_archives(data_dir: Path, keep: int = U.LONGHU_DETAIL_KEEP_DAYS) -> None:
    archive_dir = data_dir / "longhu"
    if not archive_dir.is_dir():
        return
    files = sorted(archive_dir.glob("*.json"), key=lambda p: p.stem)
    if len(files) > keep:
        for path in files[: len(files) - keep]:
            try:
                path.unlink()
                print(f"  清理过期龙虎榜明细：{path.name}")
            except OSError:
                pass


def save_history(data_dir: Path, now: datetime, days: List[Dict[str, Any]]) -> None:
    trimmed = days[-U.LONGHU_HISTORY_DAYS:] if U.LONGHU_HISTORY_DAYS > 0 else days
    save_json(data_dir / "longhu_history.json", {
        "schemaVersion": 1,
        "updatedAt": iso(now),
        "days": trimmed,
        "detailDates": list_detail_dates(data_dir),
    })


def backfill_history(
    client: ThsClient,
    data_dir: Path,
    now: datetime,
    actual_trade_date: str,
    calendar_days: Optional[List[str]],
    history_days: List[Dict[str, Any]],
    history_count: int,
    detail_count: int,
    force_refresh_detail: bool = False,
) -> List[Dict[str, Any]]:
    """按需回补历史 summary 与历史明细归档（仅显式传 --backfill-* 时触发，正常 cron 不产生额外请求）。"""
    if not calendar_days:
        return history_days
    end_compact = actual_trade_date.replace("-", "")

    if history_count > 0:
        existing = {str(d.get("tradeDate") or "") for d in history_days}
        for compact in L.pick_recent_trading_days(calendar_days, end_compact, history_count):
            day = f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"
            if day == actual_trade_date or day in existing:
                continue
            try:
                entry = fetch_summary_entry(client, day)
                history_days = L.upsert_history_day(history_days, entry)
                existing.add(day)
                print(
                    f"    history 回补 {day}：stockCount={entry.get('stockCount')} "
                    f"totalNet={L.to_yi(entry.get('totalNet'))} 亿"
                )
            except ThsApiError as exc:
                print(f"    ! history 回补 {day} 失败：{exc}")

    if detail_count > 0:
        for compact in L.pick_recent_trading_days(calendar_days, end_compact, detail_count + 1):
            day = f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"
            if day == actual_trade_date:
                continue
            archive = data_dir / "longhu" / f"{day}.json"
            if archive.exists() and not force_refresh_detail:
                continue
            try:
                full = fetch_full_payload(client, day, now)
                save_json(archive, full)
                history_days = L.upsert_history_day(history_days, L.history_entry_from_payload(full))
                print(f"    detail 回补 {day}：stockCount={full['summary'].get('stockCount')}")
            except ThsApiError as exc:
                print(f"    ! detail 回补 {day} 失败：{exc}")
        cleanup_archives(data_dir)
    return history_days


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取龙虎榜（机构/游资）并生成 longhu.json")
    parser.add_argument(
        "--data-dir",
        default=str(PROJECT_ROOT / "data-branch"),
        help="数据目录（data 分支检出目录，默认 ./data-branch）",
    )
    parser.add_argument("--api-key", default=None, help="同花顺 API Key（默认读取 THS_API_KEY 或 .env）")
    parser.add_argument("--date", default=None, help="指定交易日 yyyy-MM-dd（回补/调试；默认自动取今日或最近交易日）")
    parser.add_argument("--force", action="store_true", help="忽略非交易日 / 16:00 发布时间限制（本地联调）")
    parser.add_argument("--dry-run", action="store_true", help="只抓取与计算，不写任何文件")
    parser.add_argument("--refresh-calendar", action="store_true", help="强制刷新交易日历缓存")
    parser.add_argument(
        "--backfill-history", type=int, default=0,
        help="历史走势回补：补齐最近 N 个交易日的 summary（每缺一天 +3 请求）",
    )
    parser.add_argument(
        "--backfill-detail", type=int, default=0,
        help="历史明细回补：补齐最近 N 个交易日的完整归档 longhu/<date>.json（每缺一天约 +7 请求）",
    )
    parser.add_argument("--force-refresh-detail", action="store_true", help="历史明细回补时覆盖已存在的归档")
    parser.add_argument(
        "--seat-detail-top", type=int, default=U.LONGHU_SEAT_DETAIL_TOP_N,
        help=f"买卖前五席位抽样数量（按 |净额| 取前 N 只，每只 1 请求；0 关闭；默认 {U.LONGHU_SEAT_DETAIL_TOP_N}）",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    now = now_beijing()
    data_dir = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    status_path = data_dir / "longhu_status.json"
    api_key = resolve_api_key(args.api_key)

    def write_status(ok: bool, message: str, trade_date: Optional[str] = None) -> None:
        if args.dry_run:
            return
        prev = load_json(status_path, {}) or {}
        save_json(status_path, {
            "lastAttemptAt": iso(now),
            "lastSuccessAt": iso(now) if ok else prev.get("lastSuccessAt"),
            "ok": ok,
            "message": message,
            "tradeDate": trade_date if ok else prev.get("tradeDate"),
        })

    if not api_key:
        print("✗ 未找到 API Key：请设置环境变量 THS_API_KEY 或在项目根目录 .env 中配置")
        return 3

    client = ThsClient(api_key=api_key)
    print(
        f"[{iso(now)}] 开始抓取龙虎榜（data-dir={data_dir}，date={args.date or '自动'}，"
        f"force={args.force}，dry-run={args.dry_run}）"
    )

    try:
        calendar_days = ensure_trading_days(client, data_dir, now, refresh=args.refresh_calendar)
        target, reason = resolve_target_date(now, calendar_days, args.date, args.force)
        if not target:
            print(f"  {reason}")
            return 0
        print(f"  目标交易日 {target}（{reason}）")

        boards_raw: Dict[str, Dict[str, Any]] = {}
        for board_type in U.LONGHU_BOARD_TYPES:
            try:
                data = client.dragon_tiger_list(board_type, target)
            except ThsApiError as exc:
                if exc.code == DATA_NOT_READY_CODE:
                    print(f"  ! {board_type} 数据未就绪（code=3002）：{exc.message}，保留旧快照等待后续轮次")
                    write_status(False, f"{board_type} 数据未就绪（3002）", target)
                    return 0
                raise
            actual = data.get("trade_date") or target
            if actual != target:
                print(f"  ! {board_type} 返回 trade_date={actual} 与目标 {target} 不一致（以接口返回为准）")
            boards_raw[board_type] = data
            print(
                f"  {board_type}: trade_date={actual} count={data.get('count')} "
                f"stock_count={data.get('stock_count')} stock_items={len(data.get('stock_items') or [])} "
                f"hot_money_items={len(data.get('hot_money_items') or [])}"
            )

        # 以全部榜接口返回的 trade_date 为准
        actual_trade_date = boards_raw["all"].get("trade_date") or target

        # 涨跌停 / 炸板池 + 涨停统计（失败不阻塞龙虎榜主体）
        pools_raw = fetch_pools(client, actual_trade_date)
        stats = pools_raw.get("statistics") or {}
        print(
            f"  涨跌停池：涨停 {len(pools_raw['limit_up'])} / 炸板 {len(pools_raw['limit_break'])} / "
            f"跌停 {len(pools_raw['limit_down'])}；封板率 {stats.get('seal_rate')}"
        )
        # 连板天梯（近 30 日，1 请求）+ Top N 买卖前五席位明细（每只 1 请求；失败降级）
        extras_raw: Dict[str, Any] = {
            "ladder": None,
            "seat_details": {},
            "seat_detail_top": max(0, args.seat_detail_top),
        }
        try:
            extras_raw["ladder"] = client.limit_up_ladder()
        except ThsApiError as exc:
            print(f"  ! limit-up-ladder 获取失败（{exc}），连板天梯面板本轮隐藏")
        if args.seat_detail_top > 0:
            extras_raw["seat_details"] = fetch_seat_details(
                client, boards_raw, actual_trade_date, args.seat_detail_top
            )
            print(
                f"  买卖前五席位抽样：覆盖 {len(extras_raw['seat_details'])} 只"
                f"（按 |净额| 取前 {args.seat_detail_top} 只，不含可转债）"
            )
        latest = build_payload(actual_trade_date, now, boards_raw, pools_raw, extras_raw)

        ready, message = L.evaluate_readiness(
            latest["summary"]["stockCount"], actual_trade_date, now.strftime("%Y-%m-%d"), now.hour
        )
        if not ready:
            print(f"  ! {message}")
            write_status(False, message, actual_trade_date)
            return 0

        if not args.dry_run:
            save_json(data_dir / "longhu.json", latest)
            save_json(data_dir / "longhu" / f"{actual_trade_date}.json", latest)
            cleanup_archives(data_dir)
            history_days = L.upsert_history_day(load_history(data_dir), L.history_entry_from_payload(latest))
            history_days = backfill_history(
                client, data_dir, now, actual_trade_date, calendar_days, history_days,
                args.backfill_history, args.backfill_detail, args.force_refresh_detail,
            )
            save_history(data_dir, now, history_days)
        write_status(True, "ok", actual_trade_date)

        summary = latest["summary"]
        active = summary.get("activeSeat") or {}
        print(
            f"  ✓ 完成：交易日 {actual_trade_date} | 上榜 {summary['stockCount']} 只 | "
            f"总净额 {L.to_yi(summary['totalNet'])} 亿 | 机构净额 {L.to_yi(summary['orgNet'])} 亿 | "
            f"游资净额 {L.to_yi(summary['hotMoneyNet'])} 亿 | 席位 {summary['seatCount']} 个"
        )
        if active:
            print(
                f"    活跃游资：{active.get('name')} 净买入 {L.to_yi(active.get('buying'))} 亿"
                f"（{active.get('stockCount')} 只）"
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