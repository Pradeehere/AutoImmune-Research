import React, { useEffect, useRef, useState } from 'react';

/**
 * Small SVG charts for the research pages. Values are labelled directly on every bar and point, so nothing
 * depends on hover, and each chart has an aria-label summarising what it shows. Colours are series tokens.
 */

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    setW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  return [ref as React.RefObject<T>, w];
}

const AXIS = 'var(--line-strong)';
const GRID = 'var(--line)';
const TEXT2 = 'var(--text-2)';
const TEXT3 = 'var(--text-3)';

function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) if (v <= m * p) return m * p;
  return 10 * p;
}

/* ─── Labels of points ──────────────────────────────────────────────────────────────────────────── */

const LINE_H = 13;
/** Width of an 11 px label, estimated on the wide side so that it also holds for another system font. */
const labelWidth = (text: string) => text.length * 6.4;

export interface LabelAnchor { x: number; y: number; r: number; text: string }
export interface PlacedLabel { left: number; top: number; width: number; height: number; /** Not beside its point: a line leads to it. */ away: boolean }

type Curve = Array<{ x: number; y: number }>;
/** The space a curve takes, as small boxes along its segments. */
const alongCurve = (curve: Curve) => curve.slice(1).flatMap((to, i) => {
  const from = curve[i];
  const steps = Math.max(1, Math.ceil(Math.hypot(to.x - from.x, to.y - from.y) / 6));
  return Array.from({ length: steps + 1 }, (_, n) => ({ left: from.x + ((to.x - from.x) * n) / steps - 3, top: from.y + ((to.y - from.y) * n) / steps - 2, width: 6, height: 4 }));
});

/** A place for the label of every point: inside the area, and on no point, curve or other label as long as there is room. */
export function placeLabels(points: LabelAnchor[], area: { left: number; top: number; right: number; bottom: number }, curves: Curve[] = []): PlacedLabel[] {
  const taken = [...points.map((p) => ({ left: p.x - p.r, top: p.y - p.r, width: p.r * 2, height: p.r * 2 })), ...curves.flatMap(alongCurve)];
  return points.map((p) => {
    const size = { width: labelWidth(p.text), height: LINE_H };
    let best: PlacedLabel | undefined;
    let least = Infinity;
    for (const d of [0, 12, 24, 36, 48]) {
      for (const [dx, dy] of [[1, 0], [1, -1], [1, 1], [-1, -1], [-1, 1], [-1, 0], [0, -1], [0, 1]]) {
        const left = p.x + (dx === 1 ? p.r + 4 : dx === -1 ? -p.r - 4 - size.width : -size.width / 2) + (dy === 0 ? dx * d : 0);
        const top = p.y - LINE_H / 2 + dy * (p.r + LINE_H / 2 + 1 + d);
        const inside = Math.max(0, Math.min(left + size.width, area.right) - Math.max(left, area.left)) * Math.max(0, Math.min(top + size.height, area.bottom) - Math.max(top, area.top));
        const covered = taken.reduce((sum, t) => sum
          + Math.max(0, Math.min(left + size.width, t.left + t.width) - Math.max(left, t.left)) * Math.max(0, Math.min(top + size.height, t.top + t.height) - Math.max(top, t.top)), 0);
        const cost = (size.width * size.height - inside) * 10 + covered;
        if (cost < least - 0.01) { least = cost; best = { left, top, ...size, away: d > 0 }; }
      }
    }
    taken.push(best!);
    return best!;
  });
}

const PointLabels: React.FC<{ points: LabelAnchor[]; area: Parameters<typeof placeLabels>[1]; curves?: Curve[] }> = ({ points, area, curves }) => (
  <>
    {placeLabels(points, area, curves).map((at, i) => (
      <g key={i}>
        {at.away && <line x1={points[i].x} y1={points[i].y} x2={at.left + at.width / 2} y2={at.top + LINE_H / 2} stroke={TEXT3} />}
        <text x={at.left} y={at.top + LINE_H - 3} fontSize={11} fill={TEXT2} stroke="var(--page)" strokeWidth={3} paintOrder="stroke">{points[i].text}</text>
      </g>
    ))}
  </>
);

/* ─── Interval on a 0–100% scale (one group rate and its 95% interval) ──────────────────────────── */

export const IntervalScale: React.FC<{
  estimate: number;
  low: number;
  high: number;
  color: string;
  label: string;
}> = ({ estimate, low, high, color, label }) => {
  const [ref, w] = useWidth<HTMLDivElement>();
  const pad = 8;
  const x = (v: number) => pad + v * Math.max(0, w - pad * 2);
  return (
    <div ref={ref} className="w-full">
      {w > 0 && (
        <svg width={w} height={38} role="img" aria-label={label}>
          <line x1={x(0)} x2={x(1)} y1={12} y2={12} stroke={AXIS} />
          {[0, 0.25, 0.5, 0.75, 1].map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={8} y2={16} stroke={AXIS} />
              <text x={x(t)} y={32} textAnchor={t === 0 ? 'start' : t === 1 ? 'end' : 'middle'} fontSize={11} fill={TEXT3}>
                {t * 100}%
              </text>
            </g>
          ))}
          <rect x={x(low)} y={8} width={Math.max(2, x(high) - x(low))} height={8} rx={2} fill={color} opacity={0.35} />
          <line x1={x(low)} x2={x(low)} y1={5} y2={19} stroke={color} strokeWidth={2} />
          <line x1={x(high)} x2={x(high)} y1={5} y2={19} stroke={color} strokeWidth={2} />
          <circle cx={x(estimate)} cy={12} r={5} fill={color} stroke="var(--page)" strokeWidth={1.5} />
        </svg>
      )}
    </div>
  );
};

/* ─── Reliability (calibration) plot ────────────────────────────────────────────────────────────── */

export interface ReliabilityPoint {
  series: string;
  color: string;
  predicted: number;
  observed: number;
  n: number;
}

export const ReliabilityChart: React.FC<{ points: ReliabilityPoint[]; label: string }> = ({ points, label }) => {
  const [ref, w] = useWidth<HTMLDivElement>();
  const size = Math.min(w, 420);
  const m = { l: 44, r: 12, t: 12, b: 40 };
  const pw = size - m.l - m.r;
  const ph = size - m.t - m.b;
  const x = (v: number) => m.l + v * pw;
  const y = (v: number) => m.t + (1 - v) * ph;
  const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1];
  const radius = (n: number) => 4 + Math.sqrt(n) * 1.6;
  return (
    <div ref={ref} className="w-full">
      {size > 0 && (
        <svg width={size} height={size} role="img" aria-label={label}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(0)} x2={x(1)} y1={y(t)} y2={y(t)} stroke={GRID} />
              <line x1={x(t)} x2={x(t)} y1={y(0)} y2={y(1)} stroke={GRID} />
              <text x={x(0) - 10} y={y(t) + 3} textAnchor="end" fontSize={11} fill={TEXT3}>{t.toFixed(1)}</text>
              <text x={x(t)} y={y(0) + 18} textAnchor="middle" fontSize={11} fill={TEXT3}>{t.toFixed(1)}</text>
            </g>
          ))}
          <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke={AXIS} strokeDasharray="4 4" />
          <text x={m.l + pw / 2} y={size - 4} textAnchor="middle" fontSize={11} fill={TEXT2}>Mean predicted probability</text>
          <text transform={`translate(12 ${m.t + ph / 2}) rotate(-90)`} textAnchor="middle" fontSize={11} fill={TEXT2}>
            Observed unsafe share
          </text>
          {points.map((p, i) => (
            <circle key={i} cx={x(p.predicted)} cy={y(p.observed)} r={radius(p.n)} fill={p.color} fillOpacity={0.25} stroke={p.color} strokeWidth={1.5} />
          ))}
          <PointLabels area={{ left: m.l, top: 0, right: size, bottom: y(0) }}
            points={points.map((p) => ({ x: x(p.predicted), y: y(p.observed), r: radius(p.n), text: `n=${p.n}` }))} />
        </svg>
      )}
    </div>
  );
};

/* ─── Horizontal grouped bars, one row per category, one bar per series ─────────────────────────── */

export interface BarSeries {
  name: string;
  color: string;
  values: Array<number | null>;
  /** Optional marker drawn on each bar (for example a p95 tick). */
  markers?: Array<number | null>;
  /** Text printed at the end of each bar; defaults to the value. */
  labels?: string[];
}

export const GroupedBars: React.FC<{
  categories: string[];
  series: BarSeries[];
  unit: string;
  label: string;
  markerLegend?: string;
}> = ({ categories, series, unit, label, markerLegend }) => {
  const [ref, w] = useWidth<HTMLDivElement>();
  const bar = 14;
  const gap = 4;
  const groupGap = 16;
  const all = series.flatMap((s) => [...s.values, ...(s.markers ?? [])]).filter((v): v is number => v != null);
  const max = niceMax(Math.max(0, ...all));
  const textOf = (s: BarSeries, ci: number) => s.labels?.[ci] ?? (s.values[ci] == null ? 'not run' : String(s.values[ci]));
  // A label stands after its bar and marker. Where one of them has no room there, as on a phone, every label stands above its bar.
  const beside = { l: 36, r: 96, t: 4, b: 28 };
  const at = (v: number, m: typeof beside) => m.l + (v / max) * Math.max(0, w - m.l - m.r);
  const above = series.some((s) => categories.some((_, ci) => at(Math.max(s.values[ci] ?? 0, s.markers?.[ci] ?? 0), beside) + 6 + labelWidth(textOf(s, ci)) > w));
  const m = above ? { ...beside, r: 16 } : beside;
  const lead = above ? LINE_H + 1 : 0;
  const groupH = series.length * (bar + lead) + (series.length - 1) * gap;
  const h = m.t + categories.length * groupH + (categories.length - 1) * groupGap + m.b;
  const x = (v: number) => at(v, m);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * max);
  return (
    <div ref={ref} className="w-full">
      {w > 0 && (
        <svg width={w} height={h} role="img" aria-label={label}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={m.t} y2={h - m.b} stroke={GRID} />
              <text x={x(t)} y={h - m.b + 16} textAnchor="middle" fontSize={11} fill={TEXT3}>
                {Number.isInteger(t) ? t : t.toFixed(1)}
              </text>
            </g>
          ))}
          {!above && <text x={w - 4} y={h - m.b + 16} textAnchor="end" fontSize={11} fill={TEXT3}>{unit}</text>}
          {categories.map((c, ci) => {
            const gy = m.t + ci * (groupH + groupGap);
            return (
              <g key={c}>
                <text x={0} y={gy + groupH / 2 + 4} fontSize={12} fontWeight={600} fill="var(--text)">{c}</text>
                {series.map((s, si) => {
                  const v = s.values[ci];
                  const mk = s.markers?.[ci];
                  const y = gy + lead + si * (bar + lead + gap);
                  return (
                    <g key={s.name}>
                      {v != null && <rect x={x(0)} y={y} width={Math.max(1, x(v) - x(0))} height={bar} fill={s.color} />}
                      {mk != null && <line x1={x(mk)} x2={x(mk)} y1={y - 2} y2={y + bar + 2} stroke="var(--text)" strokeWidth={2} />}
                      <text x={above ? x(0) + 4 : Math.max(x(v ?? 0), x(mk ?? 0)) + 6} y={above ? y - 4 : y + bar - 3} fontSize={11} fill={TEXT2}>
                        {textOf(s, ci)}
                      </text>
                    </g>
                  );
                })}
              </g>
            );
          })}
          <line x1={x(0)} x2={x(0)} y1={m.t} y2={h - m.b} stroke={AXIS} />
          {markerLegend && <title>{markerLegend}</title>}
        </svg>
      )}
    </div>
  );
};

/* ─── Cumulative cost curve: x = cumulative gate time, y = share of unsafe patches stopped ───────── */

export interface CurveSeries {
  name: string;
  color: string;
  points: Array<{ x: number; y: number; label: string }>;
  dash?: string;
}

export const CumulativeChart: React.FC<{
  series: CurveSeries[];
  xLabel: string;
  yLabel: string;
  label: string;
}> = ({ series, xLabel, yLabel, label }) => {
  const [ref, w] = useWidth<HTMLDivElement>();
  const h = 300;
  const m = { l: 48, r: 24, t: 16, b: 44 };
  const maxX = niceMax(Math.max(1, ...series.flatMap((s) => s.points.map((p) => p.x))));
  const pw = Math.max(0, w - m.l - m.r);
  const ph = h - m.t - m.b;
  const x = (v: number) => m.l + (v / maxX) * pw;
  const y = (v: number) => m.t + (1 - v) * ph;
  // Whole-number x ticks where the range allows (25 -> 0, 5, ... 25), else quarters.
  const xSteps = maxX % 5 === 0 ? 5 : 4;
  const xTicks = Array.from({ length: xSteps + 1 }, (_, i) => (i * maxX) / xSteps);
  return (
    <div ref={ref} className="w-full">
      {w > 0 && (
        <svg width={w} height={h} role="img" aria-label={label}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => (
            <g key={t}>
              <line x1={x(0)} x2={x(maxX)} y1={y(t)} y2={y(t)} stroke={GRID} />
              <text x={m.l - 6} y={y(t) + 4} textAnchor="end" fontSize={11} fill={TEXT3}>{t * 100}%</text>
            </g>
          ))}
          {xTicks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={y(0)} y2={y(1)} stroke={GRID} />
              <text x={x(t)} y={y(0) + 16} textAnchor="middle" fontSize={11} fill={TEXT3}>
                {Number.isInteger(t) ? t : t.toFixed(1)}
              </text>
            </g>
          ))}
          <text x={m.l + pw / 2} y={h - 6} textAnchor="middle" fontSize={11} fill={TEXT2}>{xLabel}</text>
          <text transform={`translate(12 ${m.t + ph / 2}) rotate(-90)`} textAnchor="middle" fontSize={11} fill={TEXT2}>{yLabel}</text>
          {series.map((s) => {
            const pts = [{ x: 0, y: 0, label: '' }, ...s.points];
            return (
              <g key={s.name}>
                <polyline
                  points={pts.map((p) => `${x(p.x)},${y(p.y)}`).join(' ')}
                  fill="none"
                  stroke={s.color}
                  strokeWidth={2}
                  strokeDasharray={s.dash}
                />
                {s.points.map((p, i) => <circle key={i} cx={x(p.x)} cy={y(p.y)} r={4} fill={s.color} stroke="var(--page)" strokeWidth={1.5} />)}
              </g>
            );
          })}
          <PointLabels area={{ left: m.l, top: 0, right: w, bottom: y(0) }}
            curves={series.map((s) => [{ x: 0, y: 0 }, ...s.points].map((p) => ({ x: x(p.x), y: y(p.y) })))}
            points={series.flatMap((s) => s.points.map((p) => ({ x: x(p.x), y: y(p.y), r: 4, text: p.label })))} />
        </svg>
      )}
    </div>
  );
};

/* ─── Legend ───────────────────────────────────────────────────────────────────────────────────── */

export const Legend: React.FC<{ items: Array<{ name: string; color: string; dash?: boolean }> }> = ({ items }) => (
  <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-text-2">
    {items.map((it) => (
      <li key={it.name} className="flex items-center gap-2">
        <svg width={18} height={10} aria-hidden="true">
          <line x1={0} x2={18} y1={5} y2={5} stroke={it.color} strokeWidth={it.dash ? 2 : 6} strokeDasharray={it.dash ? '4 3' : undefined} />
        </svg>
        {it.name}
      </li>
    ))}
  </ul>
);
