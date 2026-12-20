import type { ReactNode } from 'react';
import { Activity, Flame, TrendingUp, Wallet } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { MarketSummary } from '../types/etf';
import { fmtNumber, fmtPct, fmtSigned, toneOf, toneTextClass } from '../utils/format';

interface StatCardProps {
  icon: LucideIcon;
  label: string;
  value: string;
  unit?: string;
  sub: string;
  valueClass?: string;
  iconClass?: string;
  children?: ReactNode;
}

function StatCard({
  icon: Icon,
  label,
  value,
  unit,
  sub,
  valueClass = 'text-ink-900',
  iconClass = 'text-ink-400',
  children,
}: StatCardProps) {
  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-card">
      <div className="flex items-center gap-1.5 text-xs text-ink-500">
        <Icon size={14} className={iconClass} />
        {label}
      </div>
      <div className="mt-2 flex items-baseline gap-1">
        <span className={`tabular text-2xl font-semibold leading-none tracking-tight ${valueClass}`}>{value}</span>
        {unit ? <span className="text-xs text-ink-400">{unit}</span> : null}
      </div>
      {children ? <div className="mt-3">{children}</div> : null}
      <div className="mt-auto pt-2.5 text-[11px] leading-relaxed text-ink-400">{sub}</div>
    </div>
  );
}

function Meter({ percent, color }: { percent: number; color: string }) {
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
      <div
        className="h-full rounded-full transition-[width] duration-500"
        style={{ width: `${Math.max(3, Math.min(100, percent))}%`, backgroundColor: color }}
      />
    </div>
  );
}

interface Props {
  summary: MarketSummary;
  etfCount: number;
}

export default function SummaryCards({ summary, etfCount }: Props) {
  const netTone = toneOf(summary.totalEstNetInflow);
  const netIntensity =
    summary.totalTurnover > 0 ? summary.totalEstNetInflow / summary.totalTurnover : 0;
  const netIntensityPct = Math.min(Math.abs(netIntensity) / 0.1, 1) * 100;
  const pacePct = Math.min(Math.max(summary.paceRatio, 0) / 2.5, 1) * 100;
  const paceHot = summary.paceRatio >= 1.5;
  const paceCold = summary.paceRatio < 1.0;
  const total = summary.upCount + summary.downCount + (summary.flatCount ?? 0) || 1;
  const upPct = (summary.upCount / total) * 100;
  const flatPct = ((summary.flatCount ?? 0) / total) * 100;

  return (
    <div className="grid h-full grid-cols-2 gap-3 xl:grid-cols-4">
      <StatCard
        icon={Wallet}
        label="今日成交额"
        value={fmtNumber(summary.totalTurnover, 2)}
        unit="亿元"
        sub={`20 日均 ${fmtNumber(summary.avg20TotalTurnover, 2)} 亿元 · 已开市 ${summary.elapsedMinutes}/${summary.totalMinutes} 分钟`}
      >
        <Meter percent={pacePct} color={paceHot ? '#fb923c' : paceCold ? '#cbd5e1' : '#60a5fa'} />
        <div className="mt-1 flex justify-between text-[10px] text-ink-400">
          <span>相对 20 日均节奏</span>
          <span className="tabular font-medium text-ink-500">{fmtNumber(summary.paceRatio, 2)}x</span>
        </div>
      </StatCard>

      <StatCard
        icon={TrendingUp}
        label="预估净申购"
        value={fmtSigned(summary.totalEstNetInflow, 2)}
        unit="亿元"
        sub="估算模型（成交额 + 价格行为）· 非官方申赎数据"
        valueClass={toneTextClass(netTone)}
        iconClass={netTone === 'down' ? 'text-down' : 'text-up'}
      >
        <Meter percent={netIntensityPct} color={netIntensity >= 0 ? '#e11d48' : '#16a34a'} />
        <div className="mt-1 flex justify-between text-[10px] text-ink-400">
          <span>净流入强度（占成交额）</span>
          <span className={`tabular font-medium ${toneTextClass(netTone)}`}>
            {fmtPct(netIntensity * 100, 2)}
          </span>
        </div>
      </StatCard>

      <StatCard
        icon={Flame}
        label="量能倍数"
        value={`${fmtNumber(summary.paceRatio, 2)}x`}
        sub={
          paceHot
            ? '明显放量：成交额节奏高于 20 日均线'
            : paceCold
              ? '缩量：成交额节奏低于 20 日均线'
              : '成交额节奏接近 20 日均线'
        }
        valueClass={paceHot ? 'text-orange-600' : paceCold ? 'text-ink-500' : 'text-ink-900'}
        iconClass={paceHot ? 'text-orange-500' : 'text-ink-400'}
      >
        <Meter percent={pacePct} color={paceHot ? '#fb923c' : paceCold ? '#cbd5e1' : '#60a5fa'} />
        <div className="mt-1 flex justify-between text-[10px] text-ink-400">
          <span>1.0x 均线</span>
          <span>1.5x 放量</span>
          <span>2.5x 爆量</span>
        </div>
      </StatCard>

      <StatCard
        icon={Activity}
        label="涨跌与爆量"
        value={`${summary.upCount} / ${summary.downCount}`}
        unit="涨 / 跌"
        sub={`共 ${etfCount} 只 · 异常爆量 ${summary.surgeCount} 只${
          typeof summary.flatCount === 'number' && summary.flatCount > 0
            ? ` · 平盘 ${summary.flatCount} 只`
            : ''
        }`}
      >
        <div className="flex h-1.5 overflow-hidden rounded-full bg-slate-100">
          <div className="h-full bg-up" style={{ width: `${upPct}%` }} />
          <div className="h-full bg-slate-300" style={{ width: `${flatPct}%` }} />
          <div className="h-full flex-1 bg-down" />
        </div>
        <div className="mt-1 flex justify-between text-[10px] text-ink-400">
          <span className="text-up">上涨 {summary.upCount}</span>
          <span className="text-down">下跌 {summary.downCount}</span>
          <span className={summary.surgeCount > 0 ? 'font-medium text-orange-600' : ''}>
            爆量 {summary.surgeCount}
          </span>
        </div>
      </StatCard>
    </div>
  );
}
