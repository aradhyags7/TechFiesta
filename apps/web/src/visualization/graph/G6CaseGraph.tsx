/**
 * Focused case graph (AntV G6, 2D canvas). G6 only draws: positions, curves and
 * highlights are worked out by plain functions, so changing the layout, a filter
 * or a neighbourhood never touches the selection.
 *
 * Each account also has an invisible button over its mark. It gives the keyboard
 * and screen readers what a click gives the mouse. Transfers are reachable
 * through the table, which the view must offer.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Graph, type EdgeData, type GraphData, type IElementEvent, type NodeData } from "@antv/g6";
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation, type EncodingMode, type Selection } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import type { ThemeTokens } from "@/styles/tokens";
import type { Positions } from "@/visualization/layouts/useStableLayout";
import type { Highlight } from "./moneyPath";
import { useRingGroups, type RingGroups } from "./ringGroups";
import { nodeColor, nodeLabel } from "./nodeStyle";
import { edgeWidthScale, parallelCurves, type GraphVM } from "./viewModel";

export interface CaseGraphProps {
  graph: GraphVM;
  positions: Positions;
  mode: EncodingMode;
  /** Brings these out and dims the rest. null dims nothing. */
  highlight: Highlight | null;
  ringAccounts: ReadonlySet<string>;
  /** Loaded transfers not shown, per account. */
  hidden: ReadonlyMap<string, number>;
  /** The view is fitted again whenever this changes (another case or layout). */
  fitKey: string;
  onToggleExpand: (accountId: string) => void;
  label: string;
  /** Extra marks on some accounts, such as Aegis exposure. Never colour alone: a text badge and the button's name. */
  marks?: ReadonlyMap<string, AccountMark>;
  /** "simulated": a hypothetical graph (Prism). Attributed transfers take the simulated colour. */
  tone?: "simulated";
}

export interface AccountMark {
  /** Short text drawn next to the account. */
  badge: string;
  /** Added to the account's accessible name. */
  label: string;
  /** Badge colour: the simulated colour, or by default the bystander colour. */
  tone?: "simulated";
}

const NO_MARKS: ReadonlyMap<string, AccountMark> = new Map();

/** Up to this many transfers, label them all with their ID. Above it, only the highlighted ones. */
const LABEL_ALL_BELOW = 40;
const FONT = "JetBrains Mono, ui-monospace, monospace";
const PADDING = 48;
/** Below this zoom a drawn halo is too thin to find, so the selected account gets a ring of fixed size. */
const FAR_ZOOM = 0.6;

export default function G6CaseGraph(props: CaseGraphProps & { onFail: () => void }) {
  const { graph, positions, mode, highlight, ringAccounts, hidden, fitKey, label, marks = NO_MARKS, tone } = props;
  const host = useRef<HTMLDivElement>(null);
  const overlay = useRef<HTMLDivElement>(null);
  const g6 = useRef<Graph | null>(null);
  const [ready, setReady] = useState(false);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const tokens = useTokens();
  const clusters = useRingGroups(mode === "cluster");

  const data = useMemo(
    () => toG6({ graph, positions, mode, highlight, ringAccounts, hidden, marks, tone }, selection, tokens, clusters),
    [graph, positions, mode, highlight, ringAccounts, hidden, marks, tone, selection, tokens, clusters],
  );
  const latest = useRef({ data, fitKey, props });
  const redraw = useRef(() => {});
  const refit = useRef(() => {});

  useEffect(() => {
    const el = host.current!;
    let disposed = false;
    let running = false;
    let stale = false;
    let drawn = false; // G6 sends "aftertransform" before its viewport can be asked anything
    let fittedFor: string | null = null;
    let userMoved = false;

    // G6 fixes the size of the element it is given, so it gets its own and `el` stays free to resize.
    const mount = el.appendChild(document.createElement("div"));
    const g = new Graph({
      container: mount,
      width: el.clientWidth,
      height: el.clientHeight,
      animation: false,
      // No background: the canvas is transparent and the host's bg-surface shows, so it follows the theme.
      padding: PADDING,
      zoomRange: [0.05, 2.5],
      node: { type: "circle" },
      edge: { type: "quadratic" },
      behaviors: ["drag-canvas", "zoom-canvas"],
    });
    g6.current = g;

    const at = (id: string) => {
      const p = latest.current.props.positions.get(id);
      return p ? g.getViewportByCanvas([p[0], p[1]]) : null;
    };
    const placeButtons = () => {
      if (!drawn) return;
      overlay.current?.toggleAttribute("data-far", g.getZoom() < FAR_ZOOM);
      for (const child of overlay.current?.children ?? []) {
        const button = child as HTMLElement;
        const p = at(button.dataset.account!);
        button.style.transform = p ? `translate(${p[0]}px, ${p[1]}px) translate(-50%, -50%)` : "translate(-999px, -999px)";
      }
    };
    const allInside = () =>
      latest.current.props.graph.nodes.every((n) => {
        const p = at(n.id);
        return !p || (p[0]! >= 0 && p[1]! >= 0 && p[0]! <= el.clientWidth && p[1]! <= el.clientHeight);
      });
    const fit = async () => {
      userMoved = false;
      await g.fitView({ when: "always" }, false);
    };

    // G6 draws asynchronously. One draw runs at a time, and the last request always wins.
    const run = async () => {
      if (running) {
        stale = true;
        return;
      }
      running = true;
      await null; // React may unmount right after mounting (strict mode); G6 must not start then
      if (disposed) return;
      try {
        do {
          stale = false;
          const { data: next, fitKey: key } = latest.current;
          g.setData(next);
          await g.draw();
          if (disposed) return;
          // G6 gives its canvases tabindex="1": out of order, unnamed, and inside the
          // aria-hidden host. Keyboard users reach accounts through the overlay buttons.
          for (const c of mount.querySelectorAll("canvas")) c.tabIndex = -1;
          drawn = true;
          if (next.nodes!.length > 0 && (key !== fittedFor || (!userMoved && !allInside()))) {
            await fit();
            if (disposed) return;
            fittedFor = key;
          }
          placeButtons();
          setReady(next.nodes!.length > 0);
        } while (stale);
      } catch (e) {
        if (disposed) return;
        console.warn("The G6 case graph could not draw:", e);
        latest.current.props.onFail();
      } finally {
        running = false;
      }
    };
    redraw.current = () => void run();
    refit.current = () => void fit().then(placeButtons);

    g.on<IElementEvent>("node:click", (e) => select({ kind: "account", id: e.target.id }));
    g.on<IElementEvent>("edge:click", (e) => select({ kind: "transaction", id: e.target.id }));
    g.on<IElementEvent>("node:dblclick", (e) => latest.current.props.onToggleExpand(e.target.id));
    g.on("canvas:drag", () => (userMoved = true));
    g.on("canvas:wheel", () => (userMoved = true));
    g.on("aftertransform", placeButtons);

    const resize = new ResizeObserver(() => {
      if (el.clientWidth === 0 || el.clientHeight === 0) return;
      g.setSize(el.clientWidth, el.clientHeight);
      if (!userMoved && fittedFor !== null) refit.current();
      else placeButtons();
    });
    resize.observe(el);
    return () => {
      disposed = true;
      resize.disconnect();
      redraw.current = refit.current = () => {};
      g6.current = null;
      setReady(false);
      g.destroy();
      mount.remove();
    };
  }, [select]);

  useEffect(() => {
    latest.current = { data, fitKey, props };
  });
  useEffect(() => redraw.current(), [data, fitKey]);

  const zoom = (ratio: number) => void g6.current?.zoomBy(ratio, false);

  return (
    <div className="relative h-full w-full overflow-hidden" role="group" aria-label={`${label}: ${graph.nodes.length} accounts, ${graph.edges.length} transfers`}>
      <div ref={host} className="absolute inset-0 bg-surface" aria-hidden="true" data-testid="case-graph" data-ready={ready} />
      <div ref={overlay} className="group pointer-events-none absolute inset-0 overflow-hidden">
        {graph.nodes.map((n) => (
          <button
            key={n.id}
            type="button"
            data-account={n.id}
            aria-label={`Account ${n.id}${marks.get(n.id) ? `, ${marks.get(n.id)!.label}` : ""}`}
            aria-pressed={isSelected(selection, "account", n.id)}
            className="absolute top-0 left-0 size-9 rounded-full border-accent group-data-far:aria-pressed:border-2"
            style={{ transform: "translate(-999px, -999px)" }}
            onClick={() => select({ kind: "account", id: n.id })}
          />
        ))}
      </div>
      {graph.nodes.length > 0 && !ready && <div className="absolute inset-0"><LoadingState label="Laying out accounts…" /></div>}
      <div className="absolute top-3 right-3 flex flex-col gap-1">
        <Button size="icon" variant="outline" aria-label="Fit graph to view" onClick={() => refit.current()}><Maximize /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom in" onClick={() => zoom(1.25)}><ZoomIn /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom out" onClick={() => zoom(0.8)}><ZoomOut /></Button>
      </div>
    </div>
  );
}

type Drawn = Pick<CaseGraphProps, "graph" | "positions" | "mode" | "highlight" | "ringAccounts" | "hidden" | "tone"> & {
  marks: ReadonlyMap<string, AccountMark>;
};

function toG6({ graph, positions, mode, highlight, ringAccounts, hidden, marks, tone }: Drawn, selection: Selection, tokens: ThemeTokens, clusters: RingGroups | null): GraphData {
  const { color } = tokens;
  const attributedColor = tone === "simulated" ? color.simulated : color.accent;
  const width = edgeWidthScale(graph.edges);
  const curve = parallelCurves(graph.edges);
  const nodes = graph.nodes.flatMap((n): NodeData[] => {
    const p = positions.get(n.id);
    if (!p) return [];
    const selected = isSelected(selection, "account", n.id);
    const more = hidden.get(n.id);
    const mark = marks.get(n.id);
    const badges = [
      ...(more === undefined ? [] : [{ text: `+${more}`, placement: "right-top" as const }]),
      ...(mark ? [{ text: mark.badge, placement: "top" as const, backgroundFill: mark.tone === "simulated" ? color.simulated : color.bystander }] : []),
    ];
    return [
      {
        id: n.id,
        style: {
          x: p[0],
          y: p[1],
          size: 22 + Math.min(16, n.degree * 3), // degree is a display quantity, not a judgment
          fill: nodeColor(n, mode, tokens, clusters?.of.get(n.id)),
          stroke: ringAccounts.has(n.id) ? color.fg : color.fgMuted,
          lineWidth: 1.5,
          lineDash: ringAccounts.has(n.id) ? 0 : [3, 3],
          opacity: !highlight || highlight.accounts.has(n.id) || selected ? 1 : 0.2,
          cursor: "pointer",
          halo: selected,
          haloStroke: color.accent,
          haloStrokeOpacity: 0.9,
          haloLineWidth: 8,
          labelText: nodeLabel(n, mode, clusters?.of.get(n.id)),
          labelPlacement: "bottom",
          labelFill: color.fg,
          labelFontSize: 12,
          labelFontFamily: FONT,
          labelBackground: true,
          labelBackgroundFill: color.surface,
          labelBackgroundOpacity: 0.8,
          badge: badges.length > 0,
          badges,
          badgeFontSize: 10,
          badgeFontFamily: FONT,
          badgeFill: color.canvas,
          badgeBackgroundFill: color.review,
        },
      },
    ];
  });
  const drawn = new Set(nodes.map((n) => n.id));
  const labelAll = graph.edges.length <= LABEL_ALL_BELOW;
  const edges = graph.edges.flatMap((e): EdgeData[] => {
    if (!drawn.has(e.source) || !drawn.has(e.target)) return [];
    const selected = isSelected(selection, "transaction", e.id);
    const bright = selected || !!highlight?.transactions.has(e.id);
    const attributed = mode === "flow" && e.allocatedMinor !== undefined;
    const stroke = bright ? color.accent : attributed ? attributedColor : color.unknown;
    return [
      {
        id: e.id,
        source: e.source,
        target: e.target,
        style: {
          curveOffset: curve.get(e.id) ?? 0,
          stroke,
          lineWidth: width(e) + (selected ? 2 : 0),
          increasedLineWidthForHitTesting: 12,
          opacity: highlight && !bright ? 0.15 : mode === "flow" && !attributed && !bright ? 0.45 : 1,
          cursor: "pointer",
          endArrow: true,
          endArrowSize: 9,
          endArrowFill: stroke,
          label: labelAll || bright,
          labelText: e.id,
          labelFill: bright ? color.accent : color.fgMuted,
          labelFontSize: 10,
          labelFontFamily: FONT,
          labelAutoRotate: false,
          labelBackground: true,
          labelBackgroundFill: color.surface,
          labelBackgroundOpacity: 0.85,
          labelPadding: [1, 3],
        },
      },
    ];
  });
  return { nodes, edges };
}
