import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { Gauge } from 'lucide-react';
import ReactECharts from './ReactECharts';
import type { RadarComponents, RadarInfo } from '../types/etf';
import { COLORS, RADAR_SEGMENTS } from '../utils/theme';

const COMPONENT_ROWS: { key: keyof RadarComponents; label: string; weight: number }[] = [
  { key: 'volumeStrength', label: '量能强度', weight: 30 },
  { key: 'burstBreadth', label: '爆量广度', weight: 20 },
  { key: 'flowIntensity', label: '资金强度', weight: 20 },
  { key: 'priceMomentum', label: '价格动能', weight: 15 },
  { key: 'flowBreadth', label: '资金广度', weight: 15 },
];

export default function RadarGauge({ radar }: { radar: RadarInfo }) {
  const option = useMemo<EChartsOption>(() => {
    const stops = RADAR_SEGMENTS.map((seg) => [seg.max / 100, seg.color] as [number, string]);
    return {
      animationDuration: 600,
      series: [
        {
          type: 'gauge',
          startAngle: 180,
          endAngle: 0,
          min: 0,
          max: 100,
          splitNumber: 4,
          center: ['50%', '64%'],
          radius: '102%',
          axisLine: {
            lineStyle: { width: 14, color: stops },
          },
          pointer: {
            length: '54%',
            width: 4,
            offsetCenter: [0, '-4%'],
            itemStyle: { color: COLORS.ink900 },
          },
          anchor: {
            show: true,
            showAbove: true,
            size: 8,
            itemStyle: { color: COLORS.ink900 },
          },
          axisTick: {
            distance: -20,
            length: 4,
            lineStyle: { color: '#ffffff', width: 1 },
          },
          splitLine: {
            distance: -21,
            length: 16,
            lineStyle: { color: '#ffffff', width: 2 },
          },
          axisLabel: {
            distance: -34,
            color: COLORS.ink400,
            fontSize: 10,
          },
          title: { show: false },
          detail: { show: false },
          data: [{ value: radar.score, name: radar.level }],
        },
      ],
    };
  }, [radar]);

  return (
    <div className="card flex h-full flex-col">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="card-title">
            <Gauge size={15} className="text-ink-400" />
            动向雷达
          </h2>
          <p className="card-subtitle">综合量能 · 爆量广度 · 资金 · 价格动能（0–100 分）</p>
        </div>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-ink-500">
          0–100
        </span>
      </div>

      <div className="relative mt-0.5 shrink-0">
        <ReactECharts option={option} className="h-[208px] w-full" ariaLabel="动向雷达评分仪表盘" />
        <div className="pointer-events-none absolute inset-x-0 bottom-1.5 flex flex-col items-center">
          <span className="tabular text-[30px] font-bold leading-none tracking-tight text-ink-900">
            {radar.score.toFixed(1)}
          </span>
          <span className="mt-1.5 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-600">
            {radar.level}
          </span>
        </div>
      </div>

      <div className="mt-auto space-y-2 pt-1">
        {COMPONENT_ROWS.map((row) => {
          const value = Math.max(0, Math.min(1, radar.components[row.key]));
          return (
            <div key={row.key}>
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-ink-500">
                  {row.label}
                  <span className="ml-1 text-ink-300">· 权重 {row.weight}%</span>
                </span>
                <span className="tabular font-medium text-ink-700">{Math.round(value * 100)}</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-rose-400 to-rose-500 transition-[width] duration-500"
                  style={{ width: `${value * 100}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
