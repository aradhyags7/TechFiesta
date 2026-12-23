/**
 * Path focus: transfers that could carry money on from the selection, and those
 * that could have brought it there, going by order in time alone. A viewing aid.
 * It is not attribution: only the engine says how much of which transfer is
 * linked, and an account on such a path may have nothing to do with the case.
 */
import type { Selection } from "@/stores/investigation";
import type { GraphEdgeVM } from "./viewModel";

/** Accounts and transfers to bring out. Everything else is dimmed. */
export interface Highlight {
  accounts: ReadonlySet<string>;
  transactions: ReadonlySet<string>;
}

/** Null when the selection is not an account or transfer in this graph. */
export function moneyPath(edges: GraphEdgeVM[], selection: Selection): Highlight | null {
  let forwardFrom: [string, number];
  let backwardFrom: [string, number];
  const transactions = new Set<string>();
  if (selection.kind === "transaction") {
    const e = edges.find((x) => x.id === selection.id);
    if (!e) return null;
    transactions.add(e.id);
    forwardFrom = [e.target, Date.parse(e.timestamp)];
    backwardFrom = [e.source, Date.parse(e.timestamp)];
  } else if (selection.kind === "account") {
    if (!edges.some((e) => e.source === selection.id || e.target === selection.id)) return null;
    forwardFrom = [selection.id, -Infinity];
    backwardFrom = [selection.id, Infinity];
  } else {
    return null;
  }

  const accounts = new Set([forwardFrom[0], backwardFrom[0]]);
  const timed = edges.map((e) => ({ id: e.id, source: e.source, target: e.target, at: Date.parse(e.timestamp) }));
  const forward = [...timed].sort((a, b) => a.at - b.at);
  spread(forward, forwardFrom, 1, accounts, transactions);
  const backward = timed.map((e) => ({ ...e, source: e.target, target: e.source })).sort((a, b) => b.at - a.at);
  spread(backward, backwardFrom, -1, accounts, transactions);
  return { accounts, transactions };
}

/** `edges` are sorted in the direction of travel. Each account is reached at its first possible moment. */
function spread(
  edges: { id: string; source: string; target: string; at: number }[],
  [start, startAt]: [string, number],
  direction: 1 | -1,
  accounts: Set<string>,
  transactions: Set<string>,
) {
  const reached = new Map([[start, startAt]]);
  for (let i = 0; i < edges.length; ) {
    let end = i;
    while (end < edges.length && edges[end]!.at === edges[i]!.at) end++;
    // Transfers with the same timestamp have no known order, so any order counts.
    for (let changed = true; changed; ) {
      changed = false;
      for (const e of edges.slice(i, end)) {
        const from = reached.get(e.source);
        if (from === undefined || (e.at - from) * direction < 0) continue;
        transactions.add(e.id);
        accounts.add(e.target);
        if (!reached.has(e.target)) {
          reached.set(e.target, e.at);
          changed = true;
        }
      }
    }
    i = end;
  }
}
