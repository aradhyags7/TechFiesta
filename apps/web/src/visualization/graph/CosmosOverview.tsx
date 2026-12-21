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
import { color, riskColor, roleStyle } from "@/styles/tokens";
import type { Positions } from "@/visualization/layouts/useStableLayout";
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

export default function CosmosOverview({ graph, positions, mode, pulseEdgeIds, label = "Account network", view, onFail }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const labels = useRef<HTMLDivElement>(null);
  const cosmos = useRef<Graph | null>(null);
  const [ready, setReady] = useState(false);
  const [hovered, setHovered] = useState<string | null>(null);
  const selection = useInvestigation((s) => s.selection);

  // What cosmos currently draws, by index. Event handlers read this, never React state.
  const drawn = useDrawn(graph, positions);
  const drawnRef = useRef(drawn);
  const positionsRef = useRef(positions);
  const userMoved = useRef(false);
  const fail = useRef(onFail);
  useEffect(() => {
    fail.current = onFail;
  });

  const placeLabels = useRef(() => {
    for (const el of labels.current?.children ?? []) {
      const at = view.current?.toScreen((el as HTMLElement).dataset.account!);
      (el as HTMLElement).style.transform = at ? `translate(${at[0]}px, ${at[1]}px)` : "translate(-999px, -999px)";
    }
  });

  useEffect(() => {
    let disposed = false;
    const el = host.current!;
    const select = useInvestigation.getState().select;
    const g = new Graph(el, {
      enableSimulation: false,
      rescalePositions: false,
      enableDrag: false,
      fitViewOnInit: false,
      transitionDuration: 0,
      backgroundColor: color.surface,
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
    positionsRef.current = positions;
    const g = cosmos.current;
    if (!ready || !g) return;
    g.setPointPositions(drawn.xy, true);
    g.setPointSizes(drawn.sizes);
    g.setLinks(drawn.links);
    g.setLinkWidths(drawn.widths);
  }, [ready, drawn, positions]);

  // Appearance. Runs after the structure effect and draws both.
  useEffect(() => {
    const g = cosmos.current;
    if (!ready || !g) return;
    const selectedTx = selection.kind === "transaction" ? selection.id : null;
    g.setPointColors(rgbaArray(drawn.nodes.map((n) => nodeColor(n, mode))));
    g.setLinkColors(
      rgbaArray(
        drawn.edges.map((e) =>
          e.id === selectedTx || pulseEdgeIds?.has(e.id) || (mode === "flow" && e.allocatedMinor != null)
            ? color.accent
            : color.unknown,
        ),
        drawn.edges.map((e) => (e.id === selectedTx || pulseEdgeIds?.has(e.id) ? 1 : mode === "flow" && e.allocatedMinor == null ? 0.25 : 0.6)),
      ),
    );
    const point = selection.kind === "account" ? drawn.nodes.findIndex((n) => n.id === selection.id) : -1;
    const link = selectedTx ? drawn.edges.findIndex((e) => e.id === selectedTx) : -1;
    g.setConfigPartial({
      focusedPointIndex: point >= 0 ? point : undefined,
      focusedLinkIndex: link >= 0 ? link : undefined,
    });
    g.render(undefined, 0);

    // Fit once, then again only if a new account would be off screen and the user has not moved the view.
    if (drawn.nodes.length > 0 && !userMoved.current && !allVisible(drawn.nodes, view.current, host.current!)) {
      g.fitView(0, 0.15);
    }
    placeLabels.current();
  }, [ready, drawn, mode, pulseEdgeIds, selection, view]);

  const labelled = useMemo(() => {
    if (drawn.nodes.length <= LABEL_ALL_BELOW) return drawn.nodes;
    const selected = selection.kind === "account" ? selection.id : null;
    return drawn.nodes.filter((n) => n.id === hovered || n.id === selected);
  }, [drawn, hovered, selection]);
  useEffect(() => placeLabels.current(), [labelled]);

  return (
    <div
      className="relative h-full w-full overflow-hidden"
      role="img"
      aria-label={`${label}: ${graph.nodes.length} accounts, ${graph.edges.length} transactions. Use the list view to select with the keyboard.`}
    >
      <div ref={host} className="absolute inset-0" data-testid="cosmos-overview" data-ready={ready && drawn.nodes.length > 0} />
      <div ref={labels} className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        {labelled.map((n) => (
          <span
            key={n.id}
            data-account={n.id}
            className="absolute top-0 left-0 font-mono text-[11px] whitespace-nowrap text-fg"
            style={{ transform: "translate(-999px, -999px)" }}
          >
            <span className="absolute top-3 -translate-x-1/2 rounded bg-surface/70 px-1">{nodeLabel(n, mode)}</span>
          </span>
        ))}
      </div>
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

function nodeColor(n: GraphNodeVM, mode: EncodingMode): string {
  return mode === "role" ? (n.role ? roleStyle[n.role].color : color.unknown) : riskColor(n.riskScore);
}

/** Text next to the mark, so color is never the only channel. */
function nodeLabel(n: GraphNodeVM, mode: EncodingMode): string {
  if (mode === "risk" && n.riskScore != null) return `${n.id} · ${n.riskScore.toFixed(2)}`;
  if (mode === "role") return `${n.role ? roleStyle[n.role].glyph : "?"} ${n.id}`;
  return n.id;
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
