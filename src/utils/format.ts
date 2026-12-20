import type { MarketStatus } from '../types/etf';

/** 数值格式化：空值显示 '—' */
export function fmtNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return value.toFixed(digits);
}

/** 带正负号数值（+1.23 / -1.23 / 0.00） */
export function fmtSigned(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}`;
}

/** 百分比（+1.23% / -0.45%） */
export function fmtPct(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

/** 比例（0.1812 -> 18.1%） */
export function fmtShare(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function beijingParts(iso: string): Record<string, string> | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  try {
    const parts = new Intl.DateTimeFormat('zh-CN', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).formatToParts(date);
    const result: Record<string, string> = {};
    for (const p of parts) result[p.type] = p.value;
    return result;
  } catch {
    return null;
  }
}

/** ISO 时间 -> 北京时间 YYYY-MM-DD HH:MM:SS */
export function fmtDateTime(iso: string): string {
  const p = beijingParts(iso);
  if (!p) return iso;
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`;
}

/** ISO 时间 -> 北京时间 HH:MM:SS */
export function fmtTime(iso: string): string {
  const p = beijingParts(iso);
  if (!p) return iso;
  return `${p.hour}:${p.minute}:${p.second}`;
}

export type Tone = 'up' | 'down' | 'flat';

export function toneOf(value: number | null | undefined): Tone {
  if (value === null || value === undefined || Number.isNaN(value) || value === 0) return 'flat';
  return value > 0 ? 'up' : 'down';
}

/** A 股红涨绿跌文字色 */
export function toneTextClass(tone: Tone): string {
  if (tone === 'up') return 'text-up';
  if (tone === 'down') return 'text-down';
  return 'text-ink-500';
}

export function toneSoftBgClass(tone: Tone): string {
  if (tone === 'up') return 'bg-up-soft';
  if (tone === 'down') return 'bg-down-soft';
  return 'bg-slate-100';
}

export const MARKET_STATUS_LABEL: Record<MarketStatus, string> = {
  pre_open: '盘前',
  trading: '交易中',
  lunch_break: '午间休市',
  closed: '已收盘',
  non_trading: '休市',
};
