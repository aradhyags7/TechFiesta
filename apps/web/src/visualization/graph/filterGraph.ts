/**
 * Hides accounts and transfers from a graph. Display only: records, scores,
 * roles and attributed amounts are never changed, and a missing score or role is
 * its own choice, never a zero.
 */
import type { Filters } from "@/stores/investigation";
import type { GraphEdgeVM, GraphNodeVM, GraphVM } from "./viewModel";

const filtersAccounts = (f: Filters) => f.roles !== null || f.minRisk !== null || f.maxRisk !== null || !f.unscored;
const filtersTransfers = (f: Filters) =>
  f.from !== null || f.to !== null || f.minAmountMinor !== null || f.maxAmountMinor !== null || f.edgeKinds.length < 2;

export const isFiltered = (f: Filters) => filtersAccounts(f) || filtersTransfers(f);

/**
 * An account stays if it matches the account filters and at least one of its
 * transfers matches the transfer filters. A transfer also needs both accounts.
 */
export function filterGraph(graph: GraphVM, f: Filters): GraphVM {
  if (!isFiltered(f)) return graph;
  const matching = graph.edges.filter((e) => keepsTransfer(e, f));
  const active = filtersTransfers(f) ? new Set(matching.flatMap((e) => [e.source, e.target])) : null;
  const nodes = graph.nodes.filter((n) => keepsAccount(n, f) && (!active || active.has(n.id)));
  const shown = new Set(nodes.map((n) => n.id));
  return { nodes, edges: matching.filter((e) => shown.has(e.source) && shown.has(e.target)) };
}

function keepsAccount(n: GraphNodeVM, f: Filters): boolean {
  if (f.roles && !f.roles.includes(n.role ?? "none")) return false;
  if (n.riskScore === undefined) return f.unscored;
  return n.riskScore >= (f.minRisk ?? 0) && n.riskScore <= (f.maxRisk ?? 1);
}

function keepsTransfer(e: GraphEdgeVM, f: Filters): boolean {
  if (!f.edgeKinds.includes(e.allocatedMinor === undefined ? "observed" : "allocated")) return false;
  const at = Date.parse(e.timestamp);
  if (f.from !== null && at < Date.parse(f.from)) return false;
  if (f.to !== null && at > Date.parse(f.to)) return false;
  if (f.minAmountMinor === null && f.maxAmountMinor === null) return true;
  // Amounts in another currency cannot be compared with the limit, so they are left out.
  return (
    e.currency === f.currency &&
    e.observedMinor >= (f.minAmountMinor ?? 0) &&
    e.observedMinor <= (f.maxAmountMinor ?? Number.MAX_SAFE_INTEGER)
  );
}
