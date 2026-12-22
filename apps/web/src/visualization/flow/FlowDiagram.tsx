/**
 * AFCE flow diagram (SVG, D3 for paths and pan/zoom). Each band is a transfer and
 * its width is the observed amount. The solid strip along its top edge is the
 * attributed amount on the same scale, drawn only when exactly one allocation
 * names the transfer. A dashed line joins two boxes of the same account; it
 * carries no amount.
 *
 * Every band and box can be reached with the keyboard, and the view offers the
 * allocation table as well.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { linkHorizontal, select as d3select, zoom as d3zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from "d3";
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { color } from "@/styles/tokens";
import { formatMinorExact } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import type { FlowGeometry } from "./flowLayout";
import type { FlowBand, FlowBox, TimeExpandedFlow } from "./timeExpanded";

export interface FlowDiagramProps {
  flow: TimeExpandedFlow;
  geometry: FlowGeometry;
  /** Transfers to bring out. null dims nothing. */
  highlight: ReadonlySet<string> | null;
  selectedBand: string | null;
  selectedAccount: string | null;
  partial: boolean;
  /** The view is fitted again whenever this changes (another run or currency). */
  fitKey: string;
  onSelectBand: (band: FlowBand) => void;
  onSelectBox: (box: FlowBox) => void;
  label: string;
}

const band = linkHorizontal<{ source: [number, number]; target: [number, number] }, [number, number]>();
const FONT = "JetBrains Mono, ui-monospace, monospace";

export function FlowDiagram(props: FlowDiagramProps) {
  const { flow, geometry, highlight, selectedBand, selectedAccount, partial, fitKey, onSelectBand, onSelectBox, label } = props;
  const host = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const zoom = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const [transform, setTransform] = useState<ZoomTransform>(zoomIdentity);
  const [tip, setTip] = useState<{ band: FlowBand; x: number; y: number } | null>(null);
  const fitted = useRef<string | null>(null);

  const bandsById = useMemo(() => new Map(flow.bands.map((b) => [b.id, b])), [flow]);
  const boxesById = useMemo(() => new Map(flow.boxes.map((b) => [b.id, b])), [flow]);
  /** Accounts drawn more than once get the time their box opened in the label. */
  const repeated = useMemo(() => {
    const seen = new Map<string, number>();
    for (const b of flow.boxes) seen.set(b.account, (seen.get(b.account) ?? 0) + 1);
    return seen;
  }, [flow]);

  const fit = () => {
    const el = host.current;
    if (!el || !svg.current || !zoom.current || geometry.width === 0) return;
    const k = Math.min(el.clientWidth / geometry.width, el.clientHeight / geometry.height, 1.6);
    const t = zoomIdentity.translate((el.clientWidth - geometry.width * k) / 2, (el.clientHeight - geometry.height * k) / 2).scale(k);
    d3select(svg.current).call(zoom.current.transform, t);
  };
  const latestFit = useRef(fit);
  useEffect(() => {
    latestFit.current = fit;
  });

  useEffect(() => {
    const z = d3zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.05, 4])
      .on("zoom", (e: { transform: ZoomTransform }) => setTransform(e.transform));
    zoom.current = z;
    const s = d3select(svg.current!).call(z).on("dblclick.zoom", null);
    const resize = new ResizeObserver(() => latestFit.current());
    resize.observe(host.current!);
    return () => {
      resize.disconnect();
      s.on(".zoom", null);
    };
  }, []);

  useEffect(() => {
    if (fitted.current === fitKey || geometry.width === 0) return;
    fitted.current = fitKey;
    latestFit.current();
  }, [fitKey, geometry]);

  const showTip = (b: FlowBand, x: number, y: number) => setTip({ band: b, x, y });
  const midpoint = (id: string) => {
    const g = geometry.bands.find((x) => x.id === id)!;
    return transform.apply([(g.x0 + g.x1) / 2, (g.y0 + g.y1) / 2]);
  };
  const dimmed = (id: string) => highlight !== null && !highlight.has(id) && id !== selectedBand;

  return (
    <div
      ref={host}
      className="relative h-full w-full overflow-hidden"
      role="group"
      aria-label={`${label}: ${flow.boxes.length} boxes, ${flow.bands.length} transfers`}
      data-testid="flow-diagram"
    >
      <svg ref={svg} className="absolute inset-0 h-full w-full cursor-grab" onPointerLeave={() => setTip(null)}>
        <g transform={transform.toString()}>
          {geometry.continuations.map((c) => (
            <line
              key={c.id}
              x1={c.x0}
              y1={c.y0}
              x2={c.x1}
              y2={c.y1}
              stroke={color.fgMuted}
              strokeOpacity={highlight ? 0.15 : 0.5}
              strokeDasharray="4 4"
              aria-hidden="true"
            />
          ))}
          {geometry.bands.map((g) => {
            const b = bandsById.get(g.id)!;
            const path = band({ source: [g.x0, g.y0], target: [g.x1, g.y1] })!;
            const selected = g.id === selectedBand;
            const faint = dimmed(g.id);
            const attributed = b.attributedMinor === null ? 0 : Math.max(1, b.attributedMinor * geometry.scale);
            // Along the top edge of the observed band, so both widths can be compared directly.
            const shift = (attributed - g.width) / 2;
            const several = b.allocations.length > 1;
            return (
              <g key={g.id} opacity={faint ? 0.15 : 1} data-band={g.id}>
                {selected && <path d={path} fill="none" stroke={color.accent} strokeOpacity={0.45} strokeWidth={g.width + 6} />}
                <path d={path} fill="none" stroke={color.fgMuted} strokeOpacity={0.3} strokeWidth={g.width} />
                {attributed > 0 && (
                  <path
                    d={band({ source: [g.x0, g.y0 + shift], target: [g.x1, g.y1 + shift] })!}
                    fill="none"
                    stroke={color.accent}
                    strokeOpacity={0.9}
                    strokeWidth={attributed}
                  />
                )}
                {several && (
                  <text x={(g.x0 + g.x1) / 2} y={(g.y0 + g.y1) / 2 - g.width / 2 - 4} textAnchor="middle" fontSize={10} fontFamily={FONT} fill={color.review}>
                    {b.allocations.length} allocations, not combined
                  </text>
                )}
                <path
                  d={path}
                  fill="none"
                  stroke="transparent"
                  strokeWidth={Math.max(10, g.width + 4)}
                  className="cursor-pointer outline-none focus-visible:[stroke:rgb(45_212_191/0.35)]"
                  pointerEvents="stroke"
                  tabIndex={0}
                  role="button"
                  aria-pressed={selected}
                  aria-label={bandLabel(b)}
                  onClick={() => onSelectBand(b)}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelectBand(b))}
                  onPointerMove={(e) => {
                    const r = host.current!.getBoundingClientRect();
                    showTip(b, e.clientX - r.left, e.clientY - r.top);
                  }}
                  onPointerLeave={() => setTip(null)}
                  onFocus={() => {
                    const [x, y] = midpoint(g.id);
                    showTip(b, x, y);
                  }}
                  onBlur={() => setTip(null)}
                />
              </g>
            );
          })}
          {geometry.boxes.map((g) => {
            const box = boxesById.get(g.id)!;
            const selected = box.account === selectedAccount;
            const text = repeated.get(box.account)! > 1 && box.openedAt ? `${box.account} · ${formatUtc(box.openedAt).replace(" UTC", "")}` : box.account;
            return (
              <g
                key={g.id}
                data-box={g.id}
                className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-accent [&:focus-visible>rect]:[stroke-width:3px]"
                tabIndex={0}
                role="button"
                aria-pressed={selected}
                aria-label={`Account ${box.account}${box.openedAt ? `, from ${formatUtc(box.openedAt)}` : ""}`}
                onClick={() => onSelectBox(box)}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelectBox(box))}
              >
                <rect
                  x={g.x0}
                  y={g.y0}
                  width={g.x1 - g.x0}
                  height={g.y1 - g.y0}
                  rx={2}
                  fill={selected ? color.accent : color.fg}
                  fillOpacity={selected ? 1 : 0.85}
                  stroke={selected ? color.fg : "none"}
                  strokeWidth={2}
                />
                <text
                  x={g.x1 + 6}
                  y={(g.y0 + g.y1) / 2}
                  dominantBaseline="middle"
                  fontSize={11}
                  fontFamily={FONT}
                  fill={color.fg}
                  stroke={color.surface}
                  strokeWidth={4}
                  strokeLinejoin="round"
                  paintOrder="stroke"
                >
                  {text}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
      {partial && (
        <div className="pointer-events-none absolute inset-0 rounded border-2 border-dashed border-review/70" aria-hidden="true" />
      )}
      {tip && <Tooltip {...tip} host={host.current} />}
      <div className="absolute top-3 right-3 flex flex-col gap-1">
        <Button size="icon" variant="outline" aria-label="Fit diagram to view" onClick={fit}><Maximize /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom in" onClick={() => zoom.current && d3select(svg.current!).call(zoom.current.scaleBy, 1.25)}><ZoomIn /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom out" onClick={() => zoom.current && d3select(svg.current!).call(zoom.current.scaleBy, 0.8)}><ZoomOut /></Button>
      </div>
    </div>
  );
}

/** What a band says to a screen reader: the same values as the tooltip. */
export function bandLabel(b: FlowBand): string {
  const observed = `observed ${formatMinorExact(b.observedMinor, b.currency)}`;
  return `${b.id}, ${b.from} to ${b.to}, ${formatUtc(b.timestamp)}, ${observed}, ${attributedText(b)}`;
}

function attributedText(b: FlowBand): string {
  if (b.allocations.length === 0) return "no allocation in this run";
  if (b.allocations.length > 1) return `${b.allocations.length} allocations, not combined`;
  const a = b.allocations[0]!;
  if (b.attributedMinor === null) return `allocation ${a.allocation_id} is in ${a.currency}, not ${b.currency}`;
  return `attributed ${formatMinorExact(b.attributedMinor, b.currency)} (${a.allocation_id})`;
}

function Tooltip({ band: b, x, y, host }: { band: FlowBand; x: number; y: number; host: HTMLDivElement | null }) {
  // Kept inside the diagram: flipped to the left or above near the far edges.
  const width = host?.clientWidth ?? 0;
  const height = host?.clientHeight ?? 0;
  const style = {
    left: x > width - 300 ? undefined : x + 14,
    right: x > width - 300 ? width - x + 14 : undefined,
    top: y > height - 150 ? undefined : y + 14,
    bottom: y > height - 150 ? height - y + 14 : undefined,
  };
  return (
    <div role="tooltip" className="pointer-events-none absolute z-10 w-72 rounded-md border border-border bg-surface-2 p-2 text-xs shadow-lg" style={style}>
      <p className="font-mono">{b.id} · {b.from} → {b.to}</p>
      <p className="mb-1 text-fg-muted">{formatUtc(b.timestamp, { withDate: true })}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono">
        <dt className="font-sans text-fg-muted">Observed</dt>
        <dd className="text-right">{formatMinorExact(b.observedMinor, b.currency)}</dd>
        <dt className="font-sans text-fg-muted">Attributed</dt>
        <dd className="text-right">
          {b.attributedMinor !== null ? formatMinorExact(b.attributedMinor, b.currency) : <span className="font-sans italic text-fg-muted">{b.allocations.length > 1 ? "Not combined" : "Unavailable"}</span>}
        </dd>
      </dl>
      {b.allocations.length > 1 && (
        <ul className="mt-1 space-y-0.5 font-mono">
          {b.allocations.map((a) => (
            <li key={a.allocation_id}>{a.allocation_id}: {formatMinorExact(a.amount_minor, a.currency)}</li>
          ))}
        </ul>
      )}
      {b.allocations.length === 1 && <p className="mt-1 font-mono text-fg-muted">Allocation {b.allocations[0]!.allocation_id}</p>}
      {b.allocations.length !== 1 && <p className="mt-1 text-fg-muted">{attributedText(b)}</p>}
    </div>
  );
}
