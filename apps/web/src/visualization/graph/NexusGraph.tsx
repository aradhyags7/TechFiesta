/**
 * Draws the ring meta-graph: cosmos.gl when WebGL2 works, otherwise SVG. Both
 * draw observed_transfer and shared_identifier solid and similarity dashed, in
 * the linkStyle colours, with arrows in the supplied direction. Rings are
 * buttons in both, so they can be picked with the keyboard.
 */
import { lazy, Suspense, useCallback, useState } from "react";
import type { NetworkLinkKind } from "@/api/generated/contracts";
import { LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { useTokens } from "@/stores/theme";
import { linkStyle } from "@/styles/tokens";
import { cn } from "@/utils/cn";
import { linkKey, type MetaGraph } from "@/utils/nexus";
import { hasWebGL2 } from "./overviewView";

const NexusCosmos = lazy(() => import("./NexusCosmos"));

export interface NexusGraphProps {
  graph: MetaGraph;
  focus: string | null;
  /** The open case's ring, outlined. */
  openRing: string | null;
  onPick: (ringId: string) => void;
}

export const graphLabel = (g: MetaGraph) => `Ring network: ${g.rings.length} ${g.rings.length === 1 ? "ring" : "rings"}, ${g.links.length} supplied ${g.links.length === 1 ? "link" : "links"}`;

export function NexusGraph(props: NexusGraphProps) {
  const [webgl, setWebgl] = useState(hasWebGL2);
  const onFail = useCallback(() => setWebgl(false), []);
  if (!webgl)
    return (
      <div className="relative h-full" data-testid="nexus-svg">
        <NexusSvg {...props} />
        <div className="absolute top-3 right-3">
          <ProvenanceBadge kind="incomplete">Simplified view: WebGL2 unavailable</ProvenanceBadge>
        </div>
      </div>
    );
  return (
    <Suspense fallback={<LoadingState label="Loading graph…" />}>
      <NexusCosmos {...props} onFail={onFail} />
    </Suspense>
  );
}

/** A short sample of a link kind's line, for legends and lists. */
export function LinkSwatch({ kind }: { kind: NetworkLinkKind }) {
  const s = linkStyle[kind];
  const { linkColor } = useTokens();
  return (
    <svg width={28} height={8} aria-hidden className="shrink-0">
      <line x1={1} y1={4} x2={27} y2={4} stroke={linkColor[kind]} strokeWidth={2} strokeDasharray={s.dashed ? "5 3" : undefined} />
    </svg>
  );
}

const R = 14;
const PAD = 60;

/** The curve bends to the right of its direction, so A→B and B→A never overlap. */
function curve(x1: number, y1: number, x2: number, y2: number) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const [ux, uy] = [dx / len, dy / len];
  const sx = x1 + ux * R;
  const sy = y1 + uy * R;
  const ex = x2 - ux * (R + 4);
  const ey = y2 - uy * (R + 4);
  const bend = Math.min(40, len * 0.2);
  const cx = (sx + ex) / 2 - uy * bend;
  const cy = (sy + ey) / 2 + ux * bend;
  return `M${sx},${sy} Q${cx},${cy} ${ex},${ey}`;
}

export function NexusSvg({ graph, focus, openRing, onPick }: NexusGraphProps) {
  const { color, linkColor } = useTokens();
  const xs = graph.rings.map((r) => r.x);
  const ys = graph.rings.map((r) => r.y);
  const [minX, maxX, minY, maxY] = [Math.min(0, ...xs) - PAD, Math.max(0, ...xs) + PAD, Math.min(0, ...ys) - PAD, Math.max(0, ...ys) + PAD];
  const at = new Map(graph.rings.map((r) => [r.id, r]));
  return (
    <svg viewBox={`${minX} ${minY} ${maxX - minX} ${maxY - minY}`} className="h-full w-full" role="group" aria-label={graphLabel(graph)}>
      <defs>
        {(Object.keys(linkStyle) as NetworkLinkKind[]).map((k) => (
          <marker key={k} id={`nexus-arrow-${k}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill={linkColor[k]} />
          </marker>
        ))}
      </defs>
      {graph.links.map((l) => {
        const a = at.get(l.source_ring_id)!;
        const b = at.get(l.target_ring_id)!;
        const s = linkStyle[l.kind];
        return (
          <path
            key={linkKey(l)}
            data-kind={l.kind}
            d={curve(a.x, a.y, b.x, b.y)}
            fill="none"
            stroke={linkColor[l.kind]}
            strokeWidth={2}
            strokeDasharray={s.dashed ? "6 4" : undefined}
            markerEnd={`url(#nexus-arrow-${l.kind})`}
          >
            <title>{`${l.source_ring_id} → ${l.target_ring_id}: ${s.label}`}</title>
          </path>
        );
      })}
      {graph.rings.map((r) => {
        const on = focus === r.id;
        return (
          <g
            key={r.id}
            role="button"
            tabIndex={0}
            aria-pressed={on}
            aria-label={`Ring ${r.id}`}
            className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-fg"
            onClick={() => onPick(r.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onPick(r.id);
              }
            }}
          >
            <circle cx={r.x} cy={r.y} r={R} fill={color.fgMuted} stroke={on ? color.accent : r.id === openRing ? color.fg : color.surface} strokeWidth={on ? 3 : 2} />
            <text x={r.x} y={r.y + R + 14} textAnchor="middle" fontSize={11} fill={color.fg} className={cn("font-mono")}>
              {r.id}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
