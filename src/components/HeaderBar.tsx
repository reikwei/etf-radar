import { Radar, RefreshCw, TriangleAlert } from 'lucide-react';
import type { LatestData, MarketStatus } from '../types/etf';
import {
  MARKET_STATUS_LABEL,
  fmtDateTime,
  fmtNumber,
  fmtPct,
  toneOf,
  toneTextClass,
} from '../utils/format';

interface Props {
  data: LatestData;
  stale: boolean;
  refreshing: boolean;
  onRefresh: () => void;
}

const STATUS_STYLE: Record<MarketStatus, string> = {
  pre_open: 'border-slate-200 bg-slate-50 text-ink-500',
  trading: 'border-rose-200 bg-rose-50 text-rose-600',
  lunch_break: 'border-amber-200 bg-amber-50 text-amber-700',
  closed: 'border-slate-200 bg-slate-100 text-ink-500',
  non_trading: 'border-slate-200 bg-slate-100 text-ink-500',
};

export default function HeaderBar({ data, stale, refreshing, onRefresh }: Props) {
  const { shIndex } = data.marketSummary;
  const tone = toneOf(shIndex.pct);
  const isTrading = data.marketStatus === 'trading';

  return (
    <div className="space-y-2">
      <header className="card flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-rose-500 to-orange-400 text-white shadow-sm">
            <Radar size={20} />
          </div>
          <div>
            <h1 className="text-lg font-semibold leading-tight tracking-tight text-ink-900">
              宽基 ETF 资金实时监控
            </h1>
            <p className="mt-0.5 text-xs text-ink-500">
              25 只核心宽基 ETF · 9 大宽基分组 · 交易时段每 5 分钟采样
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 lg:justify-end lg:gap-3">
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5">
            <span className="text-xs text-ink-500">{shIndex.name}</span>
            <span className={`tabular text-sm font-semibold ${toneTextClass(tone)}`}>
              {fmtNumber(shIndex.last, 2)}
            </span>
            <span className={`tabular text-xs font-medium ${toneTextClass(tone)}`}>
              {fmtPct(shIndex.pct, 2)}
            </span>
          </div>

          <span className={`chip ${STATUS_STYLE[data.marketStatus]}`}>
            {isTrading && <span className="mr-1 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-rose-500" />}
            {MARKET_STATUS_LABEL[data.marketStatus]}
          </span>

          <div className="text-right text-[11px] leading-tight text-ink-500">
            <div>
              数据时间{' '}
              <span className="tabular text-ink-700">{fmtDateTime(data.generatedAt)}</span>
            </div>
            <div className="mt-0.5">
              {data.isMock ? (
                <span className="font-medium text-amber-600">演示数据（Mock）</span>
              ) : (
                <span>数据源：同花顺开放 API</span>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-ink-700 transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw size={13} className={refreshing ? 'animate-spin' : ''} />
            刷新
          </button>
        </div>
      </header>

      {stale && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <TriangleAlert size={14} className="mt-0.5 shrink-0" />
          <span>
            数据已超过 15 分钟未更新（GitHub Actions 定时任务高峰期可能延迟 5–20
            分钟，或接口请求失败保留了上次数据），当前展示的可能不是最新行情。
          </span>
        </div>
      )}
    </div>
  );
}
