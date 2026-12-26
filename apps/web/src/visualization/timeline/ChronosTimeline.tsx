/**
 * Chronos timeline: snapshots, the ring's estimated emergence and detection,
 * the transfers up to the cursor, and the cursor. D3 provides the time scale and
 * ticks; React draws the SVG, so nothing animates.
 *
 * Estimated emergence and detection never share a mark: a hollow diamond on a
 * dashed line, and a filled triangle on a solid line, each with its own label.
 * Snapshots are buttons that seek. The view offers the same content as a table.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { scaleUtc, utcFormat } from "d3";
import { useTokens } from "@/stores/theme";
import { formatUtc } from "@/utils/time";
import { emergenceLabels, labelWidth } from "./emergenceLabels";
import type { TimelineModel } from "./timelineModel";

interface Props {
  model: TimelineModel;
  ringId: string | null;
  /** The snapshot whose graph is shown. */
  shownId: string | null;
  onSeek: (snapshotId: string) => void;
}

const HEIGHT = 150;
const GUTTER = 96;
const RIGHT = 28;
const LANE = { snapshots: 40, ring: 82, transfers: 112, axis: 130 } as const;
/** Label baselines above and below the ring lane. */
const LABEL_Y = [LANE.ring - 12, LANE.ring + 21] as const;
const tick = utcFormat("%H:%M");
const diamond = (x: number, y: number, r = 7) => `M${x},${y - r}L${x + r},${y}L${x},${y + r}L${x - r},${y}Z`;
const triangle = (x: number, y: number, r = 7) => `M${x},${y - r}L${x + r},${y + r * 0.8}L${x - r},${y + r * 0.8}Z`;

export function ChronosTimeline({ model, ringId, shownId, onSeek }: Props) {
  const { color } = useTokens();
  const host = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(960);
  useEffect(() => {
    const el = host.current!;
    const measure = () => el.clientWidth > 0 && setWidth(el.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const x = useMemo(
    () => scaleUtc().domain(model.domain).range([GUTTER, Math.max(GUTTER + 200, width - RIGHT)]),
    [model.domain, width],
  );
  const ticks = x.ticks(Math.max(2, Math.floor((width - GUTTER) / 90)));
  const ring = model.snapshots.filter((s) => s.inRing);
  const e = model.emergence;
  const text = e.state === "shown" ? { estimated: `Estimated ${tick(new Date(e.estimatedT))}`, detected: `Detected ${tick(new Date(e.detectedT))}` } : null;
  const spots =
    e.state === "shown" && text
      ? emergenceLabels({ estimatedX: x(e.estimatedT), detectedX: x(e.detectedT), estimatedW: labelWidth(text.estimated), detectedW: labelWidth(text.detected), left: GUTTER, right: width - 4 })
      : null;
  const reachedCount = model.snapshots.filter((s) => s.reached).length;

  return (
    <div ref={host} className="w-full min-w-0 overflow-hidden">
      <svg
        width={width}
        height={HEIGHT}
        role="group"
        aria-label={`Timeline: ${model.snapshots.length} snapshots, ${reachedCount} reached; ${model.transfers.length} transfers shown`}
        data-testid="chronos-timeline"
        className="block"
      >
        {/* lane names */}
        <g fontSize={11} fill={color.fgMuted} aria-hidden="true">
          <text x={8} y={LANE.snapshots + 4}>Snapshots</text>
          <text x={8} y={LANE.ring + 4}>{ringId ? `Ring ${ringId}` : "Ring"}</text>
          <text x={8} y={LANE.transfers + 4}>Transfers</text>
        </g>

        {/* axis */}
        <g aria-hidden="true">
          <line x1={GUTTER} x2={x.range()[1]} y1={LANE.axis} y2={LANE.axis} stroke={color.border} />
          {ticks.map((t) => (
            <g key={t.getTime()} transform={`translate(${x(t)},${LANE.axis})`}>
              <line y2={4} stroke={color.border} />
              <text y={16} textAnchor="middle" fontSize={10} fill={color.fgMuted} fontFamily="JetBrains Mono, ui-monospace, monospace">
                {tick(t)}
              </text>
            </g>
          ))}
        </g>

        {/* transfers up to the cursor */}
        <g aria-hidden="true" stroke={color.fgMuted} strokeOpacity={0.7}>
          {model.transfers.map((t) => (
            <line key={t.id} x1={x(t.t)} x2={x(t.t)} y1={LANE.transfers - 6} y2={LANE.transfers + 6} data-transfer={t.id} />
          ))}
        </g>

        {/* the ring's timeline record */}
        {ring.length > 0 && (
          <g aria-hidden="true">
            <line x1={x(ring[0]!.t)} x2={x(ring.at(-1)!.t)} y1={LANE.ring} y2={LANE.ring} stroke={color.border} strokeWidth={2} />
            {ring.map((s) => (
              <circle key={s.id} cx={x(s.t)} cy={LANE.ring} r={2.5} fill={color.fgMuted} data-ring-snapshot={s.id} />
            ))}
          </g>
        )}

        {/* emergence */}
        {e.state === "shown" && spots && text ? (
          <g data-testid="emergence-marks">
            <rect
              x={x(e.estimatedT)}
              width={Math.max(0, x(e.detectedT) - x(e.estimatedT))}
              y={LANE.ring - 10}
              height={20}
              fill={color.inferred}
              fillOpacity={0.1}
              aria-hidden="true"
            />
            <g data-mark="estimated" role="img" aria-label={`Estimated emergence ${formatUtc(e.estimatedAt)} (inferred)`}>
              <line x1={x(e.estimatedT)} x2={x(e.estimatedT)} y1={LANE.ring - 18} y2={LANE.axis} stroke={color.inferred} strokeDasharray="4 3" />
              <path d={diamond(x(e.estimatedT), LANE.ring)} fill={color.surface} stroke={color.inferred} strokeWidth={2} />
              <text x={spots.estimated.x} y={LABEL_Y[spots.estimated.row]} textAnchor={spots.estimated.anchor} fontSize={11} fill={color.inferred}>
                {text.estimated}
              </text>
            </g>
            <g data-mark="detected" role="img" aria-label={`Detected ${formatUtc(e.detectedAt)}`}>
              <line x1={x(e.detectedT)} x2={x(e.detectedT)} y1={LANE.ring - 18} y2={LANE.axis} stroke={color.fg} />
              <path d={triangle(x(e.detectedT), LANE.ring)} fill={color.fg} />
              <text x={spots.detected.x} y={LABEL_Y[spots.detected.row]} textAnchor={spots.detected.anchor} fontSize={11} fill={color.fg}>
                {text.detected}
              </text>
            </g>
          </g>
        ) : (
          <text x={GUTTER + 8} y={LANE.ring + 4} fontSize={11} fill={color.fgMuted} data-testid="emergence-note">
            {e.state === "loading"
              ? "Loading emergence…"
              : e.state === "unavailable"
                ? "Emergence: Unavailable (not served by the API yet, H-018)"
              : e.state === "none"
                ? "No emergence record for this ring"
                : `Emergence: not yet detected at ${formatUtc(model.cursorT === null ? null : new Date(model.cursorT).toISOString())}`}
          </text>
        )}

        {/* snapshots: buttons that seek */}
        {model.snapshots.map((s) => {
          const shown = s.id === shownId;
          const seek = () => onSeek(s.id);
          return (
            <g
              key={s.id}
              role="button"
              tabIndex={0}
              data-snapshot={s.id}
              aria-pressed={shown}
              aria-label={`Seek to snapshot ${s.id}, ${formatUtc(s.at)}, ${s.reached ? "reached" : "not reached yet"}`}
              transform={`translate(${x(s.t)},${LANE.snapshots})`}
              className="group/mark cursor-pointer outline-none"
              onClick={seek}
              onKeyDown={(ev) => {
                if (ev.key === "Enter" || ev.key === " ") {
                  ev.preventDefault();
                  seek();
                }
              }}
            >
              <circle r={14} fill="transparent" />
              <circle r={12} fill="none" stroke={color.accent} strokeWidth={2} className="opacity-0 group-focus-visible/mark:opacity-100" />
              {shown && <circle r={10} fill="none" stroke={color.fg} strokeWidth={1.5} />}
              <circle r={6} fill={s.reached ? color.accent : color.surface} stroke={s.reached ? color.accent : color.fgMuted} strokeWidth={1.5} />
              <text y={-16} textAnchor="middle" fontSize={11} fill={shown ? color.fg : color.fgMuted} fontFamily="JetBrains Mono, ui-monospace, monospace">
                {s.id}
              </text>
            </g>
          );
        })}

        {/* cursor */}
        {model.cursorT !== null && (
          <g aria-hidden="true" data-testid="timeline-cursor">
            <line x1={x(model.cursorT)} x2={x(model.cursorT)} y1={LANE.snapshots - 12} y2={LANE.axis} stroke={color.accent} strokeWidth={1.5} />
          </g>
        )}
      </svg>
      <TimelineKey lagMinutes={e.state === "shown" ? e.lagMinutes : null} />
    </div>
  );
}

function TimelineKey({ lagMinutes }: { lagMinutes: number | null }) {
  const { color } = useTokens();
  const glyph = (child: React.ReactNode) => (
    <svg width={14} height={14} viewBox="-7 -7 14 14" aria-hidden="true" className="shrink-0">{child}</svg>
  );
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 pt-1 text-[11px] text-fg-muted">
      <li className="flex items-center gap-1.5">{glyph(<circle r={5} fill={color.accent} />)}Snapshot reached</li>
      <li className="flex items-center gap-1.5">{glyph(<circle r={5} fill={color.surface} stroke={color.fgMuted} strokeWidth={1.5} />)}Not reached yet</li>
      <li className="flex items-center gap-1.5">{glyph(<path d={diamond(0, 0, 5)} fill={color.surface} stroke={color.inferred} strokeWidth={1.5} />)}Estimated emergence (inferred)</li>
      <li className="flex items-center gap-1.5">{glyph(<path d={triangle(0, 0, 5)} fill={color.fg} />)}Detected</li>
      <li className="flex items-center gap-1.5">{glyph(<line y1={-5} y2={5} stroke={color.accent} strokeWidth={1.5} />)}Replay cursor</li>
      {lagMinutes !== null && <li>Estimate to detection: {lagMinutes} min (display only)</li>}
    </ul>
  );
}
