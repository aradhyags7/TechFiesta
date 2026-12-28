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
import { Graph, type EdgeData, type GraphData, type IElementEvent, type NodeData, type PluginOptions } from "@antv/g6";
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation, type EncodingMode, type Selection } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { noRoleStyle, roleStyle, themes, type ThemeTokens } from "@/styles/tokens";
import { formatMinorExact } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import type { Positions } from "@/visualization/layouts/useStableLayout";
import type { Highlight } from "./moneyPath";
import { MULTI_RING_LABEL, NO_RING_LABEL, ringKey, ringLabel, useRingGroups, type RingGroups } from "./ringGroups";
import { nodeColor, nodeLabel } from "./nodeStyle";
import { ringHex } from "./ringPalette";
import { edgeWidthScale, parallelCurves, type GraphEdgeVM, type GraphNodeVM, type GraphVM } from "./viewModel";

/** What the pointer is over (ring look only): it and its links stay bright, the rest dims, and a card describes it. */
interface Hover {
  kind: "account" | "transaction";
  id: string;
  x: number;
  y: number;
}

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
  /**
   * "rings": the Command Center's 2D ring look. A soft halo around each supplied
   * candidate ring in its colour, glowing marks, links inside a ring in its colour
   * (ring mode), and a key on the graph. Colour only tells rings apart.
   */
  look?: "rings";
  /** "selected": a transfer shows its ID only while selected or highlighted, so IDs never cover account labels. */
  edgeLabels?: "selected";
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
  const { graph, positions, mode, highlight, ringAccounts, hidden, fitKey, label, marks = NO_MARKS, tone, look, edgeLabels } = props;
  const host = useRef<HTMLDivElement>(null);
  const overlay = useRef<HTMLDivElement>(null);
  const g6 = useRef<Graph | null>(null);
  const [ready, setReady] = useState(false);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const tokens = useTokens();
  const rings = look === "rings";
  const clusters = useRingGroups(mode === "cluster" || rings);
  const [hover, setHover] = useState<Hover | null>(null);
  const hoverKind = hover?.kind;
  const hoverId = hover?.id;

  const data = useMemo(
    () =>
      toG6(
        { graph, positions, mode, highlight, ringAccounts, hidden, marks, tone, look, edgeLabels },
        selection,
        tokens,
        clusters,
        rings && hoverKind && hoverId ? { kind: hoverKind, id: hoverId } : null,
      ),
    [graph, positions, mode, highlight, ringAccounts, hidden, marks, tone, look, edgeLabels, selection, tokens, clusters, rings, hoverKind, hoverId],
  );
  const hulls = useMemo(() => (rings ? ringHulls(graph, positions, clusters, tokens) : []), [rings, graph, positions, clusters, tokens]);
  const latest = useRef({ data, hulls, fitKey, props });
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
      // Ring look: room at the top for the ring key, so no account is drawn under it.
      padding: props.look === "rings" ? [PADDING + 30, PADDING, PADDING, PADDING] : PADDING,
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
          const { data: next, hulls: halos, fitKey: key } = latest.current;
          g.setData(next);
          g.setPlugins(halos);
          // The halos (hull plugin) are drawn on "afterrender". With no layout set, render() is draw() plus that event.
          await (halos.length > 0 ? g.render() : g.draw());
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
    const hoverOn = (kind: Hover["kind"]) => (e: IElementEvent) => {
      if (latest.current.props.look !== "rings") return;
      const p = kind === "account" ? at(e.target.id) : null;
      setHover({ kind, id: e.target.id, x: p ? p[0]! : e.viewport.x, y: p ? p[1]! : e.viewport.y });
    };
    g.on<IElementEvent>("node:pointerenter", hoverOn("account"));
    g.on<IElementEvent>("edge:pointerenter", hoverOn("transaction"));
    g.on("node:pointerleave", () => setHover(null));
    g.on("edge:pointerleave", () => setHover(null));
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
    latest.current = { data, hulls, fitKey, props };
  });
  useEffect(() => redraw.current(), [data, hulls, fitKey]);

  const zoom = (ratio: number) => void g6.current?.zoomBy(ratio, false);

  return (
    <div className="relative h-full w-full overflow-hidden" onPointerLeave={() => setHover(null)} role="group" aria-label={`${label}: ${graph.nodes.length} accounts, ${graph.edges.length} transfers`}>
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
      {rings && clusters && <RingKey groups={clusters} graph={graph} tokens={tokens} />}
      {rings && hover && <HoverCard hover={hover} graph={graph} mode={mode} tokens={tokens} clusters={clusters} host={host.current} />}
      <div className="absolute top-3 right-3 flex flex-col gap-1">
        <Button size="icon" variant="outline" aria-label="Fit graph to view" onClick={() => refit.current()}><Maximize /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom in" onClick={() => zoom(1.25)}><ZoomIn /></Button>
        <Button size="icon" variant="outline" aria-label="Zoom out" onClick={() => zoom(0.8)}><ZoomOut /></Button>
      </div>
    </div>
  );
}

type Drawn = Pick<CaseGraphProps, "graph" | "positions" | "mode" | "highlight" | "ringAccounts" | "hidden" | "tone" | "look" | "edgeLabels"> & {
  marks: ReadonlyMap<string, AccountMark>;
};

function toG6(
  { graph, positions, mode, highlight, ringAccounts, hidden, marks, tone, look, edgeLabels }: Drawn,
  selection: Selection,
  tokens: ThemeTokens,
  clusters: RingGroups | null,
  hover: Pick<Hover, "kind" | "id"> | null = null,
): GraphData {
  const { color } = tokens;
  const rings = look === "rings";
  const hot = hover ? hoverFocus(graph, hover) : null;
  const ringOf = (id: string) => {
    const k = ringKey(clusters?.of.get(id));
    return typeof k === "number" ? k : undefined;
  };
  const attributedColor = tone === "simulated" ? color.simulated : color.accent;
  const width = edgeWidthScale(graph.edges);
  const curve = parallelCurves(graph.edges);
  const nodes = graph.nodes.flatMap((n): NodeData[] => {
    const p = positions.get(n.id);
    if (!p) return [];
    const selected = isSelected(selection, "account", n.id);
    const more = hidden.get(n.id);
    const mark = marks.get(n.id);
    const fill = nodeColor(n, mode, tokens, clusters?.of.get(n.id));
    const lit = hot ? hot.accounts.has(n.id) || selected : !highlight || highlight.accounts.has(n.id) || selected;
    const pointed = hover?.kind === "account" && hover.id === n.id;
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
          size: (rings ? 18 : 22) + Math.min(rings ? 14 : 16, n.degree * 3), // degree is a display quantity, not a judgment
          fill,
          // Ring look: a light rim instead of a dark outline; accounts outside the ring keep their dashed outline.
          stroke: ringAccounts.has(n.id) ? (rings ? color.surface : color.fg) : color.fgMuted,
          lineWidth: rings && ringAccounts.has(n.id) ? 2 : 1.5,
          lineDash: ringAccounts.has(n.id) ? 0 : [3, 3],
          opacity: lit ? 1 : 0.2,
          ...(rings && lit ? { shadowColor: fill, shadowBlur: (tokens === themes.dark ? 22 : 16) + (pointed ? 14 : 0) } : {}),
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
          labelBackgroundOpacity: rings ? 0.7 : 0.8,
          ...(rings ? { labelFontSize: 11, labelBackgroundRadius: 4, labelPadding: [1, 4] } : {}),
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
  const labelAll = edgeLabels !== "selected" && graph.edges.length <= LABEL_ALL_BELOW;
  const edges = graph.edges.flatMap((e): EdgeData[] => {
    if (!drawn.has(e.source) || !drawn.has(e.target)) return [];
    const selected = isSelected(selection, "transaction", e.id);
    const bright = selected || !!highlight?.transactions.has(e.id);
    const attributed = mode === "flow" && e.allocatedMinor !== undefined;
    // Ring look, ring mode: a link inside one ring takes its colour; every other link stays neutral (as in the Command Center).
    const k = rings && mode === "cluster" ? ringOf(e.source) : undefined;
    const inRing = k !== undefined && ringOf(e.target) === k;
    const stroke = bright ? color.accent : attributed ? attributedColor : inRing ? ringHex(k) : color.unknown;
    const warm = !!hot?.transactions.has(e.id);
    const dim = hot ? !warm && !selected : !!highlight && !bright;
    return [
      {
        id: e.id,
        source: e.source,
        target: e.target,
        style: {
          curveOffset: curve.get(e.id) ?? 0,
          stroke,
          lineWidth: (rings ? Math.max(1, width(e) * 0.8) : width(e)) + (selected ? 2 : 0) + (warm ? 1.5 : 0),
          increasedLineWidthForHitTesting: 12,
          opacity: dim ? (hot ? 0.12 : 0.15) : warm ? 1 : mode === "flow" && !attributed && !bright ? 0.45 : rings && !inRing && !bright ? 0.6 : rings ? 0.9 : 1,
          cursor: "pointer",
          endArrow: true,
          endArrowSize: rings ? 7 : 9,
          endArrowFill: stroke,
          label: labelAll || bright || warm,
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

/** One soft halo per supplied candidate ring, around its accounts that are drawn here (G6 hull plugin). */
function ringHulls(graph: GraphVM, positions: Positions, groups: RingGroups | null, tokens: ThemeTokens): PluginOptions {
  if (!groups) return [];
  const font = getComputedStyle(document.body).fontFamily;
  return groups.rings.flatMap((r) => {
    const members = graph.nodes.filter((n) => positions.has(n.id) && groups.of.get(n.id)?.includes(r.index)).map((n) => n.id);
    if (members.length === 0) return [];
    const c = ringHex(r.index);
    return [
      {
        type: "hull",
        key: `ring-${r.ringId}`,
        members,
        padding: 0, // G6 already pads by each account's drawn size (mark, glow and label)
        corner: "smooth" as const,
        fill: c,
        fillOpacity: tokens === themes.dark ? 0.14 : 0.11,
        stroke: c,
        strokeOpacity: tokens === themes.dark ? 0.35 : 0.5,
        lineWidth: 1,
        labelText: ringLabel(r.index),
        labelPlacement: "top" as const,
        labelFill: tokens.color.fg,
        labelFontSize: 11,
        labelFontWeight: 600,
        labelFontFamily: font,
        labelBackground: true,
        labelBackgroundFill: tokens.color.canvas,
        labelBackgroundOpacity: 0.7,
        labelBackgroundRadius: 8,
        labelPadding: [2, 8],
        labelMaxWidth: 320,
        labelWordWrap: false,
        labelCloseToPath: false,
        labelAutoRotate: false,
      },
    ];
  });
}

/** The rings on the graph, as in the Command Center's key. Text and size, never colour alone. */
function RingKey({ groups, graph, tokens }: { groups: RingGroups; graph: GraphVM; tokens: ThemeTokens }) {
  const here = groups.rings.filter((r) => graph.nodes.some((n) => groups.of.get(n.id)?.includes(r.index)));
  const multi = graph.nodes.some((n) => (groups.of.get(n.id)?.length ?? 0) > 1);
  const none = graph.nodes.some((n) => !groups.of.get(n.id)?.length);
  return (
    <ul className="absolute top-3 left-3 flex max-w-[calc(100%-4.5rem)] flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-border/60 bg-surface/55 px-3 py-1.5 text-xs backdrop-blur-md" aria-hidden="true" data-testid="ring-key">
      {here.length === 0 && <li className="text-fg-muted">No candidate ring supplied for these accounts at this time</li>}
      {here.map((r) => (
        <li key={r.ringId} className="flex items-center gap-2" data-ring={r.ringId}>
          <span className="inline-block size-3 rounded-full" style={{ background: ringHex(r.index), boxShadow: `0 0 8px ${ringHex(r.index)}` }} />
          <span className="font-semibold text-fg">{ringLabel(r.index)}</span>
          <span className="-ml-1.5 font-mono text-fg-muted">{r.ringId}</span>
        </li>
      ))}
      {multi && (
        <li className="flex items-center gap-2.5"><span className="inline-block size-3 rounded-full border border-fg" style={{ background: tokens.color.fg }} /><span className="text-fg">{MULTI_RING_LABEL}</span></li>
      )}
      {none && (
        <li className="flex items-center gap-2.5"><span className="inline-block size-3 rounded-full" style={{ background: tokens.color.unknown }} /><span className="text-fg-muted">{NO_RING_LABEL}</span></li>
      )}
    </ul>
  );
}

/** The hovered account with its links and neighbours, or the hovered transfer with its two accounts. */
function hoverFocus(graph: GraphVM, hover: Pick<Hover, "kind" | "id">): { accounts: Set<string>; transactions: Set<string> } {
  if (hover.kind === "transaction") {
    const e = graph.edges.find((x) => x.id === hover.id);
    return { accounts: new Set(e ? [e.source, e.target] : []), transactions: new Set([hover.id]) };
  }
  const links = graph.edges.filter((e) => e.source === hover.id || e.target === hover.id);
  return { accounts: new Set([hover.id, ...links.flatMap((e) => [e.source, e.target])]), transactions: new Set(links.map((e) => e.id)) };
}

/** A translucent card next to the hovered account or transfer. Supplied values only; nothing is worked out here. */
function HoverCard({ hover, graph, mode, tokens, clusters, host }: { hover: Hover; graph: GraphVM; mode: EncodingMode; tokens: ThemeTokens; clusters: RingGroups | null; host: HTMLElement | null }) {
  const node = (id: string) => graph.nodes.find((n) => n.id === id);
  const dot = (n: GraphNodeVM | undefined) => (
    <span className="inline-block size-2.5 rounded-full" style={{ background: n ? nodeColor(n, mode, tokens, clusters?.of.get(n.id)) : tokens.color.unknown }} />
  );
  const ringLine = (id: string) => {
    const of = clusters?.of.get(id) ?? [];
    if (of.length === 0) return NO_RING_LABEL;
    return of.map((k) => `${ringLabel(k)} · ${clusters?.rings.find((r) => r.index === k)?.ringId ?? ""}`).join(", ");
  };
  let body: React.ReactNode = null;
  if (hover.kind === "account") {
    const n = node(hover.id);
    if (!n) return null;
    const links = graph.edges.filter((e) => e.source === n.id || e.target === n.id);
    body = (
      <>
        <p className="flex items-center gap-2 font-mono font-semibold text-fg">{dot(n)} {n.id}</p>
        <p className="mt-1 text-fg-muted">{ringLine(n.id)}</p>
        <dl className="mt-1.5 grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5">
          <dt className="text-fg-muted">Supplied score</dt>
          <dd className="text-right font-mono text-fg">{n.riskScore != null ? n.riskScore.toFixed(2) : "No score supplied"}</dd>
          <dt className="text-fg-muted">Role</dt>
          <dd className="text-right text-fg">{n.role ? roleStyle[n.role].label : noRoleStyle.label}</dd>
          <dt className="text-fg-muted">Transfers shown</dt>
          <dd className="text-right font-mono text-fg">{links.filter((e) => e.target === n.id).length} in · {links.filter((e) => e.source === n.id).length} out</dd>
        </dl>
      </>
    );
  } else {
    const e: GraphEdgeVM | undefined = graph.edges.find((x) => x.id === hover.id);
    if (!e) return null;
    body = (
      <>
        <p className="flex items-baseline justify-between gap-6 font-mono text-fg"><span className="font-semibold">{e.id}</span><span className="text-fg-muted">{formatUtc(e.timestamp, { withDate: true })}</span></p>
        <p className="mt-1 flex items-center gap-1.5 font-mono text-fg">{dot(node(e.source))} {e.source} → {dot(node(e.target))} {e.target}</p>
        <dl className="mt-1.5 grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5">
          <dt className="text-fg-muted">Observed</dt>
          <dd className="text-right font-mono text-fg">{formatMinorExact(e.observedMinor, e.currency)}</dd>
          {e.allocatedMinor !== undefined && (
            <>
              <dt className="text-fg-muted">Attributed{e.allocationId ? ` (${e.allocationId})` : ""}</dt>
              <dd className="text-right font-mono text-fg">{formatMinorExact(e.allocatedMinor, e.currency)}</dd>
            </>
          )}
        </dl>
      </>
    );
  }
  // Keep the card inside the graph: flip it left or up near the right or bottom edge.
  const w = host?.clientWidth ?? 0;
  const h = host?.clientHeight ?? 0;
  const left = hover.x > w - 300 ? hover.x - 16 : hover.x + 16;
  const top = hover.y > h - 150 ? hover.y - 12 : hover.y + 12;
  return (
    <div
      role="tooltip"
      data-testid="graph-hover-card"
      className="pointer-events-none absolute z-10 max-w-xs rounded-lg border border-border/60 bg-surface/55 px-3 py-2 text-xs shadow-lg backdrop-blur-md"
      style={{ left, top, transform: `translate(${hover.x > w - 300 ? "-100%" : "0"}, ${hover.y > h - 150 ? "-100%" : "0"})` }}
    >
      {body}
    </div>
  );
}
