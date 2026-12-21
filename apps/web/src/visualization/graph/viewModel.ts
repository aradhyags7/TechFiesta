/**
 * DTO → renderer-neutral graph view model. Every renderer (SVG preview, G6,
 * cosmos.gl) consumes THIS shape so layers stay loosely coupled via stable IDs.
 *
 * Rules: observed amount and attributed amount stay separate; parallel edges
 * keep their own transaction ID; missing scores/roles stay undefined.
 */
import type { AccountRole, CandidateRing, FlowAllocation, RiskScore, Snapshot, Transaction } from "@/api/generated/contracts";
import type { PlaybackState } from "@/stores/playback";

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
  /** Attributed amount from AFCE, if an allocation for this transaction exists in the active run. */
  allocatedMinor?: number;
  allocationId?: string;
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

/**
 * Supplied score of a case's ring at the replay cursor: the latest one whose
 * snapshot the replay has reached. Undefined when there is none, or when the
 * snapshot's time is unknown. With no replay running, the latest score applies.
 */
export function ringScoreAsOf(
  ringIds: string[],
  rings: CandidateRing[],
  snapshots: Snapshot[],
  { status, asOf }: Pick<PlaybackState, "status" | "asOf">,
): number | undefined {
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  const replaying = asOf !== null || status !== "idle"; // started, even if no event has arrived yet
  let latest: { score: number; at: string } | undefined;
  for (const ring of rings) {
    if (!ringIds.includes(ring.ring_id)) continue;
    const at = times.get(ring.snapshot_id) ?? "";
    if (replaying && (!at || !asOf || at > asOf)) continue;
    if (!latest || at > latest.at) latest = { score: ring.score, at };
  }
  return latest?.score;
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
  const alloc = new Map(allocations.map((a) => [a.transaction_id, a]));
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
    const a = alloc.get(t.transaction_id);
    edges.push({
      id: t.transaction_id,
      source: t.source_account_id,
      target: t.destination_account_id,
      observedMinor: t.amount_minor,
      currency: t.currency,
      timestamp: t.timestamp,
      channel: t.channel,
      allocatedMinor: a && a.currency === t.currency ? a.amount_minor : undefined,
      allocationId: a?.allocation_id,
    });
  }
  return { nodes: [...nodes.values()], edges };
}
