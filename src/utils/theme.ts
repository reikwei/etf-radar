/** 图表配色与阈值常量（阈值需与 scripts/etf_universe.py 保持一致） */

export const COLORS = {
  up: '#e11d48',
  upSoft: '#fff1f2',
  upMid: '#fb7185',
  down: '#16a34a',
  downSoft: '#f0fdf4',
  downMid: '#4ade80',
  flat: '#94a3b8',
  ink900: '#0f172a',
  ink700: '#334155',
  ink500: '#64748b',
  ink400: '#94a3b8',
  ink300: '#cbd5e1',
  ink200: '#e2e8f0',
  grid: '#f1f5f9',
  barNormal: '#93c5fd',
  barMild: '#fbbf24',
  barSignificant: '#fb923c',
  barExtreme: '#e11d48',
  lineAvg: '#64748b',
} as const;

/** 9 大宽基分组配色（顺序与 GROUPS 一致） */
export const GROUP_COLORS = [
  '#3b82f6', // 沪深300
  '#ef4444', // 上证50
  '#f59e0b', // 中证500
  '#10b981', // 中证1000
  '#8b5cf6', // 中证A500
  '#ec4899', // 创业板
  '#06b6d4', // 科创50
  '#84cc16', // 中证2000
  '#94a3b8', // 上证指数
];

/** 与后端一致的三级异常爆量阈值（已调整时段系数后） */
export const SURGE_THRESHOLDS = {
  mild: 1.5,
  significant: 2.5,
  extreme: 4.0,
} as const;

/** 雷达仪表盘分段（0-30 / 30-50 / 50-70 / 70-85 / 85-100） */
export const RADAR_SEGMENTS = [
  { max: 30, label: '低迷', color: '#cbd5e1' },
  { max: 50, label: '观望', color: '#60a5fa' },
  { max: 70, label: '活跃', color: '#f59e0b' },
  { max: 85, label: '爆量', color: '#fb923c' },
  { max: 100, label: '极热', color: '#e11d48' },
];

export function burstLevelColor(burstRatio: number): string {
  if (burstRatio >= SURGE_THRESHOLDS.extreme) return COLORS.barExtreme;
  if (burstRatio >= SURGE_THRESHOLDS.significant) return COLORS.barSignificant;
  if (burstRatio >= SURGE_THRESHOLDS.mild) return COLORS.barMild;
  return COLORS.barNormal;
}
