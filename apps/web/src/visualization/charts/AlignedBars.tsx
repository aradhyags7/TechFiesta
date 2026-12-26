/**
 * Grouped horizontal bars on one shared axis (D3 scales, React SVG), one row per
 * vector position and one bar per series. Values are drawn as supplied: no
 * scaling, sorting or score. The axis always includes zero, so negative values
 * grow left of it. Colour is never the only channel: a legend, ring labels on
 * the first row, a per-bar tooltip and a table say which bar is which.
 */
import { useEffect, useRef, useState } from "react";
import { scaleLinear } from "d3";
import { useTokens } from "@/stores/theme";
import { zeroDomain } from "@/utils/fingerprints";

export interface BarSeries {
  id: string;
  color: string;
  values: number[];
}

interface Props {
  /** Row labels, one per vector position. */
  labels: string[];
  series: BarSeries[];
  /** Names the chart and its table for screen readers. */
  label: string;
}

const BAR = 10;
const GAP = 2;
const ROW_PAD = 14;
const M = { top: 22, right: 72, bottom: 6 };
const LEFT_MIN = 156;
const CHAR = 6; // about one 11px character
const fmt = (v: number) => String(v);
/** Axis ticks only: 1200000 as 1.2M. Tooltips and the table keep the supplied value. */
const tickFmt = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 2 }).format;

/** Room for the longest label, but never more than 45% of the chart. */
export function labelGutter(labels: string[], width: number): number {
  const longest = Math.max(0, ...labels.map((l) => l.length));
  return Math.round(Math.min(Math.max(LEFT_MIN, longest * CHAR + 16), Math.max(LEFT_MIN, width * 0.45)));
}
const clip = (l: string, room: number) => {
  const n = Math.floor((room - 16) / CHAR);
  return l.length > n ? `${l.slice(0, Math.max(1, n - 1))}…` : l;
};

/** A bar from zero to x1 with a 4px rounded end away from zero. */
function barPath(x0: number, x1: number, y: number, h: number) {
  const w = Math.abs(x1 - x0);
  const r = Math.min(4, w, h / 2);
  if (w === 0) return "";
  if (x1 >= x0) return `M${x0},${y}H${x1 - r}Q${x1},${y} ${x1},${y + r}V${y + h - r}Q${x1},${y + h} ${x1 - r},${y + h}H${x0}Z`;
  return `M${x0},${y}H${x1 + r}Q${x1},${y} ${x1},${y + r}V${y + h - r}Q${x1},${y + h} ${x1 + r},${y + h}H${x0}Z`;
}

function useWidth(fallback: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => el.clientWidth > 0 && setWidth(el.clientWidth);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

export function AlignedBars({ labels, series, label }: Props) {
  const [host, width] = useWidth(720);
  const [hover, setHover] = useState<{ s: number; f: number } | null>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const { color } = useTokens();

  const rowH = series.length * (BAR + GAP) - GAP + ROW_PAD;
  const height = M.top + labels.length * rowH + M.bottom;
  const left = labelGutter(labels, width);
  const x = scaleLinear().domain(zeroDomain(series.flatMap((s) => s.values))).nice().range([left, Math.max(left + 80, width - M.right)]);
  const x0 = x(0);
  const ticks = x.ticks(5);
  const barY = (f: number, s: number) => M.top + f * rowH + ROW_PAD / 2 + s * (BAR + GAP);
  const tip = hover && series[hover.s] ? { ...hover, v: series[hover.s]!.values[hover.f] } : null;

  return (
    <div className="flex min-h-0 flex-col">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 px-3 pt-2 text-[11px] text-fg" aria-label="Legend">
        {series.map((s) => (
          <li key={s.id} className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2.5 rounded-sm" style={{ background: s.color }} />
            {s.id}
          </li>
        ))}
      </ul>
      <div ref={host} className="relative">
        <svg width={width} height={height} className="block" role="img" aria-label={`${label}. ${labels.length} positions for ${series.map((s) => s.id).join(", ")}. Values as supplied. Open the table for each value.`}>
          <g aria-hidden>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={M.top - 4} y2={height - M.bottom} stroke={color.border} strokeWidth={1} />
                <text x={x(t)} y={M.top - 8} textAnchor="middle" fontSize={10} fill={color.fgMuted}>{tickFmt(t)}</text>
              </g>
            ))}
            {labels.map((l, f) => (
              <text key={l} x={left - 8} y={M.top + f * rowH + rowH / 2} dy="0.32em" textAnchor="end" fontSize={11} fill={color.fgMuted}>{clip(l, left)}</text>
            ))}
            {series.map((s, si) =>
              s.values.map((v, f) => (
                <path key={`${s.id}/${f}`} d={barPath(x0, x(v), barY(f, si), BAR)} fill={s.color} opacity={hover && (hover.s !== si || hover.f !== f) ? 0.45 : 1} />
              )),
            )}
            {series.map((s, si) => {
              const v = s.values[0];
              if (v === undefined) return null;
              const end = x(v);
              return (
                <text key={s.id} x={v >= 0 ? end + 4 : end - 4} y={barY(0, si) + BAR / 2} dy="0.32em" textAnchor={v >= 0 ? "start" : "end"} fontSize={10} fill={color.fg}>{s.id}</text>
              );
            })}
            <line x1={x0} x2={x0} y1={M.top - 4} y2={height - M.bottom} stroke={color.fgMuted} strokeWidth={1} data-zero />
            {series.map((s, si) =>
              s.values.map((_, f) => (
                <rect
                  key={`hit/${s.id}/${f}`}
                  x={left}
                  y={barY(f, si) - GAP / 2}
                  width={Math.max(0, width - left - M.right / 2)}
                  height={BAR + GAP}
                  fill="transparent"
                  onMouseEnter={() => setHover({ s: si, f })}
                  onMouseLeave={() => setHover(null)}
                />
              )),
            )}
          </g>
        </svg>
        {tip && tip.v !== undefined && (
          <div
            role="tooltip"
            className="pointer-events-none absolute rounded border border-border bg-surface px-2 py-1 text-[11px] text-fg shadow"
            style={{ left: Math.min(width - 200, x(Math.max(0, tip.v)) + 12), top: barY(tip.f, tip.s) - 6 }}
          >
            {series[tip.s]!.id} · {labels[tip.f]} · <span className="font-mono">{fmt(tip.v)}</span>
          </div>
        )}
      </div>
      <details className="border-t border-border text-xs" onToggle={(e) => setTableOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer px-3 py-1.5 text-fg-muted hover:text-fg">Show as table</summary>
        {tableOpen && (
          <div className="max-h-56 overflow-auto px-3 pb-2">
            <table className="w-full font-mono" aria-label={label}>
              <thead className="text-left text-fg-muted">
                <tr>
                  <th className="font-bold">Position</th>
                  {series.map((s) => <th key={s.id} className="text-right font-bold">{s.id}</th>)}
                </tr>
              </thead>
              <tbody>
                {labels.map((l, f) => (
                  <tr key={l}>
                    <td className="font-serif">{l}</td>
                    {series.map((s) => <td key={s.id} className="text-right">{s.values[f] === undefined ? "Unavailable" : fmt(s.values[f]!)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}
