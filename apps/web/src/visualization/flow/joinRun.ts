/**
 * Joins an AFCE result to its allocations and their transfers, by run ID and
 * allocation ID (contracts/interfaces/engine-to-intelligence.md). Keeps every
 * reference that does not resolve, so the view can say what is missing.
 */
import type { AfceResult, FlowAllocation, Transaction } from "@/api/generated/contracts";

export interface AllocationRow {
  allocationId: string;
  /** Null when the run lists the ID but no record was supplied. */
  allocation: FlowAllocation | null;
  /** Null when the transfer is not loaded. */
  transaction: Transaction | null;
  /** How many allocations of the run name the same transfer, this one included. */
  onTransfer: number;
}

export interface JoinedRun {
  /** In the order the run lists them. */
  rows: AllocationRow[];
  missingAllocations: string[];
  missingTransfers: string[];
  /** Currencies of the resolved transfers, sorted. */
  currencies: string[];
}

export function joinRun(result: AfceResult, allocations: readonly FlowAllocation[], transactions: readonly Transaction[]): JoinedRun {
  const byId = new Map(allocations.filter((a) => a.run_id === result.run_id).map((a) => [a.allocation_id, a]));
  const listed = result.allocation_ids.map((id) => byId.get(id) ?? null);
  const perTransfer = new Map<string, number>();
  for (const a of listed) if (a) perTransfer.set(a.transaction_id, (perTransfer.get(a.transaction_id) ?? 0) + 1);
  const wanted = new Set(perTransfer.keys());
  const transfers = new Map(transactions.filter((t) => wanted.has(t.transaction_id)).map((t) => [t.transaction_id, t]));

  const rows = result.allocation_ids.map((allocationId, i): AllocationRow => {
    const allocation = listed[i]!;
    return {
      allocationId,
      allocation,
      transaction: allocation ? (transfers.get(allocation.transaction_id) ?? null) : null,
      onTransfer: allocation ? perTransfer.get(allocation.transaction_id)! : 0,
    };
  });
  return {
    rows,
    missingAllocations: rows.filter((r) => !r.allocation).map((r) => r.allocationId),
    missingTransfers: [...wanted].filter((id) => !transfers.has(id)).sort(),
    currencies: [...new Set([...transfers.values()].map((t) => t.currency))].sort(),
  };
}

/** The transfers in one currency and every resolved allocation that names them. */
export function flowInput(joined: JoinedRun, currency: string): { transactions: Transaction[]; allocations: FlowAllocation[] } {
  const rows = joined.rows.filter((r) => r.transaction?.currency === currency);
  const transactions = [...new Map(rows.map((r) => [r.transaction!.transaction_id, r.transaction!])).values()];
  return { transactions, allocations: rows.map((r) => r.allocation!) };
}
