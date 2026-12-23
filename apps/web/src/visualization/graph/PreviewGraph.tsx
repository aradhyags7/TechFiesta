/**
 * Lightweight SVG graph for small views and as the accessible / no-WebGL
 * fallback. Uses a synchronous d3-force layout (fine for < ~300 nodes).
 *
 * This is a STARTER renderer. Per the plan: AntV G6 owns focused case graphs,
 * cosmos.gl owns the large overview. Both should consume the same GraphVM and
 * the same selection store, so this component can stay as the fallback.
 */
import { useMemo } from "react";
import { forceCenter, forceLink, forceManyBody, forceSimulation, forceCollide } from "d3";
import type { GraphVM } from "./viewModel";
import { useRingGroups } from "./ringGroups";
import { ringColor } from "./nodeStyle";
import { isSelected, useInvestigation, type EncodingMode } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { noRoleStyle, roleStyle } from "@/styles/tokens";
import { formatMinor } from "@/utils/money";

interface Props {
  graph: GraphVM;
  mode?: EncodingMode;
  width?: number;
  height?: number;
  /** Edge IDs to emphasize (e.g. newly replayed events). */
  pulseEdgeIds?: ReadonlySet<string>;
  label?: string;
  /** Extra text on some accounts, such as Aegis exposure. */
  marks?: ReadonlyMap<string, { badge: string; label: string; tone?: "simulated" }>;
  /** "simulated": a hypothetical graph (Prism). */
  tone?: "simulated";
}

interface Pos { x: number; y: number }

function useLayout(graph: GraphVM, width: number, height: number) {
  const key = graph.nodes.map((n) => n.id).sort().join("|") + "#" + graph.edges.length;
  return useMemo(() => {
    const nodes = graph.nodes.map((n) => ({ id: n.id })) as (Pos & { id: string })[];
    const links = graph.edges.map((e) => ({ source: e.source, target: e.target }));
    const sim = forceSimulation(nodes)
      .force("link", forceLink(links).id((d) => (d as { id: string }).id).distance(110))
      .force("charge", forceManyBody().strength(-420))
      .force("collide", forceCollide(28))
      .force("center", forceCenter(width / 2, height / 2))
      .stop();
    for (let i = 0; i < 250; i++) sim.tick();
    const pos = new Map<string, Pos>();
    for (const n of nodes) {
      pos.set(n.id, { x: Math.max(20, Math.min(width - 20, n.x)), y: Math.max(20, Math.min(height - 20, n.y)) });
    }
    return pos;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, width, height]);
}

export function PreviewGraph({ graph, mode = "risk", width = 800, height = 480, pulseEdgeIds, label = "Account network", marks, tone }: Props) {
  const pos = useLayout(graph, width, height);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const tokens = useTokens();
  const { color, roleColor, noRoleColor, riskColor } = tokens;
  const clusters = useRingGroups(mode === "cluster");

  const maxAmt = Math.max(1, ...graph.edges.map((e) => e.observedMinor));
  const width01 = (v: number) => 1 + 5 * Math.sqrt(v / maxAmt); // bounded scale

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="h-full w-full"
      role="img"
      aria-label={`${label}: ${graph.nodes.length} accounts, ${graph.edges.length} transactions`}
    >
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="26" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill={color.fgMuted} />
        </marker>
        <marker id="arrow-sel" viewBox="0 0 10 10" refX="26" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill={color.accent} />
        </marker>
      </defs>

      {graph.edges.map((e) => {
        const a = pos.get(e.source);
        const b = pos.get(e.target);
        if (!a || !b) return null;
        const sel = isSelected(selection, "transaction", e.id);
        const pulse = pulseEdgeIds?.has(e.id);
        const showAlloc = mode === "flow" && e.allocatedMinor != null;
        return (
          <g key={e.id}>
            <line
              x1={a.x} y1={a.y} x2={b.x} y2={b.y}
              stroke={sel || pulse ? color.accent : showAlloc ? (tone === "simulated" ? color.simulated : color.accent) : color.border}
              strokeOpacity={mode === "flow" && !showAlloc ? 0.35 : 1}
              strokeWidth={width01(e.observedMinor)}
              markerEnd={sel ? "url(#arrow-sel)" : "url(#arrow)"}
              className="cursor-pointer"
              onClick={() => select({ kind: "transaction", id: e.id })}
            >
              <title>{`${e.id}: ${e.source} → ${e.target} · observed ${formatMinor(e.observedMinor, e.currency)}${
                e.allocatedMinor != null ? ` · attributed ${formatMinor(e.allocatedMinor, e.currency)}` : ""
              }`}</title>
            </line>
          </g>
        );
      })}

      {graph.nodes.map((n) => {
        const p = pos.get(n.id);
        if (!p) return null;
        const sel = isSelected(selection, "account", n.id);
        const fill =
          mode === "cluster" ? ringColor(tokens, clusters?.of.get(n.id)) : mode === "role" ? (n.role ? roleColor[n.role] : noRoleColor) : riskColor(n.riskScore);
        const r = 7 + Math.min(8, n.degree * 1.5); // size = degree (display quantity, not judgment)
        return (
          <g
            key={n.id}
            transform={`translate(${p.x},${p.y})`}
            className="group/node cursor-pointer outline-none"
            tabIndex={0}
            role="button"
            aria-label={`Account ${n.id}${marks?.get(n.id) ? `, ${marks.get(n.id)!.label}` : ""}`}
            onClick={() => select({ kind: "account", id: n.id })}
            onKeyDown={(ev) => (ev.key === "Enter" || ev.key === " ") && select({ kind: "account", id: n.id })}
          >
            {sel && <circle r={r + 6} fill="none" stroke={color.accent} strokeWidth={2} />}
            {/* Keyboard focus: dashed, so it reads apart from the solid selection ring. */}
            <circle r={r + 9} fill="none" stroke={color.accent} strokeWidth={2} strokeDasharray="3 2" className="opacity-0 group-focus-visible/node:opacity-100" data-focus-ring />
            <circle r={r} fill={fill} fillOpacity={0.9} stroke={color.canvas} strokeWidth={2} />
            {mode === "role" && (
              <text y={4} textAnchor="middle" fontSize={9} fill={color.canvas}>
                {n.role ? roleStyle[n.role].glyph : noRoleStyle.glyph}
              </text>
            )}
            <text y={r + 13} textAnchor="middle" fontSize={11} fill={color.fg} className="font-mono">
              {n.id}
            </text>
            {marks?.get(n.id) && (
              <text y={-r - 6} textAnchor="middle" fontSize={10} fill={marks.get(n.id)!.tone === "simulated" ? color.simulated : color.bystander}>
                {marks.get(n.id)!.badge}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
