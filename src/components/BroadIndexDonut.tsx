import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { PieChart } from 'lucide-react';
import ReactECharts from './ReactECharts';
import type { BroadGroupStat } from '../types/etf';
import { GROUP_COLORS } from '../utils/theme';
import { fmtNumber, fmtShare, fmtSigned, toneOf, toneTextClass } from '../utils/format';

interface Props {
  groups: BroadGroupStat[];
  totalTurnover: number;
  totalEstNetInflow: number;
}

function buildDonutOption(names: string[], values: number[]): EChartsOption {
  const colors = names.map((_, i) => GROUP_COLORS[i % GROUP_COLORS.length]);
  return {
    animationDuration: 500,
    tooltip: {
      trigger: 'item',
      confine: true,
      backgroundColor: 'rgba(15, 23, 42, 0.92)',
      borderWidth: 0,
      textStyle: { color: '#ffffff', fontSize: 12 },
      valueFormatter: (value) => `${(Number(value) * 100).toFixed(1)}%`,
    },
    series: [
      {
        type: 'pie',
        radius: ['62%', '86%'],
        center: ['50%', '50%'],
        avoidLabelOverlap: false,
        label: { show: false },
        labelLine: { show: false },
        itemStyle: { borderColor: '#ffffff', borderWidth: 1.5, borderRadius: 2 },
        emphasis: { scale: true, scaleSize: 5 },
        data: values.map((value, i) => ({
          value,
          name: names[i],
          itemStyle: { color: colors[i] },
        })),
      },
    ],
  };
}

export default function BroadIndexDonut({ groups, totalTurnover, totalEstNetInflow }: Props) {
  const names = useMemo(() => groups.map((g) => g.name), [groups]);

  const turnoverOption = useMemo(
    () => buildDonutOption(names, groups.map((g) => Math.max(0, g.shareTurnover))),
    [groups, names],
  );
  const netOption = useMemo(
    () => buildDonutOption(names, groups.map((g) => Math.abs(g.shareNetInflow))),
    [groups, names],
  );

  const netTone = toneOf(totalEstNetInflow);

  return (
    <div className="card flex h-full flex-col">
      <div>
        <h2 className="card-title">
          <PieChart size={15} className="text-ink-400" />
          9 大宽基资金分布
        </h2>
        <p className="card-subtitle">成交额占比 vs 预估净流入占比（环形面积按 |净流入| 计算）</p>
      </div>

      <div className="mt-3 grid flex-1 grid-cols-1 gap-5 sm:grid-cols-2">
        {/* 左：成交额占比 */}
        <div>
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-ink-700">成交额占比</span>
            <span className="tabular text-ink-500">合计 {fmtNumber(totalTurnover, 2)} 亿</span>
          </div>
          <div className="relative mt-1">
            <ReactECharts option={turnoverOption} className="h-[172px] w-full" ariaLabel="9 大宽基成交额占比环形图" />
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[10px] text-ink-400">总成交额</span>
              <span className="tabular text-base font-semibold leading-tight text-ink-900">
                {fmtNumber(totalTurnover, 2)}
              </span>
              <span className="text-[10px] text-ink-400">亿元</span>
            </div>
          </div>
          <ul className="mt-2 space-y-1">
            {groups.map((g, i) => (
              <li key={g.key} className="flex items-center gap-2 text-[11px]">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: GROUP_COLORS[i % GROUP_COLORS.length] }}
                />
                <span className="w-16 shrink-0 truncate text-ink-700">{g.name}</span>
                <span className="tabular w-11 text-right text-ink-500">{fmtShare(g.shareTurnover, 1)}</span>
                <span className="tabular flex-1 text-right text-ink-700">{fmtNumber(g.turnover, 2)} 亿</span>
              </li>
            ))}
          </ul>
        </div>

        {/* 右：预估净流入占比 */}
        <div>
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-ink-700">预估净流入占比</span>
            <span className="tabular text-ink-500">
              合计 <span className={toneTextClass(netTone)}>{fmtSigned(totalEstNetInflow, 2)}</span> 亿
            </span>
          </div>
          <div className="relative mt-1">
            <ReactECharts option={netOption} className="h-[172px] w-full" ariaLabel="9 大宽基预估净流入占比环形图" />
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[10px] text-ink-400">预估净申购</span>
              <span className={`tabular text-base font-semibold leading-tight ${toneTextClass(netTone)}`}>
                {fmtSigned(totalEstNetInflow, 2)}
              </span>
              <span className="text-[10px] text-ink-400">亿元（估算）</span>
            </div>
          </div>
          <ul className="mt-2 space-y-1">
            {groups.map((g, i) => (
              <li key={g.key} className="flex items-center gap-2 text-[11px]">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: GROUP_COLORS[i % GROUP_COLORS.length] }}
                />
                <span className="w-16 shrink-0 truncate text-ink-700">{g.name}</span>
                <span className="tabular w-11 text-right text-ink-500">
                  {fmtShare(Math.abs(g.shareNetInflow), 1)}
                </span>
                <span className={`tabular flex-1 text-right font-medium ${toneTextClass(toneOf(g.estNetInflow))}`}>
                  {fmtSigned(g.estNetInflow, 2)} 亿
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
