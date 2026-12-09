import { useMemo, useState } from "react";
import "./chart.css";

export interface Series { key: string; label: string; colour: string; values: (number | null)[]; dashed?: boolean }

/** A plain multi-line chart with a crosshair readout. One y axis; bands mark spans worth naming (peak days). */
export function LineChart({ series, xLabel, format, ariaLabel, bands = [], yMin, height = 280 }:
  { series: Series[]; xLabel: (i: number) => string; format: (v: number) => string; ariaLabel: string;
    bands?: { from: number; to: number; label: string }[]; yMin?: number; height?: number }) {
  const W = 920, H = height, L = 64, R = 16, T = 18, B = 34;
  const n = Math.max(...series.map((s) => s.values.length));
  const [hover, setHover] = useState<number | null>(null);
  const [lo, hi] = useMemo(() => {
    const all = series.flatMap((s) => s.values.filter((v): v is number => v != null && Number.isFinite(v)));
    const mn = yMin ?? Math.min(0, ...all);
    const mx = Math.max(...all);
    return [mn, mx + (mx - mn) * 0.08 || 1];
  }, [series, yMin]);
  const x = (i: number) => L + (i / Math.max(1, n - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const ticks = Array.from({ length: 5 }, (_, k) => lo + ((hi - lo) * k) / 4);
  const path = (vs: (number | null)[]) => vs.map((v, i) => (v == null || !Number.isFinite(v) ? "" : `${i === 0 || vs[i - 1] == null ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`)).join(" ");
  const step = Math.max(1, Math.round(n / 8));
  return (
    <div className="chart">
      <div className="legend">
        {series.map((s) => <span key={s.key}><i style={{ background: s.colour }} className={s.dashed ? "dashed" : ""} />{s.label}</span>)}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel} onMouseLeave={() => setHover(null)}>
        {bands.map((b) => (
          <g key={b.label}>
            <rect x={x(b.from)} y={T} width={Math.max(2, x(b.to) - x(b.from))} height={H - T - B} className="band" />
            <text x={x(b.from) + 4} y={T + 12} className="axis">{b.label}</text>
          </g>
        ))}
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="axis">{format(t)}</text></g>)}
        {Array.from({ length: n }, (_, i) => i).filter((i) => i % step === 0).map((i) => <text key={i} x={x(i)} y={H - 10} textAnchor="middle" className="axis">{xLabel(i)}</text>)}
        {series.map((s) => <path key={s.key} d={path(s.values)} fill="none" stroke={s.colour} strokeWidth={2} strokeDasharray={s.dashed ? "5 4" : undefined} />)}
        {Array.from({ length: n }, (_, i) => (
          <rect key={i} x={x(i) - (W - L - R) / n / 2} y={T} width={(W - L - R) / n} height={H - T - B} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} className="cross" />}
      </svg>
      <div className="readout num" aria-live="polite">
        {hover == null ? <span>Point at the chart to read values.</span> : (
          <>
            <span className="readout-x">{xLabel(hover)}</span>
            {series.map((s) => <span key={s.key}><i style={{ background: s.colour }} />{s.label}: {s.values[hover] == null ? "–" : format(s.values[hover]!)}</span>)}
          </>
        )}
      </div>
    </div>
  );
}
