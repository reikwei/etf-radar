"""阶段 0 探测脚本：校验同花顺 API Key、25 只 ETF 代码/名称与各接口可用性。

用法：
    python scripts/probe_api.py                     # 读取环境变量 THS_API_KEY 或 .env
    python scripts/probe_api.py --api-key <key>
    python scripts/probe_api.py --skip-history      # 跳过历史批量接口
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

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

from etf_universe import (  # noqa: E402
    ALL_THSCODES,
    ETF_UNIVERSE,
    HISTORY_CHUNK_SIZE,
    HISTORY_FETCH_CALENDAR_DAYS,
    SH_INDEX_THSCODE,
)
from ths_client import (  # noqa: E402
    ThsApiError,
    ThsAuthError,
    ThsClient,
    ThsDailyLimitError,
    chunked,
)

BEIJING = timezone(timedelta(hours=8))


def load_dotenv(path: Path) -> Dict[str, str]:
    """极简 .env 解析（KEY=VALUE），不依赖第三方库。"""
    values: Dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def resolve_api_key(cli_key: Optional[str]) -> Optional[str]:
    if cli_key:
        return cli_key.strip()
    env_key = os.environ.get("THS_API_KEY", "").strip()
    if env_key:
        return env_key
    dotenv = load_dotenv(PROJECT_ROOT / ".env")
    return dotenv.get("THS_API_KEY", "").strip() or None


def beijing_now() -> datetime:
    return datetime.now(BEIJING)


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def main() -> int:
    parser = argparse.ArgumentParser(description="同花顺开放 API 阶段 0 探测")
    parser.add_argument("--api-key", default=None, help="同花顺 API Key（默认读 THS_API_KEY / .env）")
    parser.add_argument("--skip-history", action="store_true", help="跳过 20 日历史批量接口探测")
    parser.add_argument("--json-out", default=str(PROJECT_ROOT / "scripts" / "probe_report.json"))
    args = parser.parse_args()

    api_key = resolve_api_key(args.api_key)
    if not api_key:
        print("✗ 未找到 API Key：请复制 .env.example 为 .env 并填写 THS_API_KEY，或使用 --api-key 参数")
        return 2

    client = ThsClient(api_key=api_key)
    report: Dict[str, Any] = {
        "probedAt": beijing_now().isoformat(timespec="seconds"),
        "steps": {},
    }
    ok = True

    # ---------------------------------------------------------------- 1. 标的检索
    print("\n[1/5] 标的检索 /api/meta/tickers/search —— 校验 25 只 ETF 代码与名称")
    search_results: List[Dict[str, Any]] = []
    invalid_codes: List[str] = []
    name_mismatch: List[Dict[str, str]] = []
    for etf in ETF_UNIVERSE:
        try:
            data = client.search_ticker(etf["code"], asset_type="fund-etf", limit=5)
        except ThsAuthError:
            raise
        except ThsApiError as exc:
            invalid_codes.append(etf["code"])
            search_results.append({"code": etf["code"], "ok": False, "error": str(exc)})
            print(f"  ✗ {etf['code']} 请求失败：{exc}")
            continue
        items = data.get("item") or []
        match = next((it for it in items if it.get("ticker") == etf["code"]), None)
        if not match:
            invalid_codes.append(etf["code"])
            search_results.append({"code": etf["code"], "ok": False, "candidates": [it.get("thscode") for it in items]})
            print(f"  ✗ {etf['code']} 未检索到 ETF 标的（候选：{[it.get('thscode') for it in items]}）")
            continue
        official_thscode = match.get("thscode")
        official_name = match.get("name")
        status = "OK"
        if official_thscode != etf["thscode"]:
            status = f"THSCODE_DIFF({official_thscode})"
        if official_name != etf["name"]:
            status += " NAME_DIFF"
            name_mismatch.append({
                "code": etf["code"],
                "draft_name": etf["name"],
                "official_name": official_name or "",
                "official_thscode": official_thscode or "",
            })
        search_results.append({
            "code": etf["code"],
            "ok": status == "OK",
            "draft_name": etf["name"],
            "official_name": official_name,
            "official_thscode": official_thscode,
            "status": status,
        })
        mark = "✓" if status == "OK" else "△"
        print(f"  {mark} {etf['code']}  {official_name}  [{official_thscode}]  {status}")
    report["steps"]["tickerSearch"] = {
        "total": len(ETF_UNIVERSE),
        "invalidCodes": invalid_codes,
        "nameMismatch": name_mismatch,
        "results": search_results,
    }
    print(f"  → 无效代码 {len(invalid_codes)} 个，名称不一致 {len(name_mismatch)} 个")
    if invalid_codes:
        ok = False
    # ---------------------------------------------------------------- 2. 快照
    print("\n[2/5] 场内基金快照 /api/fund/market/snapshot —— 25 只 ETF 批量")
    snapshot_step: Dict[str, Any] = {"ok": False, "returned": 0, "missing": []}
    try:
        data = client.fund_snapshot(ALL_THSCODES)
        items = data.get("item") or []
        returned = {it.get("thscode") for it in items}
        missing = [c for c in ALL_THSCODES if c not in returned]
        snapshot_step.update({
            "ok": len(items) > 0 and not missing,
            "returned": len(items),
            "missing": missing,
            "timestamp": data.get("timestamp"),
            "sample": items[0] if items else None,
            "fields": sorted(items[0].keys()) if items else [],
        })
        print(f"  请求 {len(ALL_THSCODES)} 只，返回 {len(items)} 只，缺失：{missing or '无'}")
        if items:
            print("  样例记录：", json.dumps(items[0], ensure_ascii=False))
            print("  返回字段：", ", ".join(sorted(items[0].keys())))
        if not snapshot_step["ok"]:
            ok = False
    except ThsApiError as exc:
        snapshot_step["error"] = str(exc)
        print(f"  ✗ 快照失败：{exc}")
        ok = False
    report["steps"]["fundSnapshot"] = snapshot_step

    # ------------------------------------------------------------ 3. 指数快照
    print("\n[3/5] 指数快照 /api/a-share-index/prices/snapshot —— 上证指数 000001.SH")
    index_step: Dict[str, Any] = {"ok": False}
    try:
        data = client.index_snapshot([SH_INDEX_THSCODE])
        items = data.get("item") or []
        index_step.update({"ok": bool(items), "sample": items[0] if items else None, "timestamp": data.get("timestamp")})
        print("  样例记录：", json.dumps(items[0], ensure_ascii=False) if items else "无数据")
        if not items:
            ok = False
    except ThsApiError as exc:
        index_step["error"] = str(exc)
        print(f"  ✗ 指数快照失败：{exc}")
    report["steps"]["indexSnapshot"] = index_step

    # ------------------------------------------------------- 4. 历史日线批量
    print("\n[4/5] 场内基金批量历史日线 /api/fund/market/historical-batch —— 近 60 自然日")
    history_step: Dict[str, Any] = {"ok": True, "skipped": bool(args.skip_history), "bars": {}}
    if not args.skip_history:
        now = beijing_now()
        start_ms = ms(now - timedelta(days=HISTORY_FETCH_CALENDAR_DAYS))
        end_ms = ms(now)
        chunks = chunked(ALL_THSCODES, HISTORY_CHUNK_SIZE)
        counts: Dict[str, int] = {}
        for idx, chunk in enumerate(chunks, 1):
            try:
                data = client.fund_historical_batch(chunk, start_ms, end_ms)
                for group in data.get("item") or []:
                    counts[group.get("thscode")] = len(group.get("item") or [])
                print(f"  第 {idx}/{len(chunks)} 批（{len(chunk)} 只）成功，累计覆盖 {len(counts)} 只")
            except ThsApiError as exc:
                history_step["ok"] = False
                ok = False
                print(f"  ✗ 第 {idx}/{len(chunks)} 批失败：{exc}")
        history_step["bars"] = counts
        empty = [c for c in ALL_THSCODES if counts.get(c, 0) == 0]
        if counts:
            min_bars = min(counts.values())
            max_bars = max(counts.values())
            print(f"  每只日线条数范围：{min_bars} ~ {max_bars}；无数据代码：{empty or '无'}")
            if min_bars < 20:
                print("  ! 存在不足 20 根日线的标的，20 日均线将按可用天数计算")
        if empty:
            ok = False
    else:
        print("  已跳过（--skip-history）")
    report["steps"]["fundHistoryBatch"] = history_step

    # ------------------------------------------------------------- 5. 交易日历
    print("\n[5/5] 交易日历 /api/a-share/calendar/trading-days —— 近 30 自然日")
    calendar_step: Dict[str, Any] = {"ok": False}
    try:
        now = beijing_now()
        start_day = (now - timedelta(days=30)).strftime("%Y%m%d")
        end_day = now.strftime("%Y%m%d")
        data = client.trading_days(start_day, end_day)
        days = [it.get("date") for it in (data.get("item") or [])]
        calendar_step.update({"ok": bool(days), "count": len(days), "latest": days[-1] if days else None})
        print(f"  {start_day}~{end_day} 共 {len(days)} 个交易日，最近：{days[-2:] if days else '无'}")
        if not days:
            ok = False
    except ThsApiError as exc:
        calendar_step["error"] = str(exc)
        print(f"  ✗ 交易日历失败：{exc}")
    report["steps"]["tradingDays"] = calendar_step

    # ---------------------------------------------------------------- 汇总输出
    report["ok"] = ok
    out_path = Path(args.json_out)
    try:
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n探测报告已写入：{out_path}")
    except OSError as exc:
        print(f"\n! 报告写入失败：{exc}")

    print("\n========== 探测结果汇总 ==========")
    print(f"  标的检索：{len(ETF_UNIVERSE) - len(invalid_codes)}/{len(ETF_UNIVERSE)} 有效，名称不一致 {len(name_mismatch)} 个")
    if name_mismatch:
        for item in name_mismatch:
            print(f"    - {item['code']}: 草稿「{item['draft_name']}」 vs 官方「{item['official_name']}」")
    print(f"  基金快照：返回 {snapshot_step.get('returned', 0)}/{len(ETF_UNIVERSE)}")
    print(f"  指数快照：{'可用' if index_step.get('ok') else '不可用'}")
    print(f"  历史批量：{'跳过' if history_step.get('skipped') else ('可用' if history_step.get('ok') else '存在失败')}")
    print(f"  交易日历：{'可用' if calendar_step.get('ok') else '不可用'}")
    print(f"  总体结论：{'✓ 通过，可进入阶段 1' if ok else '✗ 存在问题，请查看上方明细'}")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ThsAuthError as exc:
        print(f"\n✗ 认证/权限失败：{exc}\n  请检查 API Key 是否正确、是否已开通对应 capability。")
        sys.exit(3)
    except ThsDailyLimitError as exc:
        print(f"\n✗ 今日额度已用完：{exc}")
        sys.exit(4)
