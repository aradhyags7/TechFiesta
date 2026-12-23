/**
 * AFCE flow diagram (SVG, D3 for paths and pan/zoom). Each band is a transfer and
 * its width is the observed amount, drawn as a ribbon of constant thickness; it
 * shades from the sending account's colour to the receiving one's (colour names
 * the account, never a score). The bright strip along its top edge is the attributed
 * amount on the same scale, ended by a line in the accent colour; the rest of the
 * band stays pale. It is drawn only when exactly one allocation names the transfer. A dashed line joins two boxes of the same account; it carries no amount.
 * Band labels: the observed amount where a band leaves, and where a box received
 * more than one transfer, each one's share of what that box received (observed).
 *
 * Every band and box can be reached with the keyboard, and the view offers the
 * allocation table as well.
 */
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { linkHorizontal, select as d3select, zoom as d3zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from "d3";
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTokens } from "@/stores/theme";
import { formatMinor, formatMinorExact } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import type { FlowGeometry } from "./flowLayout";
import { accountColors, accountPositions, formatShare, inflowShares, positionLabel } from "./positions";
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

/** A band as a filled ribbon: the same vertical thickness all along, with smooth S-curves. y0 and y1 are its centre. */
function ribbon(x0: number, y0: number, x1: number, y1: number, w: number): string {
  const xm = (x0 + x1) / 2;
  const [t0, t1] = [y0 - w / 2, y1 - w / 2];
  return `M${x0},${t0}C${xm},${t0} ${xm},${t1} ${x1},${t1}L${x1},${t1 + w}C${xm},${t1 + w} ${xm},${t0 + w} ${x0},${t0 + w}Z`;
}
const FONT = "JetBrains Mono, ui-monospace, monospace";
/** Above this many transfers, only the hovered or selected band is labelled. */
const MAX_LABELLED = 60;
/** Bands at least this wide (layout pixels) carry their labels without a hover. */
const LABEL_MIN_WIDTH = 12;
const CHIP_HEIGHT = 16;
const CHIP_CHARS = 20;

export function FlowDiagram(props: FlowDiagramProps) {
  const { color, categoricalPalette } = useTokens();
  const { flow, geometry, highlight, selectedBand, selectedAccount, partial, fitKey, onSelectBand, onSelectBox, label } = props;
  const host = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const zoom = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const [transform, setTransform] = useState<ZoomTransform>(zoomIdentity);
  const [tip, setTip] = useState<{ band: FlowBand; x: number; y: number } | null>(null);
  const [hot, setHot] = useState<string | null>(null);
  const fitted = useRef<string | null>(null);
  const uid = useId().replace(/[^\w-]/g, "");

  const bandsById = useMemo(() => new Map(flow.bands.map((b) => [b.id, b])), [flow]);
  const boxesById = useMemo(() => new Map(flow.boxes.map((b) => [b.id, b])), [flow]);
  /** Accounts drawn more than once get the time their box opened in the label. */
  const repeated = useMemo(() => {
    const seen = new Map<string, number>();
    for (const b of flow.boxes) seen.set(b.account, (seen.get(b.account) ?? 0) + 1);
    return seen;
  }, [flow]);
  const positions = useMemo(() => accountPositions(flow), [flow]);
  const shares = useMemo(() => inflowShares(flow), [flow]);
  const colors = useMemo(() => accountColors(flow, categoricalPalette, color.unknown), [flow, categoricalPalette, color.unknown]);
  const accountColor = (account: string) => colors.get(account) ?? color.unknown;
  const labelled = flow.bands.length <= MAX_LABELLED;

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

  const showTip = (b: FlowBand, x: number, y: number) => {
    setTip({ band: b, x, y });
    setHot(b.id);
  };
  const hideTip = () => {
    setTip(null);
    setHot(null);
  };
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
      <svg ref={svg} className="absolute inset-0 h-full w-full cursor-grab" onPointerLeave={hideTip}>
        <defs>
          {geometry.bands.map((g, i) => {
            const b = bandsById.get(g.id)!;
            return (
              <linearGradient key={g.id} id={`${uid}-g${i}`} gradientUnits="userSpaceOnUse" x1={g.x0} y1={0} x2={g.x1} y2={0}>
                <stop offset="0%" stopColor={accountColor(b.from)} />
                <stop offset="100%" stopColor={accountColor(b.to)} />
              </linearGradient>
            );
          })}
        </defs>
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
          {geometry.bands.map((g, i) => {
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
                {selected && <path d={ribbon(g.x0, g.y0, g.x1, g.y1, g.width)} fill="none" stroke={color.accent} strokeOpacity={0.8} strokeWidth={3} strokeLinejoin="round" />}
                <path
                  d={ribbon(g.x0, g.y0, g.x1, g.y1, g.width)}
                  fill={`url(#${uid}-g${i})`}
                  fillOpacity={hot === g.id || selected ? 0.6 : hot ? 0.12 : attributed > 0 ? 0.3 : 0.5}
                  className="transition-[fill-opacity] duration-150"
                />
                {attributed > 0 && (
                  <>
                    <path
                      d={ribbon(g.x0, g.y0 + shift, g.x1, g.y1 + shift, attributed)}
                      data-attributed
                      fill={`url(#${uid}-g${i})`}
                      fillOpacity={hot && hot !== g.id && !selected ? 0.3 : 1}
                      className="transition-[fill-opacity] duration-150"
                    />
                    {/* Where the attributed amount ends, so its width can be read against the band's. */}
                    <path
                      d={band({ source: [g.x0, g.y0 + shift + attributed / 2], target: [g.x1, g.y1 + shift + attributed / 2] })!}
                      fill="none"
                      stroke={color.accent}
                      strokeWidth={1.5}
                    />
                  </>
                )}
                {several && (
                  <text
                    x={(g.x0 + g.x1) / 2}
                    y={(g.y0 + g.y1) / 2 - g.width / 2 - 5}
                    textAnchor="middle"
                    fontSize={10}
                    fontFamily={FONT}
                    fill={color.review}
                    stroke={color.canvas}
                    strokeWidth={3}
                    strokeLinejoin="round"
                    paintOrder="stroke"
                  >
                    {b.allocations.length} allocations, not combined
                  </text>
                )}
                <path
                  d={path}
                  fill="none"
                  stroke="transparent"
                  strokeWidth={Math.max(10, g.width + 4)}
                  className="cursor-pointer outline-none focus-visible:stroke-accent/35"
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
                  onPointerLeave={hideTip}
                  onFocus={() => {
                    const [x, y] = midpoint(g.id);
                    showTip(b, x, y);
                  }}
                  onBlur={hideTip}
                />
              </g>
            );
          })}
          {geometry.bands.map((g) => {
            const b = bandsById.get(g.id)!;
            const on = hot === g.id || g.id === selectedBand;
            if (!on && !(labelled && g.width >= LABEL_MIN_WIDTH)) return null;
            const share = shares.get(g.id);
            const label = { fontSize: 10, fontFamily: FONT, fill: color.fg, stroke: color.canvas, strokeWidth: 3, strokeLinejoin: "round" as const, paintOrder: "stroke" };
            return (
              <g key={g.id} opacity={dimmed(g.id) ? 0.15 : 1} pointerEvents="none" aria-hidden="true" data-band-label={g.id}>
                <text x={g.x0 + 6} y={g.y0} dominantBaseline="middle" {...label}>
                  {formatMinor(b.observedMinor, b.currency, { compact: true })}
                </text>
                {share !== undefined && (
                  <text x={g.x1 - 6} y={g.y1} dominantBaseline="middle" textAnchor="end" {...label} fontWeight={700}>
                    {formatShare(share)}
                  </text>
                )}
              </g>
            );
          })}
          {geometry.boxes.map((g) => {
            const box = boxesById.get(g.id)!;
            const selected = box.account === selectedAccount;
            const full = repeated.get(box.account)! > 1 && box.openedAt ? `${box.account} · ${formatUtc(box.openedAt).replace(" UTC", "")}` : box.account;
            const text = full.length > CHIP_CHARS ? `${full.slice(0, CHIP_CHARS - 1)}…` : full;
            const position = positions.get(box.account)!;
            const chipWidth = text.length * 6.6 + 12;
            const cx = (g.x0 + g.x1) / 2;
            return (
              <g
                key={g.id}
                data-box={g.id}
                className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-accent [&:focus-visible>rect]:[stroke-width:3px]"
                tabIndex={0}
                role="button"
                aria-pressed={selected}
                aria-label={`Account ${box.account}${box.openedAt ? `, from ${formatUtc(box.openedAt)}` : ""}, ${positionLabel(position).toLowerCase()}`}
                onClick={() => onSelectBox(box)}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelectBox(box))}
              >
                <title>{full}</title>
                <rect
                  x={g.x0}
                  y={g.y0}
                  width={g.x1 - g.x0}
                  height={g.y1 - g.y0}
                  rx={Math.min(6, (g.x1 - g.x0) / 2)}
                  fill={accountColor(box.account)}
                  stroke={selected ? color.fg : "none"}
                  strokeWidth={2}
                />
                <rect
                  x={cx - chipWidth / 2}
                  y={g.y0 - CHIP_HEIGHT - 4}
                  width={chipWidth}
                  height={CHIP_HEIGHT}
                  rx={5}
                  fill={selected ? color.accent : color.fg}
                />
                <text
                  x={cx}
                  y={g.y0 - 4 - CHIP_HEIGHT / 2}
                  dominantBaseline="central"
                  textAnchor="middle"
                  fontSize={11}
                  fontFamily={FONT}
                  fill={selected ? color.canvas : color.surface}
                >
                  {text}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
      {partial && (
        <div className="pointer-events-none absolute inset-0 rounded-lg border-2 border-dashed border-review/70" aria-hidden="true" />
      )}
      {tip && (
        <Tooltip
          {...tip}
          host={host.current}
          fromColor={accountColor(tip.band.from)}
          toColor={accountColor(tip.band.to)}
          accent={color.accent}
          share={shares.get(tip.band.id)}
        />
      )}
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

interface TooltipProps {
  band: FlowBand;
  x: number;
  y: number;
  host: HTMLDivElement | null;
  fromColor: string;
  toColor: string;
  accent: string;
  share: number | undefined;
}

function Dot({ color }: { color: string }) {
  return <span className="inline-block size-2 shrink-0 rounded-full" style={{ background: color }} aria-hidden="true" />;
}

function Tooltip({ band: b, x, y, host, fromColor, toColor, accent, share }: TooltipProps) {
  // Kept inside the diagram: flipped to the left or above near the far edges.
  const width = host?.clientWidth ?? 0;
  const height = host?.clientHeight ?? 0;
  const style = {
    left: x > width - 300 ? undefined : x + 14,
    right: x > width - 300 ? width - x + 14 : undefined,
    top: y > height - 190 ? undefined : y + 14,
    bottom: y > height - 190 ? height - y + 14 : undefined,
  };
  return (
    <div role="tooltip" className="pointer-events-none absolute z-10 w-72 rounded-lg border border-border/60 bg-surface-2/55 p-3 text-xs shadow-lg backdrop-blur-md" style={style}>
      <p className="flex items-center justify-between font-mono text-fg-muted">
        <span>{b.id}</span>
        <span>{formatUtc(b.timestamp, { withDate: true })}</span>
      </p>
      <p className="mt-1.5 flex items-center gap-1.5 font-mono text-sm">
        <Dot color={fromColor} />
        {b.from}
        <span className="text-fg-muted" aria-label="to">→</span>
        <Dot color={toColor} />
        {b.to}
      </p>
      <dl className="mt-2 grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1 font-mono">
        <dt className="flex items-center gap-1.5 font-serif text-fg-muted">
          <span className="inline-block h-2 w-3 shrink-0 rounded-sm opacity-70" style={{ background: `linear-gradient(90deg, ${fromColor}, ${toColor})` }} aria-hidden="true" />
          Observed
        </dt>
        <dd className="text-right">{formatMinorExact(b.observedMinor, b.currency)}</dd>
        <dt className="flex items-center gap-1.5 font-serif text-fg-muted">
          <Dot color={accent} />
          Attributed
        </dt>
        <dd className="text-right">
          {b.attributedMinor !== null ? formatMinorExact(b.attributedMinor, b.currency) : <span className="font-serif italic text-fg-muted">{b.allocations.length > 1 ? "Not combined" : "Unavailable"}</span>}
        </dd>
      </dl>
      {share !== undefined && (
        <p className="mt-1.5 text-fg-muted">
          <span className="font-mono font-bold text-fg">{formatShare(share)}</span> of the observed amount {b.to} received in this box
        </p>
      )}
      {b.allocations.length > 1 && (
        <ul className="mt-1.5 space-y-0.5 font-mono">
          {b.allocations.map((a) => (
            <li key={a.allocation_id}>{a.allocation_id}: {formatMinorExact(a.amount_minor, a.currency)}</li>
          ))}
        </ul>
      )}
      {b.allocations.length === 1 && <p className="mt-1.5 font-mono text-fg-muted">Allocation {b.allocations[0]!.allocation_id}</p>}
      {b.allocations.length !== 1 && <p className="mt-1 text-fg-muted">{attributedText(b)}</p>}
    </div>
  );
}
