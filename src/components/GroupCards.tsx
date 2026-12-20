import { LayoutGrid } from 'lucide-react';
import type { BroadGroupStat } from '../types/etf';
import { GROUP_COLORS } from '../utils/theme';
import { fmtNumber, fmtPct, fmtSigned, toneOf, toneTextClass } from '../utils/format';

export default function GroupCards({ groups }: { groups: BroadGroupStat[] }) {
  return (
    <div className="card">
      <div>
        <h2 className="card-title">
          <LayoutGrid size={15} className="text-ink-400" />
          9 大宽基分组速览
        </h2>
        <p className="card-subtitle">今日成交额 vs 20 日均节奏 · 预估净流入 · 加权涨跌幅 · 爆量只数</p>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5 2xl:grid-cols-9">
        {groups.map((g, idx) => {
          const netTone = toneOf(g.estNetInflow);
          const pctTone = toneOf(g.weightedPct);
          const barWidth = Math.min(Math.max(g.paceRatio, 0) / 2.5, 1) * 100;
          const barColor =
            g.paceRatio >= 1.5 ? '#fb923c' : g.paceRatio >= 1.0 ? '#60a5fa' : '#cbd5e1';
          return (
            <div key={g.key} className="rounded-lg border border-slate-200/80 bg-slate-50/60 p-2.5">
              <div className="flex items-center gap-1.5">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: GROUP_COLORS[idx % GROUP_COLORS.length] }}
                />
                <span className="truncate text-xs font-semibold text-ink-900">{g.name}</span>
                <span className="ml-auto shrink-0 text-[10px] text-ink-400">{g.etfCount}只</span>
              </div>

              <div className="mt-2 flex items-baseline gap-1">
                <span className="tabular text-base font-semibold leading-none text-ink-900">
                  {fmtNumber(g.turnover, 1)}
                </span>
                <span className="text-[10px] text-ink-400">亿元</span>
              </div>

              <div className="mt-1.5">
                <div className="h-1 overflow-hidden rounded-full bg-slate-200/70">
                  <div
                    className="h-full rounded-full transition-[width] duration-500"
                    style={{ width: `${Math.max(4, barWidth)}%`, backgroundColor: barColor }}
                  />
                </div>
                <div className="mt-1 flex justify-between text-[10px] text-ink-400">
                  <span>量能 {fmtNumber(g.paceRatio, 2)}x</span>
                  <span>20日均 {fmtNumber(g.avg20Turnover, 1)}亿</span>
                </div>
              </div>

              <div className="mt-1.5 space-y-0.5 text-[11px]">
                <div className="flex justify-between">
                  <span className="text-ink-400">净流入</span>
                  <span className={`tabular font-medium ${toneTextClass(netTone)}`}>
                    {fmtSigned(g.estNetInflow, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-ink-400">加权涨跌</span>
                  <span className={`tabular font-medium ${toneTextClass(pctTone)}`}>
                    {fmtPct(g.weightedPct, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-ink-400">爆量</span>
                  <span
                    className={`tabular ${
                      g.surgeCount > 0 ? 'font-medium text-orange-600' : 'text-ink-400'
                    }`}
                  >
                    {g.surgeCount} 只
                  </span>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
