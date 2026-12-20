import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, ListFilter, Table2 } from 'lucide-react';
import Sparkline from './Sparkline';
import SurgeBadge from './SurgeBadge';
import type { EtfItem } from '../types/etf';
import { fmtNumber, fmtPct, fmtSigned, toneOf, toneTextClass } from '../utils/format';

type SortKey = 'turnover' | 'volumeRatio' | 'surgeLevel' | 'pct' | 'estNetInflow';
type SortDir = 'asc' | 'desc';

const SORT_ACCESSORS: Record<SortKey, (e: EtfItem) => number> = {
  turnover: (e) => e.turnover,
  volumeRatio: (e) => e.volumeRatio,
  surgeLevel: (e) => e.surgeLevel * 1000 + e.burstRatio,
  pct: (e) => e.pct,
  estNetInflow: (e) => e.estNetInflow,
};

interface GroupOption {
  key: string;
  name: string;
}

interface Props {
  etfs: EtfItem[];
  groups: GroupOption[];
}

interface SortableThProps {
  label: string;
  columnKey: SortKey;
  activeKey: SortKey;
  dir: SortDir;
  onSort: (key: SortKey) => void;
  className?: string;
}

function SortableTh({ label, columnKey, activeKey, dir, onSort, className = '' }: SortableThProps) {
  const active = columnKey === activeKey;
  return (
    <th className={`whitespace-nowrap px-2 py-2 text-right font-medium ${className}`}>
      <button
        type="button"
        onClick={() => onSort(columnKey)}
        className={`inline-flex items-center gap-1 rounded transition-colors hover:text-ink-700 ${
          active ? 'text-rose-600' : 'text-ink-500'
        }`}
      >
        {label}
        {active ? (
          dir === 'desc' ? (
            <ArrowDown size={12} />
          ) : (
            <ArrowUp size={12} />
          )
        ) : (
          <ArrowUpDown size={12} className="opacity-40" />
        )}
      </button>
    </th>
  );
}

export default function EtfRankingTable({ etfs, groups }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>('turnover');
  const [sortDir, setSortDir] = useState<SortDir>('desc');
  const [groupFilter, setGroupFilter] = useState<string>('all');

  const filtered = useMemo(
    () => etfs.filter((e) => groupFilter === 'all' || e.groupKey === groupFilter),
    [etfs, groupFilter],
  );

  const sorted = useMemo(() => {
    const arr = [...filtered];
    arr.sort((a, b) => {
      const diff = SORT_ACCESSORS[sortKey](a) - SORT_ACCESSORS[sortKey](b);
      if (diff !== 0) return sortDir === 'asc' ? diff : -diff;
      return b.turnover - a.turnover;
    });
    return arr;
  }, [filtered, sortKey, sortDir]);

  const maxTurnover = useMemo(() => {
    let max = 0;
    for (const e of filtered) max = Math.max(max, e.turnover);
    return max || 1;
  }, [filtered]);

  const handleSort = (key: SortKey) => {
    if (key === sortKey) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
  };

  return (
    <div className="card p-0">
      <div className="flex flex-col gap-3 p-4 pb-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="card-title">
            <Table2 size={15} className="text-ink-400" />
            {etfs.length} 只核心宽基 ETF 实时排行
          </h2>
          <p className="card-subtitle">
            <ListFilter size={11} className="-mt-0.5 mr-0.5 inline" />
            点击表头排序 · 按宽基筛选 · 当前显示 {sorted.length} 只
          </p>
        </div>
        <div className="no-scrollbar -mx-1 flex gap-1.5 overflow-x-auto px-1 pb-0.5">
          <button
            type="button"
            className={`chip shrink-0 ${groupFilter === 'all' ? 'chip-active' : 'chip-idle'}`}
            onClick={() => setGroupFilter('all')}
          >
            全部
          </button>
          {groups.map((g) => (
            <button
              key={g.key}
              type="button"
              className={`chip shrink-0 ${groupFilter === g.key ? 'chip-active' : 'chip-idle'}`}
              onClick={() => setGroupFilter(g.key)}
            >
              {g.name}
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[940px] border-separate border-spacing-0 text-sm">
          <thead>
            <tr className="text-xs">
              <th className="hidden w-10 border-b border-slate-200 bg-white px-3 py-2 text-left font-medium text-ink-500 sm:table-cell">
                #
              </th>
              <th className="sticky left-0 z-20 border-b border-slate-200 bg-white px-3 py-2 text-left font-medium text-ink-500 shadow-[6px_0_6px_-6px_rgba(15,23,42,0.12)]">
                ETF 名称 / 代码
              </th>
              <th className="whitespace-nowrap border-b border-slate-200 bg-white px-2 py-2 text-left font-medium text-ink-500">
                所属宽基
              </th>
              <SortableTh
                label="成交额(亿)"
                columnKey="turnover"
                activeKey={sortKey}
                dir={sortDir}
                onSort={handleSort}
                className="border-b border-slate-200 bg-white"
              />
              <th className="whitespace-nowrap border-b border-slate-200 bg-white px-2 py-2 text-center font-medium text-ink-500">
                日内走势
              </th>
              <SortableTh
                label="量比"
                columnKey="volumeRatio"
                activeKey={sortKey}
                dir={sortDir}
                onSort={handleSort}
                className="border-b border-slate-200 bg-white"
              />
              <SortableTh
                label="爆量等级"
                columnKey="surgeLevel"
                activeKey={sortKey}
                dir={sortDir}
                onSort={handleSort}
                className="border-b border-slate-200 bg-white"
              />
              <SortableTh
                label="涨跌幅"
                columnKey="pct"
                activeKey={sortKey}
                dir={sortDir}
                onSort={handleSort}
                className="border-b border-slate-200 bg-white"
              />
              <SortableTh
                label="预估净申购(亿)"
                columnKey="estNetInflow"
                activeKey={sortKey}
                dir={sortDir}
                onSort={handleSort}
                className="border-b border-slate-200 bg-white"
              />
            </tr>
          </thead>
          <tbody>
            {sorted.map((e, idx) => (
              <tr key={e.thscode} className="group transition-colors hover:bg-slate-50">
                <td className="hidden border-b border-slate-100 px-3 py-2 text-xs tabular text-ink-400 sm:table-cell">
                  {idx + 1}
                </td>
                <td className="sticky left-0 z-10 border-b border-slate-100 bg-white px-3 py-2 shadow-[6px_0_6px_-6px_rgba(15,23,42,0.10)] transition-colors group-hover:bg-slate-50">
                  <div className="max-w-[190px] truncate text-[13px] font-medium text-ink-900" title={e.name}>
                    {e.name}
                  </div>
                  <div className="tabular mt-0.5 text-[11px] text-ink-400">
                    {e.code}
                    <span className="ml-1.5 text-ink-300">量能 {fmtNumber(e.paceRatio, 2)}x</span>
                  </div>
                </td>
                <td className="border-b border-slate-100 px-2 py-2">
                  <span className="whitespace-nowrap rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] text-ink-500">
                    {e.groupName}
                  </span>
                </td>
                <td className="border-b border-slate-100 px-2 py-2 text-right">
                  <div className="tabular text-[13px] font-medium text-ink-900">
                    {fmtNumber(e.turnover, 2)}
                  </div>
                  <div className="mt-1 flex justify-end">
                    <div className="h-1 w-16 overflow-hidden rounded-full bg-slate-100 sm:w-20">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-blue-400 to-blue-500"
                        style={{ width: `${Math.max(4, (e.turnover / maxTurnover) * 100)}%` }}
                      />
                    </div>
                  </div>
                </td>
                <td className="border-b border-slate-100 px-2 py-1.5">
                  <div className="flex justify-center">
                    <Sparkline values={e.sparkline} />
                  </div>
                </td>
                <td className="tabular border-b border-slate-100 px-2 py-2 text-right text-[13px] text-ink-700">
                  {fmtNumber(e.volumeRatio, 2)}
                </td>
                <td className="border-b border-slate-100 px-2 py-2 text-right">
                  <SurgeBadge level={e.surgeLevel} label={e.surgeLabel} />
                </td>
                <td
                  className={`tabular border-b border-slate-100 px-2 py-2 text-right text-[13px] font-medium ${toneTextClass(
                    toneOf(e.pct),
                  )}`}
                >
                  {fmtPct(e.pct, 2)}
                </td>
                <td
                  className={`tabular border-b border-slate-100 px-2 py-2 text-right text-[13px] font-medium ${toneTextClass(
                    toneOf(e.estNetInflow),
                  )}`}
                >
                  {fmtSigned(e.estNetInflow, 2)}
                </td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-xs text-ink-400">
                  该分组暂无 ETF 数据
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="px-4 pb-3.5 pt-3 text-[11px] leading-relaxed text-ink-400">
        口径说明：成交额单位亿元；量比 = 当日累计成交量 /（过去 5
        日日均每分钟成交量 × 已开市分钟）；量能倍数 = 今日成交额节奏 / 20
        日均节奏；爆量等级依据日内最大 5 分钟爆量倍数（已按开盘/午后/尾盘时段系数调整）；预估净申购为基于成交额与日内价格位置的估算模型（heuristic-v1），
        <span className="text-ink-500">非官方申赎数据</span>。
      </div>
    </div>
  );
}
