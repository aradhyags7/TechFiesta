/**
 * DTO → renderer-neutral graph view model. Every renderer (SVG preview, G6,
 * cosmos.gl) consumes THIS shape so layers stay loosely coupled via stable IDs.
 *
 * Rules: observed amount and attributed amount stay separate; parallel edges
 * keep their own transaction ID; missing scores/roles stay undefined.
 */
import type { AccountRole, FlowAllocation, RiskScore, Transaction } from "@/api/generated/contracts";
import { allocationsByTransaction, singleAllocation } from "@/utils/allocations";

export interface GraphNodeVM {
  id: string; // account_id
  riskScore?: number;
  riskModelVersion?: string;
  role?: AccountRole["role"];
  roleConfidence?: number;
  degree: number; // display-only, derived from loaded edges
}

export interface GraphEdgeVM {
  id: string; // transaction_id (unique even for parallel edges)
  source: string;
  target: string;
  observedMinor: number;
  currency: string;
  timestamp: string;
  channel?: string;
  /** Attributed amount from AFCE, only if exactly one allocation of the active run names this transaction. */
  allocatedMinor?: number;
  allocationId?: string;
  /** How many allocations of the active run name this transaction. More than one are never added up. */
  allocationCount: number;
}

export interface GraphVM {
  nodes: GraphNodeVM[];
  edges: GraphEdgeVM[];
}

/**
 * Edge width (1-6 px) from the observed amount. Bounded, and scaled within each
 * currency, because amounts in different currencies cannot be compared.
 */
export function edgeWidthScale(edges: GraphEdgeVM[]): (e: GraphEdgeVM) => number {
  const max = new Map<string, number>();
  for (const e of edges) max.set(e.currency, Math.max(max.get(e.currency) ?? 1, e.observedMinor));
  return (e) => 1 + 5 * Math.sqrt(e.observedMinor / (max.get(e.currency) ?? 1));
}

/**
 * How far to bend each transfer so that several between the same two accounts
 * stay apart. Measured to the sender's side, so opposite directions bend apart
 * too. A single transfer stays straight (0).
 */
export function parallelCurves(edges: GraphEdgeVM[], gap = 36): Map<string, number> {
  const groups = new Map<string, GraphEdgeVM[]>();
  for (const e of edges) {
    const key = JSON.stringify([e.source, e.target].sort());
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  const curves = new Map<string, number>();
  for (const group of groups.values()) {
    group.forEach((e, i) => {
      const offset = (i - (group.length - 1) / 2) * gap;
      curves.set(e.id, offset === 0 ? 0 : e.source <= e.target ? offset : -offset);
    });
  }
  return curves;
}

/** Latest score per account that already existed at `asOf`. null means no cursor: use the latest. */
export function scoresAsOf(scores: RiskScore[] | undefined, asOf: string | null): RiskScore[] {
  const latest = new Map<string, RiskScore>();
  for (const s of scores ?? []) {
    if (asOf && s.as_of > asOf) continue;
    const kept = latest.get(s.account_id);
    if (!kept || s.as_of > kept.as_of) latest.set(s.account_id, s);
  }
  return [...latest.values()];
}

export function buildGraphVM(input: {
  transactions: Transaction[];
  riskScores?: RiskScore[];
  roles?: AccountRole[];
  allocations?: FlowAllocation[];
  /** Restrict to these accounts (e.g. a ring). Edges kept only if both ends included. */
  accountFilter?: Set<string>;
}): GraphVM {
  const { transactions, riskScores = [], roles = [], allocations = [], accountFilter } = input;
  const risk = new Map(riskScores.map((r) => [r.account_id, r]));
  const role = new Map(roles.map((r) => [r.account_id, r]));
  const alloc = allocationsByTransaction(allocations);
  const nodes = new Map<string, GraphNodeVM>();

  const ensure = (id: string) => {
    let n = nodes.get(id);
    if (!n) {
      const r = risk.get(id);
      const ro = role.get(id);
      n = {
        id,
        riskScore: r?.score,
        riskModelVersion: r?.model_version,
        role: ro?.role,
        roleConfidence: ro?.confidence,
        degree: 0,
      };
      nodes.set(id, n);
    }
    return n;
  };

  const edges: GraphEdgeVM[] = [];
  for (const t of transactions) {
    if (accountFilter && !(accountFilter.has(t.source_account_id) && accountFilter.has(t.destination_account_id))) continue;
    ensure(t.source_account_id).degree++;
    ensure(t.destination_account_id).degree++;
    const list = alloc.get(t.transaction_id);
    const a = singleAllocation(list, t.currency);
    edges.push({
      id: t.transaction_id,
      source: t.source_account_id,
      target: t.destination_account_id,
      observedMinor: t.amount_minor,
      currency: t.currency,
      timestamp: t.timestamp,
      channel: t.channel,
      allocatedMinor: a?.amount_minor,
      allocationId: a?.allocation_id,
      allocationCount: list?.length ?? 0,
    });
  }
  return { nodes: [...nodes.values()], edges };
}

/**
 * Prism's hypothetical graph: the same accounts and observed transfers as the
 * baseline, with the attributed amounts of another run (the simulated one). No
 * score or role is carried over, because a counterfactual result supplies none.
 * Returns a new graph; the baseline is never changed.
 */
export function withRun(base: GraphVM, allocations: readonly FlowAllocation[]): GraphVM {
  const alloc = allocationsByTransaction(allocations);
  return {
    nodes: base.nodes.map((n) => ({ id: n.id, degree: n.degree })),
    edges: base.edges.map((e) => {
      const list = alloc.get(e.id);
      const a = singleAllocation(list, e.currency);
      return { ...e, allocatedMinor: a?.amount_minor, allocationId: a?.allocation_id, allocationCount: list?.length ?? 0 };
    }),
  };
}
