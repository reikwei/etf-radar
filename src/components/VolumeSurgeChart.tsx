import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { BarChart3 } from 'lucide-react';
import ReactECharts from './ReactECharts';
import type { IntradaySample } from '../types/etf';
import { COLORS, burstLevelColor } from '../utils/theme';
import { fmtNumber } from '../utils/format';

interface TooltipParam {
  dataIndex?: number;
}

function LegendDot({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: color }} />
      {label}
    </span>
  );
}

export default function VolumeSurgeChart({ samples }: { samples: IntradaySample[] }) {
  const option = useMemo<EChartsOption>(() => {
    const times = samples.map((s) => s.t);
    const barData = samples.map((s) => ({
      value: Number(s.turnoverDelta.toFixed(3)),
      itemStyle: { color: burstLevelColor(s.burstRatio), borderRadius: [2, 2, 0, 0] },
    }));
    const avgValue = samples.length > 0 ? Number(samples[0].avg20Delta.toFixed(3)) : 0;
    const lineData = samples.map(() => avgValue);

    return {
      animationDuration: 400,
      grid: { left: 46, right: 14, top: 34, bottom: 24 },
      legend: {
        top: 0,
        right: 0,
        itemWidth: 10,
        itemHeight: 8,
        itemGap: 12,
        textStyle: { color: COLORS.ink500, fontSize: 11 },
        data: ['5 分钟成交额', '20 日均线节奏'],
      },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(148, 163, 184, 0.12)' } },
        backgroundColor: 'rgba(15, 23, 42, 0.92)',
        borderWidth: 0,
        textStyle: { color: '#ffffff', fontSize: 12 },
        formatter: (params: unknown) => {
          const list = params as TooltipParam[];
          const idx = list[0]?.dataIndex ?? 0;
          const s = samples[idx];
          if (!s) return '';
          return [
            `<div style="font-weight:600;margin-bottom:2px">${s.t} 采样</div>`,
            `5 分钟成交额：<b>${fmtNumber(s.turnoverDelta, 2)}</b> 亿元`,
            `20 日均线节奏：${fmtNumber(s.avg20Delta, 2)} 亿元`,
            `爆量倍数：<b>${fmtNumber(s.burstRatio, 2)}x</b>（已调整时段系数）`,
            `累计成交额：${fmtNumber(s.cumTurnover, 2)} 亿元（预期 ${fmtNumber(s.expectedCum, 2)}）`,
            `时点雷达分：${fmtNumber(s.radarScore, 1)}`,
          ].join('<br/>');
        },
      },
      xAxis: {
        type: 'category',
        data: times,
        axisLine: { lineStyle: { color: COLORS.ink200 } },
        axisTick: { show: false },
        axisLabel: { interval: 5, color: COLORS.ink400, fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        name: '亿元',
        nameTextStyle: { color: COLORS.ink400, fontSize: 10 },
        axisLabel: { color: COLORS.ink400, fontSize: 10 },
        splitLine: { lineStyle: { color: COLORS.grid } },
      },
      series: [
        {
          name: '5 分钟成交额',
          type: 'bar',
          data: barData,
          barMaxWidth: 12,
          emphasis: { itemStyle: { opacity: 0.85 } },
        },
        {
          name: '20 日均线节奏',
          type: 'line',
          data: lineData,
          symbol: 'none',
          smooth: false,
          silent: true,
          lineStyle: { color: COLORS.lineAvg, width: 1.4, type: 'dashed' },
          itemStyle: { color: COLORS.lineAvg },
        },
      ],
    };
  }, [samples]);

  return (
    <div className="card flex h-full flex-col">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="card-title">
            <BarChart3 size={15} className="text-ink-400" />
            盘中爆量 vs 20 日均线
          </h2>
          <p className="card-subtitle">
            每 5 分钟采样：柱状为区间成交额增量，虚线为 20 日均线对应节奏（日均/48）
          </p>
        </div>
        <div className="flex items-center gap-2.5 text-[11px] text-ink-500">
          <LegendDot color={COLORS.barNormal} label="正常" />
          <LegendDot color={COLORS.barMild} label="温和" />
          <LegendDot color={COLORS.barSignificant} label="显著" />
          <LegendDot color={COLORS.barExtreme} label="极端" />
        </div>
      </div>

      {samples.length < 3 && (
        <p className="mt-2 rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] leading-relaxed text-ink-500">
          当前仅有 {samples.length} 个采样点：分时序列由交易时段每 5 分钟采样累积，开盘后会逐步补齐。
        </p>
      )}

      <ReactECharts option={option} className="mt-1 h-[264px] w-full" ariaLabel="盘中爆量与20日均线对比图" />
    </div>
  );
}
