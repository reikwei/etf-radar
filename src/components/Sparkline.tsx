interface Props {
  values: number[];
  width?: number;
  height?: number;
}

/** 内联迷你走势图（纯 SVG，红涨绿跌，按首个采样点判断颜色） */
export default function Sparkline({ values, width = 88, height = 28 }: Props) {
  const valid = (values ?? []).filter((v) => Number.isFinite(v));
  if (valid.length < 2) {
    return <span className="text-xs text-ink-300">—</span>;
  }

  const min = Math.min(...valid);
  const max = Math.max(...valid);
  const span = max - min || 1;
  const padY = 3;
  const padX = 1.5;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const coords = valid.map((v, i) => {
    const x = padX + (i / (valid.length - 1)) * innerW;
    const y = height - padY - ((v - min) / span) * innerH;
    return { x, y };
  });
  const points = coords.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const last = coords[coords.length - 1];
  const rising = valid[valid.length - 1] >= valid[0];
  const stroke = rising ? '#e11d48' : '#16a34a';

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="overflow-visible"
      aria-hidden="true"
      role="presentation"
    >
      <polyline
        points={points}
        fill="none"
        stroke={stroke}
        strokeWidth="1.4"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle cx={last.x} cy={last.y} r="1.9" fill={stroke} />
    </svg>
  );
}
