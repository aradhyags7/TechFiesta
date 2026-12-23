/**
 * Large overview graph (cosmos.gl, WebGL2). Its physics are off: positions come
 * from useStableLayout (owned by the view), so an arriving event never moves an existing account.
 * Clicks write to the shared selection. A canvas has no focusable nodes, so the
 * view that mounts this must also offer the account and transaction tables.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Graph } from "@cosmos.gl/graph";
import { Maximize } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/feedback/Provenance";
import { useInvestigation, type EncodingMode } from "@/stores/investigation";
import { currentTokens, useTokens } from "@/stores/theme";
import { themes, type ThemeTokens } from "@/styles/tokens";
import type { Positions } from "@/visualization/layouts/useStableLayout";
import { NO_RING_LABEL, MULTI_RING_LABEL, ringKey, ringLabel, ringLayout, useRingGroups, type RingLayout } from "./ringGroups";
import { nodeColor, nodeLabel } from "./nodeStyle";
import { ringHex } from "./ringPalette";
import type { OverviewView } from "./overviewView";
import { edgeWidthScale, type GraphNodeVM, type GraphVM } from "./viewModel";

interface Props {
  graph: GraphVM;
  positions: Positions;
  mode: EncodingMode;
  /** Edge IDs to emphasize (e.g. newly replayed events). */
  pulseEdgeIds?: Set<string>;
  label?: string;
  /** Lets overlays convert account IDs to screen positions. */
  view: React.RefObject<OverviewView | null>;
  /** The renderer could not start, or lost its GPU context. */
  onFail: () => void;
}

/** Up to this many accounts, label them all. Above it, only the hovered and selected ones. */
const LABEL_ALL_BELOW = 40;
/** In ring mode, the first rings get a label on their halo. */
const CLUSTER_LABELS = 40;
/** In ring mode, the best-connected accounts get a glow (a 2D canvas under the WebGL one). */
const GLOW_MAX = 3000;
/** Rings named in the on-graph key; the rest are counted. */
const KEY_ROWS = 6;

export default function CosmosOverview({ graph, positions, mode, pulseEdgeIds, label = "Account network", view, onFail }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const labels = useRef<HTMLDivElement>(null);
  const glowCanvas = useRef<HTMLCanvasElement>(null);
  const cosmos = useRef<Graph | null>(null);
  const [ready, setReady] = useState(false);
  const [hovered, setHovered] = useState<string | null>(null);
  const selection = useInvestigation((s) => s.selection);
  const tokens = useTokens();
  // Supplied candidate rings at the replay cursor (ml/candidate-ring), never worked out here.
  const clusters = useRingGroups(mode === "cluster");
  // Ring mode draws each ring as its own disc; the other modes keep the stable layout.
  const layout = useMemo(() => (clusters ? ringLayout(clusters, graph.nodes) : null), [clusters, graph]);
  const shown = layout?.positions ?? positions;

  // What cosmos currently draws, by index. Event handlers read this, never React state.
  const drawn = useDrawn(graph, shown);
  const drawnRef = useRef(drawn);
  const positionsRef = useRef(shown);
  const glow = useRef<Glow | null>(null);
  const fittedFor = useRef<"stable" | "cluster" | null>(null);
  const userMoved = useRef(false);
  const fail = useRef(onFail);
  useEffect(() => {
    fail.current = onFail;
  });

  const placeLabels = useRef(() => {
    const g = cosmos.current;
    for (const el of labels.current?.children ?? []) {
      const { account, x, y, r } = (el as HTMLElement).dataset;
      const at = account ? view.current?.toScreen(account) : g?.isReady ? g.spaceToScreenPosition([Number(x), Number(y)]) : null;
      const lift = r && g?.isReady ? screenRadius(g, Number(x), Number(y), Number(r)) : 0;
      (el as HTMLElement).style.transform = at ? `translate(${at[0]}px, ${at[1] - lift}px)` : "translate(-999px, -999px)";
    }
    drawGlow(glowCanvas.current, g, glow.current);
  });

  useEffect(() => {
    let disposed = false;
    const el = host.current!;
    const select = useInvestigation.getState().select;
    const { color } = currentTokens(); // the appearance effect follows later changes
    const g = new Graph(el, {
      enableSimulation: false,
      rescalePositions: false,
      enableDrag: false,
      fitViewOnInit: false,
      transitionDuration: 0,
      backgroundColor: [0, 0, 0, 0],
      attribution: "",
      scalePointsOnZoom: false,
      linkDefaultArrows: true,
      linkDefaultArrowPosition: "target",
      linkVisibilityDistanceRange: [300, 2000],
      linkVisibilityMinTransparency: 0.5,
      hoveredPointCursor: "pointer",
      hoveredLinkCursor: "pointer",
      renderHoveredPointRing: true,
      hoveredPointRingColor: color.fg,
      focusedPointRingColor: color.accent,
      hoveredLinkColor: color.fg,
      onPointClick: (i) => {
        const node = drawnRef.current.nodes[i];
        if (node) select({ kind: "account", id: node.id });
      },
      onLinkClick: (i) => {
        const edge = drawnRef.current.edges[i];
        if (edge) select({ kind: "transaction", id: edge.id });
      },
      onPointMouseOver: (i) => setHovered(drawnRef.current.nodes[i]?.id ?? null),
      onPointMouseOut: () => setHovered(null),
      onZoom: (_e, userDriven) => {
        if (userDriven) userMoved.current = true;
        placeLabels.current();
      },
    });
    cosmos.current = g;
    view.current = {
      toScreen: (id) => {
        const p = positionsRef.current.get(id);
        return p && g.isReady && drawnRef.current.ids.has(id) ? g.spaceToScreenPosition([p[0], p[1]]) : null;
      },
    };
    g.ready.then(
      () => !disposed && setReady(true),
      (e: unknown) => {
        console.warn("cosmos.gl could not start:", e);
        if (!disposed) fail.current();
      },
    );
    const onLost = () => !disposed && fail.current();
    el.addEventListener("webglcontextlost", onLost, true);
    const resize = new ResizeObserver(() => requestAnimationFrame(() => placeLabels.current()));
    resize.observe(el);
    return () => {
      disposed = true;
      resize.disconnect();
      el.removeEventListener("webglcontextlost", onLost, true);
      view.current = null;
      cosmos.current = null;
      setReady(false);
      g.destroy();
    };
  }, [view]);

  // Structure: points and links.
  useEffect(() => {
    drawnRef.current = drawn;
    positionsRef.current = shown;
    const g = cosmos.current;
    if (!ready || !g) return;
    g.setPointPositions(drawn.xy, true);
    g.setPointSizes(drawn.sizes);
    g.setLinks(drawn.links);
    g.setLinkWidths(drawn.widths);
  }, [ready, drawn, shown]);

  // Appearance. Runs after the structure effect and draws both.
  useEffect(() => {
    const g = cosmos.current;
    if (!ready || !g) return;
    const { color } = tokens;
    const selectedTx = selection.kind === "transaction" ? selection.id : null;
    const ringsOf = (id: string) => clusters?.of.get(id);
    const clusterOf = (id: string) => { const k = ringKey(ringsOf(id)); return typeof k === "number" ? k : undefined; };
    g.setPointColors(rgbaArray(drawn.nodes.map((n) => nodeColor(n, mode, tokens, ringsOf(n.id)))));
    // In ring mode a link inside one ring takes its colour; every other link stays neutral.
    const inside = (e: GraphVM["edges"][number]) => mode === "cluster" && clusterOf(e.source) !== undefined && clusterOf(e.source) === clusterOf(e.target);
    g.setLinkColors(
      rgbaArray(
        drawn.edges.map((e) =>
          e.id === selectedTx || pulseEdgeIds?.has(e.id) || (mode === "flow" && e.allocatedMinor != null)
            ? color.accent
            : inside(e)
              ? ringHex(clusterOf(e.source)!)
              : mode === "cluster"
                ? color.fgMuted
                : color.unknown,
        ),
        drawn.edges.map((e) =>
          e.id === selectedTx || pulseEdgeIds?.has(e.id) ? 1 : mode === "flow" && e.allocatedMinor == null ? 0.25 : mode === "cluster" ? (inside(e) ? 0.55 : 0.3) : 0.6,
        ),
      ),
    );
    const point = selection.kind === "account" ? drawn.nodes.findIndex((n) => n.id === selection.id) : -1;
    const link = selectedTx ? drawn.edges.findIndex((e) => e.id === selectedTx) : -1;
    // The WebGL canvas is see-through, so the panel's colour shows (it can differ by page), and in
    // ring mode so do the halos and glow drawn under it.
    // (Transparent black: WebGL blends premultiplied, so any colour at alpha 0 would still tint the page.)
    glow.current = layout ? glowOf(layout, drawn, tokens, clusterOf) : null;
    g.setConfigPartial({
      backgroundColor: [0, 0, 0, 0],
      hoveredPointRingColor: color.fg,
      focusedPointRingColor: color.accent,
      hoveredLinkColor: color.fg,
      focusedPointIndex: point >= 0 ? point : undefined,
      focusedLinkIndex: link >= 0 ? link : undefined,
    });
    g.render(undefined, 0);

    // Fit when the layout changes kind, then again only if a new account would be off screen and the user has not moved the view.
    const kind = layout ? "cluster" : "stable";
    if (drawn.nodes.length > 0 && kind !== fittedFor.current) {
      fittedFor.current = kind;
      userMoved.current = false;
      g.fitView(0, layout ? 0.2 : 0.12);
    } else if (drawn.nodes.length > 0 && !userMoved.current && !allVisible(drawn.nodes, view.current, host.current!)) {
      g.fitView(0, layout ? 0.2 : 0.12);
    }
    placeLabels.current();
  }, [ready, drawn, mode, pulseEdgeIds, selection, view, tokens, clusters, layout]);

  const clusterLabels = useMemo(() => layout?.discs.slice(0, CLUSTER_LABELS) ?? [], [layout]);
  useEffect(() => placeLabels.current(), [clusterLabels]);

  const labelled = useMemo(() => {
    // Ring mode names the rings on their halos instead of every account.
    if (drawn.nodes.length <= LABEL_ALL_BELOW && mode !== "cluster") return drawn.nodes;
    const selected = selection.kind === "account" ? selection.id : null;
    return drawn.nodes.filter((n) => n.id === hovered || n.id === selected);
  }, [drawn, hovered, selection, mode]);
  useEffect(() => placeLabels.current(), [labelled]);

  return (
    <div
      className="relative h-full w-full overflow-hidden bg-surface"
      role="img"
      aria-label={`${label}: ${graph.nodes.length} accounts, ${graph.edges.length} transactions. Use the list view to select with the keyboard.`}
    >
      <canvas ref={glowCanvas} className="absolute inset-0 h-full w-full" aria-hidden="true" />
      <div ref={host} className="absolute inset-0" data-testid="cosmos-overview" data-ready={ready && drawn.nodes.length > 0} />
      <div ref={labels} className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        {labelled.map((n) => (
          <span
            key={n.id}
            data-account={n.id}
            className="absolute top-0 left-0 font-mono text-[11px] whitespace-nowrap text-fg"
            style={{ transform: "translate(-999px, -999px)" }}
          >
            <span className="absolute top-3 -translate-x-1/2 rounded bg-surface/70 px-1">{nodeLabel(n, mode, clusters?.of.get(n.id))}</span>
          </span>
        ))}
        {clusterLabels.map((c) => (
          <span
            key={`c${c.ring}`}
            data-x={c.x}
            data-y={c.y}
            data-r={c.r}
            className="absolute top-0 left-0 text-[11px] font-semibold whitespace-nowrap"
            style={{ transform: "translate(-999px, -999px)" }}
          >
            <span className="absolute -translate-x-1/2 -translate-y-full rounded-full bg-canvas/70 px-2 py-0.5 text-fg">
              {ringLabel(c.ring)} <span className="font-mono font-normal text-fg-muted">{clusters?.rings.find((g) => g.index === c.ring)?.size}</span>
            </span>
          </span>
        ))}
      </div>
      {clusters && (
        <ul className="absolute top-1/2 right-3 -translate-y-1/2 space-y-2.5 rounded-lg border border-border bg-surface/75 px-3 py-3 text-xs backdrop-blur-sm" aria-hidden="true" data-testid="cluster-key">
          {clusters.rings.length === 0 && <li className="text-fg-muted">No candidate rings supplied at this time</li>}
          {clusters.rings.slice(0, KEY_ROWS).map((r) => (
            <li key={r.ringId} className="flex items-center gap-2.5" data-ring={r.ringId} data-size={r.size}>
              <span className="inline-block size-3 rounded-full" style={{ background: ringHex(r.index), boxShadow: `0 0 8px ${ringHex(r.index)}` }} />
              <span className="font-semibold text-fg">{ringLabel(r.index)}</span>
              <span className="ml-auto pl-2 font-mono text-fg-muted">{r.size}</span>
            </li>
          ))}
          {clusters.rings.length > KEY_ROWS && <li className="text-fg-muted">+{clusters.rings.length - KEY_ROWS} more candidate rings</li>}
          {[...clusters.of.values()].some((r) => r.length > 1) && (
            <li className="flex items-center gap-2.5"><span className="inline-block size-3 rounded-full border border-fg" style={{ background: tokens.color.fg }} /><span className="text-fg">{MULTI_RING_LABEL}</span></li>
          )}
          <li className="flex items-center gap-2.5"><span className="inline-block size-3 rounded-full" style={{ background: tokens.color.unknown }} /><span className="text-fg-muted">{NO_RING_LABEL}</span></li>
        </ul>
      )}
      {graph.nodes.length > 0 && drawn.nodes.length === 0 && <div className="absolute inset-0"><LoadingState label="Laying out accounts…" /></div>}
      <Button
        size="icon"
        variant="outline"
        aria-label="Fit graph to view"
        className="absolute top-3 right-3"
        onClick={() => {
          userMoved.current = false;
          cosmos.current?.fitView(0, 0.15);
          placeLabels.current();
        }}
      >
        <Maximize />
      </Button>
    </div>
  );
}

interface Drawn {
  nodes: GraphNodeVM[];
  edges: GraphVM["edges"];
  ids: ReadonlySet<string>;
  xy: Float32Array;
  sizes: Float32Array;
  links: Uint32Array;
  widths: Float32Array;
}

/** The part of the graph whose accounts have a position, as cosmos arrays. */
function useDrawn(graph: GraphVM, positions: Positions): Drawn {
  return useMemo(() => {
    const nodes = graph.nodes.filter((n) => positions.has(n.id));
    const index = new Map(nodes.map((n, i) => [n.id, i]));
    const edges = graph.edges.filter((e) => index.has(e.source) && index.has(e.target));
    const width = edgeWidthScale(edges);
    // Marks shrink as the graph grows, or thousands of them merge into one blob.
    // Size is degree (a display quantity, not a judgment).
    const scale = Math.min(1, Math.max(0.18, 1.6 * Math.sqrt(40 / Math.max(1, nodes.length))));
    return {
      nodes,
      edges,
      ids: new Set(index.keys()),
      xy: Float32Array.from(nodes.flatMap((n) => positions.get(n.id)!)),
      sizes: Float32Array.from(nodes, (n) => scale * (14 + Math.min(16, n.degree * 3))),
      links: Uint32Array.from(edges.flatMap((e) => [index.get(e.source)!, index.get(e.target)!])),
      widths: Float32Array.from(edges, (e) => scale * width(e)),
    };
  }, [graph, positions]);
}

interface Glow {
  dark: boolean;
  /** Halo per cluster: centre and radius in layout space, colour. */
  discs: { x: number; y: number; r: number; color: string; hub: readonly [number, number]; hubSize: number }[];
  /** Glowing accounts: layout x, y, mark size (px) and colour. */
  points: { x: number; y: number; size: number; color: string }[];
}

function glowOf(layout: RingLayout, drawn: Drawn, tokens: ThemeTokens, clusterOf: (id: string) => number | undefined): Glow {
  const index = new Map(drawn.nodes.map((n, i) => [n.id, i]));
  const order = drawn.nodes.map((_, i) => i).filter((i) => clusterOf(drawn.nodes[i]!.id) !== undefined);
  order.sort((a, b) => drawn.sizes[b]! - drawn.sizes[a]!);
  const at = (i: number) => [drawn.xy[i * 2]!, drawn.xy[i * 2 + 1]!] as const;
  return {
    dark: tokens === themes.dark,
    discs: layout.discs.map((d) => {
      const i = index.get(d.hub);
      return { x: d.x, y: d.y, r: d.r, color: ringHex(d.ring), hub: i === undefined ? [d.x, d.y] : at(i), hubSize: i === undefined ? 0 : drawn.sizes[i]! };
    }),
    points: order.slice(0, GLOW_MAX).map((i) => ({ x: at(i)[0], y: at(i)[1], size: drawn.sizes[i]!, color: ringHex(clusterOf(drawn.nodes[i]!.id)!) })),
  };
}

const sprites = new Map<string, HTMLCanvasElement>();
/** A soft round glow in one colour, drawn once and reused. */
function sprite(color: string): HTMLCanvasElement {
  let c = sprites.get(color);
  if (c) return c;
  c = document.createElement("canvas");
  c.width = c.height = 64;
  const ctx = c.getContext("2d")!;
  const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, rgba(color, 1));
  grad.addColorStop(0.25, rgba(color, 0.45));
  grad.addColorStop(1, rgba(color, 0));
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  sprites.set(color, c);
  return c;
}

/** Halos and glow under the WebGL canvas, redrawn on every pan, zoom and data change. */
function drawGlow(canvas: HTMLCanvasElement | null, g: Graph | null, glow: Glow | null) {
  if (!canvas) return;
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!glow || !g?.isReady) return;
  const off = (x: number, y: number, r: number) => x + r < 0 || y + r < 0 || x - r > w || y - r > h;
  for (const d of glow.discs) {
    const [x, y] = g.spaceToScreenPosition([d.x, d.y]);
    const r = screenRadius(g, d.x, d.y, d.r);
    if (off(x, y, r) || r < 2) continue;
    const grad = ctx.createRadialGradient(x, y, 0, x, y, r);
    grad.addColorStop(0, rgba(d.color, glow.dark ? 0.2 : 0.16));
    grad.addColorStop(0.7, rgba(d.color, glow.dark ? 0.1 : 0.09));
    grad.addColorStop(1, rgba(d.color, glow.dark ? 0.03 : 0.02));
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = rgba(d.color, glow.dark ? 0.25 : 0.4);
    ctx.lineWidth = 1;
    ctx.stroke();
  }
  ctx.globalCompositeOperation = glow.dark ? "lighter" : "source-over";
  ctx.globalAlpha = glow.dark ? 0.55 : 0.28;
  for (const p of glow.points) {
    const [x, y] = g.spaceToScreenPosition([p.x, p.y]);
    const s = p.size * 3;
    if (off(x, y, s)) continue;
    ctx.drawImage(sprite(p.color), x - s / 2, y - s / 2, s, s);
  }
  ctx.globalAlpha = glow.dark ? 0.9 : 0.45;
  for (const d of glow.discs) {
    const [x, y] = g.spaceToScreenPosition([d.hub[0], d.hub[1]]);
    const s = Math.max(24, d.hubSize * 7);
    if (off(x, y, s)) continue;
    ctx.drawImage(sprite(d.color), x - s / 2, y - s / 2, s, s);
  }
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = "source-over";
}

/** A layout-space distance in screen pixels (spaceToScreenRadius is for point sizes). */
function screenRadius(g: Graph, x: number, y: number, r: number): number {
  const a = g.spaceToScreenPosition([x, y]);
  const b = g.spaceToScreenPosition([x + r, y]);
  return Math.abs(b[0] - a[0]);
}

function rgba(hex: string, a: number): string {
  const v = parseInt(hex.slice(1), 16);
  return `rgba(${v >> 16}, ${(v >> 8) & 255}, ${v & 255}, ${a})`;
}

function rgbaArray(hexes: string[], alphas?: number[]): Float32Array {
  const out = new Float32Array(hexes.length * 4);
  hexes.forEach((hex, i) => {
    const v = parseInt(hex.slice(1), 16);
    out.set([(v >> 16) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255, alphas?.[i] ?? 1], i * 4);
  });
  return out;
}

function allVisible(nodes: GraphNodeVM[], view: OverviewView | null, el: HTMLElement): boolean {
  return nodes.every((n) => {
    const at = view?.toScreen(n.id);
    return !!at && at[0] >= 0 && at[1] >= 0 && at[0] <= el.clientWidth && at[1] <= el.clientHeight;
  });
}
