/**
 * The ring meta-graph in cosmos.gl. Physics are off and positions come from
 * metaGraph, so nothing moves on its own (reduced motion holds). Link style is
 * per link: observed_transfer and shared_identifier solid, similarity dashed.
 * Ring labels are buttons over the canvas, so rings can be picked by keyboard.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Graph } from "@cosmos.gl/graph";
import { Maximize } from "lucide-react";
import { Button } from "@/components/ui/button";
import { currentTokens, useTokens } from "@/stores/theme";
import { cn } from "@/utils/cn";
import { linkDash } from "@/utils/nexus";
import { graphLabel, type NexusGraphProps } from "./NexusGraph";

/** cosmos.gl space is 4096 wide; rings sit around its middle. */
const MID = 2048;

export default function NexusCosmos({ graph, focus, openRing, onPick, onFail }: NexusGraphProps & { onFail: () => void }) {
  const host = useRef<HTMLDivElement>(null);
  const labels = useRef<HTMLDivElement>(null);
  const cosmos = useRef<Graph | null>(null);
  const [ready, setReady] = useState(false);
  const tokens = useTokens();
  const pick = useRef(onPick);
  const fail = useRef(onFail);
  useEffect(() => {
    pick.current = onPick;
    fail.current = onFail;
  });

  const arrays = useMemo(() => {
    const index = new Map(graph.rings.map((r, i) => [r.id, i]));
    return {
      ids: graph.rings.map((r) => r.id),
      xy: Float32Array.from(graph.rings.flatMap((r) => [MID + r.x, MID + r.y])),
      links: Float32Array.from(graph.links.flatMap((l) => [index.get(l.source_ring_id)!, index.get(l.target_ring_id)!])),
      linkStyles: Float32Array.from(graph.links, (l) => linkDash(l.kind)),
    };
  }, [graph]);
  const idsRef = useRef(arrays.ids);

  const placeLabels = useRef(() => {
    const g = cosmos.current;
    for (const el of labels.current?.children ?? []) {
      const i = idsRef.current.indexOf((el as HTMLElement).dataset.ring!);
      const p = g?.isReady && i >= 0 ? g.getPointPositions() : null;
      const at = p ? g!.spaceToScreenPosition([p[i * 2]!, p[i * 2 + 1]!]) : null;
      (el as HTMLElement).style.transform = at ? `translate(${at[0]}px, ${at[1]}px)` : "translate(-999px, -999px)";
    }
  });

  useEffect(() => {
    let disposed = false;
    const el = host.current!;
    const { color } = currentTokens(); // the colour effect follows later changes
    const g = new Graph(el, {
      enableSimulation: false,
      rescalePositions: false,
      enableDrag: false,
      fitViewOnInit: false,
      transitionDuration: 0,
      backgroundColor: color.surface,
      attribution: "",
      scalePointsOnZoom: false,
      pointDefaultColor: color.fgMuted,
      pointDefaultSize: 26,
      linkDefaultWidth: 2,
      linkDefaultArrows: true,
      linkArrowsSizeScale: 2.5,
      curvedLinks: true,
      linkDashLength: 8,
      linkDashGap: 6,
      linkVisibilityMinTransparency: 1,
      hoveredPointCursor: "pointer",
      renderHoveredPointRing: true,
      hoveredPointRingColor: color.fg,
      focusedPointRingColor: color.accent,
      onPointClick: (i) => {
        const id = idsRef.current[i];
        if (id) pick.current(id);
      },
      onZoom: () => placeLabels.current(),
    });
    cosmos.current = g;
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
      cosmos.current = null;
      setReady(false);
      g.destroy();
    };
  }, []);

  useEffect(() => {
    idsRef.current = arrays.ids;
    const g = cosmos.current;
    if (!ready || !g) return;
    g.setPointPositions(arrays.xy, true);
    g.setLinks(arrays.links);
    g.setLinkStyles(arrays.linkStyles);
    const point = focus ? arrays.ids.indexOf(focus) : -1;
    g.setConfigPartial({ focusedPointIndex: point >= 0 ? point : undefined });
    g.render(undefined, 0);
    g.fitView(0, 0.35);
    requestAnimationFrame(() => placeLabels.current());
  }, [ready, arrays, focus]);

  // Colours, after the links they paint. Kept apart so a theme change does not refit the view.
  useEffect(() => {
    const g = cosmos.current;
    if (!ready || !g) return;
    const { color, linkColor } = tokens;
    g.setLinkColors(rgba(graph.links.map((l) => linkColor[l.kind])));
    g.setConfigPartial({
      backgroundColor: color.surface,
      pointDefaultColor: color.fgMuted,
      hoveredPointRingColor: color.fg,
      focusedPointRingColor: color.accent,
    });
    g.render(undefined, 0);
  }, [ready, arrays, graph, tokens]);

  return (
    <div className="relative h-full w-full overflow-hidden" role="group" aria-label={graphLabel(graph)}>
      <div ref={host} className="absolute inset-0 [&_canvas]:block [&_canvas]:h-full [&_canvas]:w-full" data-testid="nexus-cosmos" data-ready={ready && graph.rings.length > 0} />
      <div ref={labels} className="pointer-events-none absolute inset-0 overflow-hidden">
        {graph.rings.map((r) => (
          <span key={r.id} data-ring={r.id} className="absolute top-0 left-0" style={{ transform: "translate(-999px, -999px)" }}>
            <button
              type="button"
              aria-pressed={focus === r.id}
              aria-label={`Ring ${r.id}`}
              onClick={() => onPick(r.id)}
              className={cn(
                "pointer-events-auto absolute top-4 -translate-x-1/2 rounded bg-surface/80 px-1 font-mono text-[11px] whitespace-nowrap text-fg focus-visible:outline-2 focus-visible:outline-accent",
                focus === r.id && "text-accent",
                r.id === openRing && "underline",
              )}
            >
              {r.id}
            </button>
          </span>
        ))}
      </div>
      <Button size="icon" variant="outline" aria-label="Fit graph to view" className="absolute top-3 right-3" onClick={() => cosmos.current?.fitView(0, 0.35)}>
        <Maximize />
      </Button>
    </div>
  );
}

function rgba(hexes: string[]): Float32Array {
  const out = new Float32Array(hexes.length * 4);
  hexes.forEach((hex, i) => {
    const v = parseInt(hex.slice(1), 16);
    out.set([(v >> 16) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255, 1], i * 4);
  });
  return out;
}
