import type { SurgeLevel } from '../types/etf';

const STYLES: Record<SurgeLevel, string> = {
  0: 'border-slate-200 bg-slate-50 text-ink-500',
  1: 'border-amber-200 bg-amber-50 text-amber-700',
  2: 'border-orange-200 bg-orange-50 text-orange-700',
  3: 'border-rose-200 bg-rose-50 text-rose-700',
};

interface Props {
  level: SurgeLevel;
  label: string;
  className?: string;
}

/** 三级异常爆量徽章：正常（灰）/ 温和放量（琥珀）/ 显著爆量（橙）/ 极端爆量（红） */
export default function SurgeBadge({ level, label, className = '' }: Props) {
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-medium leading-4 ${STYLES[level]} ${className}`}
    >
      {label}
    </span>
  );
}
