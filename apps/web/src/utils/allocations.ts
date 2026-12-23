/**
 * AFCE allocations per transfer. A transfer can have several allocations in one
 * run, and flow-allocation has no field that says whether they are parts of one
 * hypothesis or alternative hypotheses (H-008 in apps/web/HANDOFFS.md). So they
 * are never added up, and a transfer has a single attributed amount only when
 * exactly one allocation names it.
 */
import type { FlowAllocation } from "@/api/generated/contracts";

export function allocationsByTransaction(allocations: readonly FlowAllocation[]): Map<string, FlowAllocation[]> {
  const byTransaction = new Map<string, FlowAllocation[]>();
  for (const a of allocations) {
    const list = byTransaction.get(a.transaction_id);
    if (list) list.push(a);
    else byTransaction.set(a.transaction_id, [a]);
  }
  return byTransaction;
}

/** The one allocation of a transfer, if there is exactly one and it is in the transfer's currency. */
export function singleAllocation(list: readonly FlowAllocation[] | undefined, currency: string): FlowAllocation | null {
  return list?.length === 1 && list[0]!.currency === currency ? list[0]! : null;
}
